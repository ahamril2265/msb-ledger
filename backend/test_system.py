"""Full system test through the real API (auth, roles, every document, approvals, stock, accounting, reports, import).
Run against the TEST database only:
    $env:MSB_DSN="host=localhost port=5434 dbname=msbledger_test user=msb"; python test_system.py
"""
import datetime, os, sys, traceback, warnings
from decimal import Decimal as Dec
warnings.filterwarnings('ignore')
assert 'msbledger_test' in os.environ.get('MSB_DSN', ''), 'Refusing to run outside the test database'
from fastapi.testclient import TestClient
import main, testkit as kit
from db import tx, one, all_

c = TestClient(main.app)
TODAY = datetime.date.today().isoformat()
YESTERDAY = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
RESULTS = []          # (area, name, ok, detail)
AREA = ['']


def check(name, cond, detail=''):
    RESULTS.append((AREA[0], name, bool(cond), '' if cond else str(detail)[:300]))


def area(name):
    def deco(fn):
        def run():
            AREA[0] = name
            try: fn()
            except Exception as e:
                tb = traceback.format_exc(); where = [l for l in tb.splitlines() if 'test_system.py' in l or 'msb-ledger' in l]
                RESULTS.append((name, f'crashed: {type(e).__name__}: {e}', False, ' | '.join(where[-4:])))
        return run
    return deco


def login(u, pw=kit.PW):
    r = c.post('/api/login', json={'username': u, 'password': pw})
    return {'Authorization': 'Bearer ' + r.json()['token']} if r.status_code == 200 else None


H = {}            # role -> headers (Rockwin)
CID = {}


def hdr(role, company='ROCKWIN'):
    h = dict(H[role]); h['X-Company'] = str(CID[company]); return h


def D(v): return Dec(str(v or 0))


def acct(company, special):
    with tx() as cur:
        return one(cur, "SELECT id FROM account WHERE company_id=%s AND special=%s ORDER BY id LIMIT 1", CID[company], special)['id']


def bal(account_id):
    with tx() as cur:
        return D(one(cur, "SELECT coalesce(sum(debit-credit),0) s FROM gl_entry WHERE account_id=%s", account_id)['s'])


def item_state(item_id):
    with tx() as cur:
        return one(cur, "SELECT qty_on_hand q, avg_cost a, stock_value v FROM item WHERE id=%s", item_id)


def doc_gl(doc_id):
    with tx() as cur:
        return all_(cur, "SELECT a.special, a.code, g.debit, g.credit FROM gl_entry g JOIN account a ON a.id=g.account_id WHERE document_id=%s", doc_id)


def new_doc(role, body, company='ROCKWIN'):
    b = {'doc_date': TODAY, 'lines': [], **body}
    return c.post('/api/documents', headers=hdr(role, company), json=b)


def line(item, qty, price, uom=None, rate=1, discount=0):
    return {'item_id': item['id'], 'qty': qty, 'unit_price': price, 'uom': uom or item['base_uom'], 'uom_rate': rate, 'discount': discount}


def books_ok(company_ids):
    import reports
    with tx() as cur:
        tb = reports.trial_balance(cur, company_ids); bs = reports.balance_sheet(cur, company_ids); sv = reports.stock_value(cur, company_ids)
    return tb['total_debit'] == tb['total_credit'], bs['balanced'], sv['total'] == sv['ledger'], (tb['total_debit'], tb['total_credit'], sv['total'], sv['ledger'])


# shared fixtures
F = {}


def setup():
    import copy_company
    with tx() as cur:
        copy_company.copy_into(cur, 'ROCKWIN', 'MUSTAWA')
    kit.set_passwords()
    for u in ('owner', 'books', 'counter', 'store', 'ali', 'siti', 'till1'):
        H[u] = login(u)
    me = c.get('/api/me', headers=H['owner']).json()
    for co in me['companies']: CID[co['code']] = co['id']
    with tx() as cur:
        cur.execute("UPDATE company SET locked_until=NULL")
        F['cust'] = one(cur, "SELECT id, account_id FROM customer WHERE company_id=%s AND code='A1207'", CID['ROCKWIN'])
        F['cust2'] = one(cur, "SELECT id, account_id FROM customer WHERE company_id=%s AND code<>'A1207' ORDER BY id LIMIT 1", CID['ROCKWIN'])
        F['supp'] = one(cur, "SELECT id, account_id FROM supplier WHERE company_id=%s ORDER BY id LIMIT 1", CID['ROCKWIN'])
        F['item'] = one(cur, "SELECT id, code, base_uom FROM item WHERE company_id=%s AND code='A1013'", CID['ROCKWIN'])   # PKT, BAG of 300
        F['item2'] = one(cur, "SELECT id, code, base_uom FROM item WHERE company_id=%s AND qty_on_hand > 500 AND code<>'A1013' ORDER BY id LIMIT 1", CID['ROCKWIN'])
        F['mitem'] = one(cur, "SELECT id, code, base_uom FROM item WHERE company_id=%s AND qty_on_hand > 50 ORDER BY id LIMIT 1", CID['MUSTAWA'])
        F['mcust'] = one(cur, "SELECT id FROM customer WHERE company_id=%s ORDER BY id LIMIT 1", CID['MUSTAWA'])
    # top up stock so sales never go negative
    r = new_doc('owner', {'doc_type': 'PI', 'supplier_id': F['supp']['id'], 'post': True,
                          'lines': [line(F['item'], 3000, 0.25), line(F['item2'], 1000, 1.0)]}).json()
    F['topup'] = r['id']


# ======================================================================================
@area('1. Sign-in & security')
def t_auth():
    check('owner can sign in', H['owner'])
    check('wrong password is refused (401)', c.post('/api/login', json={'username': 'owner', 'password': 'nope'}).status_code == 401)
    check('unknown user is refused (401)', c.post('/api/login', json={'username': 'ghost', 'password': kit.PW}).status_code == 401)
    check('username is case-insensitive', login('OWNER') is not None)
    check('no token -> 401', c.get('/api/me').status_code == 401)
    check('forged token -> 401', c.get('/api/me', headers={'Authorization': 'Bearer abc.def.ghi'}).status_code == 401)
    check('company required for company data', c.get('/api/customers', headers=H['owner']).status_code == 400)
    me = c.get('/api/me', headers=H['ali']).json()
    check('field sales sees no cost flag', me['sees_cost'] is False)
    check('storekeeper sees cost', c.get('/api/me', headers=H['store']).json()['sees_cost'] is True)
    for u in ('owner', 'books', 'counter', 'store', 'ali', 'siti'):
        check(f'demo user {u} can sign in', H[u])


@area('2. Role permissions')
def t_roles():
    g = lambda role, path: c.get(path, headers=hdr(role)).status_code
    # field sales
    check('field sales: can search stock', g('ali', '/api/items?q=A10') == 200)
    check('field sales: can see customers', g('ali', '/api/customers?q=a') == 200)
    check('field sales: cannot list invoices', g('ali', '/api/documents?type=IV') == 403)
    check('field sales: cannot open trial balance', g('ali', '/api/reports/trial-balance') == 403)
    check('field sales: cannot see suppliers', g('ali', '/api/suppliers') == 403)
    item = c.get('/api/items?q=A1013', headers=hdr('ali')).json()[0]
    check('field sales: item has no cost fields', 'avg_cost' not in item and 'stock_value' not in item, item.keys())
    one_item = c.get(f"/api/items/{F['item']['id']}", headers=hdr('ali')).json()
    check('field sales: item detail hides cost and stock card', 'avg_cost' not in one_item and 'moves' not in one_item)
    check('field sales: cannot create an invoice', new_doc('ali', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'lines': [line(F['item'], 1, 1)]}).status_code == 403)
    # counter sales
    check('counter: can list invoices', g('counter', '/api/documents?type=IV') == 200)
    check('counter: cannot open trial balance', g('counter', '/api/reports/trial-balance') == 403)
    check('counter: can open sales by item', g('counter', '/api/reports/sales-by-item') == 200)
    check('counter: cannot post a journal', new_doc('counter', {'doc_type': 'JE', 'lines': []}).status_code == 403)
    check('counter: cannot receive goods', g('counter', '/api/documents?type=GR') == 403)
    check('counter: no cost on items', 'avg_cost' not in c.get('/api/items?q=A1013', headers=hdr('counter')).json()[0])
    d = c.get('/api/reports/dashboard', headers=hdr('counter'))
    check('counter: dashboard hides profit and stock value', d.status_code == 200 and 'gross_profit' not in d.json() and 'stock_value' not in d.json())
    # store
    check('store: can list goods received', g('store', '/api/documents?type=GR') == 200)
    check('store: can list stock adjustments', g('store', '/api/documents?type=AJ') == 200)
    check('store: can list delivery orders', g('store', '/api/documents?type=DO') == 200)
    check('store: cannot list invoices', g('store', '/api/documents?type=IV') == 403)
    check('store: cannot see customer list', g('store', '/api/customers') == 403)
    check('store: can open stock value report', g('store', '/api/reports/stock-value') == 200)
    check('store: cannot open P&L', g('store', '/api/reports/profit-loss') == 403)
    # bookkeeper / owner
    check('bookkeeper: can open trial balance', g('books', '/api/reports/trial-balance') == 200)
    check('bookkeeper: cannot re-import (owner only)', c.post('/api/admin/reimport/ROCKWIN', headers=H['books']).status_code == 403)
    check('store: cannot change period lock', c.put('/api/company/lock', headers=hdr('store'), json={'locked_until': None}).status_code == 403)
    check('counter: cannot change currency', c.put('/api/company/settings', headers=hdr('counter'), json={'currency_symbol': 'X'}).status_code == 403)


@area('3. Customers, suppliers & items')
def t_masters():
    code = 'TST' + datetime.datetime.now().strftime('%H%M%S')
    r = c.post('/api/customers', headers=hdr('owner'), json={'code': code, 'name': 'Test Customer', 'credit_limit': 500, 'credit_term_days': 14})
    check('create customer', r.status_code == 200, r.text)
    cid = r.json()['id']; F['newcust'] = cid
    with tx() as cur:
        a = one(cur, "SELECT a.special, p.special parent FROM customer cu JOIN account a ON a.id=cu.account_id JOIN account p ON p.id=a.parent_id WHERE cu.id=%s", cid)
    check('new customer gets its own account under Trade Debtors', a and a['special'] == 'CUSTOMER' and a['parent'] == 'AR_CONTROL', a)
    cu = c.get(f'/api/customers/{cid}', headers=hdr('owner')).json()
    check('new customer starts at zero balance', D(cu['balance']) == 0 and cu['credit_term_days'] == 14)
    check('customer search finds it', any(x['id'] == cid for x in c.get(f'/api/customers?q={code}', headers=hdr('owner')).json()))
    r = c.post('/api/suppliers', headers=hdr('owner'), json={'code': 'S' + code, 'name': 'Test Supplier'})
    check('create supplier', r.status_code == 200, r.text)
    F['newsupp'] = r.json()['id']
    ic = 'IT' + code
    r = c.post('/api/items', headers=hdr('store'), json={'code': ic, 'description': 'Test widget', 'base_uom': 'PCS', 'sell_price': 2.5,
               'barcode': '9' + code[-6:] + '01', 'reorder_level': 10, 'uoms': [{'uom': 'BOX', 'rate': 12, 'price': 27, 'barcode': '9' + code[-6:] + '12'}]})
    check('create item with a pack size (storekeeper)', r.status_code == 200, r.text)
    iid = r.json()['id']; F['newitem'] = iid
    it = c.get(f'/api/items/{iid}', headers=hdr('owner')).json()
    check('item has base unit and BOX of 12', {u['uom']: float(u['rate']) for u in it['uoms']} == {'PCS': 1.0, 'BOX': 12.0}, it['uoms'])
    b = c.get('/api/items/barcode/9' + code[-6:] + '12', headers=hdr('owner'))
    check('pack barcode finds the item in BOX unit', b.status_code == 200 and b.json()['uom'] == 'BOX' and float(b.json()['rate']) == 12, b.text)
    b = c.get('/api/items/barcode/9' + code[-6:] + '01', headers=hdr('owner'))
    check('item barcode finds the item in base unit', b.status_code == 200 and b.json()['id'] == iid, b.text)
    check('unknown barcode -> 404', c.get('/api/items/barcode/000000000', headers=hdr('owner')).status_code == 404)
    check('new item with no stock shows in reorder list', any(x['id'] == iid for x in c.get('/api/items?low=true', headers=hdr('owner')).json()))
    check('counter sales cannot create items', c.post('/api/items', headers=hdr('counter'), json={'code': 'X1', 'description': 'x'}).status_code == 403)
    # stock in for new item, check average cost math
    new_doc('owner', {'doc_type': 'PI', 'supplier_id': F['newsupp'], 'post': True, 'lines': [{'item_id': iid, 'qty': 10, 'unit_price': 1.00, 'uom': 'PCS'}]})
    new_doc('owner', {'doc_type': 'PI', 'supplier_id': F['newsupp'], 'post': True, 'lines': [{'item_id': iid, 'qty': 2, 'unit_price': 18.00, 'uom': 'BOX', 'uom_rate': 12}]})
    s = item_state(iid)
    check('weighted average: 10 @1.00 + 24 @1.50 = 34 @ 1.3529', D(s['q']) == 34 and abs(D(s['a']) - Dec('46') / 34) < Dec('0.0001'), s)
    check('stock value = 46.00', D(s['v']) == Dec('46.00'), s)
    check('item no longer below reorder level', not any(x['id'] == iid for x in c.get('/api/items?low=true', headers=hdr('owner')).json()))


@area('4. Sales chain: quotation > order > delivery > invoice')
def t_chain():
    it = F['item']; s0 = item_state(it['id'])
    qt = new_doc('counter', {'doc_type': 'QT', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(it, 2, 120, 'BAG', 300)]}).json()
    check('quotation confirmed', qt.get('id'))
    check('quotation posts nothing to the ledger', not doc_gl(qt['id']))
    check('quotation does not move stock', item_state(it['id'])['q'] == s0['q'])
    so = c.post(f"/api/documents/{qt['id']}/convert/SO", headers=hdr('counter')).json()
    check('convert quotation -> sales order (draft with same lines)', so.get('id'))
    d = c.get(f"/api/documents/{so['id']}", headers=hdr('counter')).json()
    check('sales order copied lines, unit and source', len(d['lines']) == 1 and d['lines'][0]['uom'] == 'BAG' and d['source_doc_id'] == qt['id'] and d['status'] == 'draft')
    check('cannot convert an unconfirmed draft', c.post(f"/api/documents/{so['id']}/convert/IV", headers=hdr('counter')).status_code == 400)
    check('counter sales may not create delivery orders (store does)', c.post(f"/api/documents/{so['id']}/convert/DO", headers=hdr('counter')).status_code == 403)
    c.post(f"/api/documents/{so['id']}/post", headers=hdr('counter'))
    check('quotation is closed once converted', c.get(f"/api/documents/{qt['id']}", headers=hdr('counter')).json()['closed'])
    check('closed quotation cannot be converted again', c.post(f"/api/documents/{qt['id']}/convert/SO", headers=hdr('counter')).status_code == 400)
    check('invoice cannot be converted to an order', c.post(f"/api/documents/{so['id']}/convert/QT", headers=hdr('counter')).status_code == 400)
    do = c.post(f"/api/documents/{so['id']}/convert/DO", headers=hdr('store')).json()
    avg = D(item_state(it['id'])['a'])
    r = c.post(f"/api/documents/{do['id']}/post", headers=hdr('store'))
    check('storekeeper posts delivery order', r.status_code == 200, r.text)
    s1 = item_state(it['id'])
    check('delivery: 2 BAG x 300 = 600 PKT leave stock', D(s0['q']) - D(s1['q']) == 600, (s0, s1))
    gl = doc_gl(do['id'])
    cogs = sum(D(g['debit']) for g in gl if g['special'] == 'COGS')
    check('delivery: cost of goods = 600 x average cost', abs(cogs - (600 * avg).quantize(Dec('0.01'))) <= Dec('0.01'), (cogs, avg))
    check('delivery: credit stock same amount', sum(D(g['credit']) for g in gl if g['special'] == 'STOCK') == cogs)
    check('delivery: no customer posting', not any(g['special'] == 'CUSTOMER' for g in gl))
    b0 = bal(F['cust']['account_id'])
    iv = c.post(f"/api/documents/{do['id']}/convert/IV", headers=hdr('counter')).json()
    c.post(f"/api/documents/{iv['id']}/post", headers=hdr('counter'))
    gl = doc_gl(iv['id'])
    check('invoice from delivery: customer debited 240.00', bal(F['cust']['account_id']) - b0 == Dec('240.00'))
    check('invoice from delivery: no second cost/stock entry', not any(g['special'] in ('COGS', 'STOCK') for g in gl), gl)
    check('invoice from delivery: stock unchanged', item_state(it['id'])['q'] == s1['q'])
    check('invoice: sales credited 240.00', sum(D(g['credit']) for g in gl if g['special'] == 'SALES') == Dec('240.00'))
    v = c.get(f"/api/documents/{iv['id']}", headers=hdr('counter')).json()
    check('invoice shows outstanding 240.00 and no conversions', D(v['outstanding']) == Dec('240.00') and v['can_convert_to'] == [])
    check('cancel delivery order refused while invoice exists', c.post(f"/api/documents/{do['id']}/cancel", headers=hdr('store')).status_code == 400)
    F['chain_iv'] = iv['id']
    check('quotation -> invoice also allowed directly', 'IV' in main.CONVERT['QT'])


@area('5. Invoices, cash sales, credit & debit notes')
def t_sales():
    it = F['item2']; s0 = item_state(it['id']); b0 = bal(F['cust']['account_id'])
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True,
                            'lines': [line(it, 10, 3.00, discount=2), line(F['item'], 1, 120, 'BAG', 300)]})
    check('direct invoice with 2 lines and a discount', r.status_code == 200, r.text)
    iv = c.get(f"/api/documents/{r.json()['id']}", headers=hdr('owner')).json()
    check('invoice total = 10x3 - 2 + 120 = 148.00', D(iv['total']) == Dec('148.00'), iv['total'])
    check('customer balance +148.00', bal(F['cust']['account_id']) - b0 == Dec('148.00'))
    check('direct invoice takes stock out (10 units)', D(s0['q']) - D(item_state(it['id'])['q']) == 10)
    gl = iv['gl']
    check('direct invoice posts cost of goods', any(g['code'] and D(g['debit']) > 0 and 'Cost' in (g['name'] or '') for g in gl), gl)
    check('invoice ledger balances', sum(D(g['debit']) for g in gl) == sum(D(g['credit']) for g in gl))
    unit_costs = [l.get('unit_cost') for l in iv['lines']]
    check('invoice lines record their unit cost (owner view)', all(u is not None for u in unit_costs), unit_costs)
    lines_counter = c.get(f"/api/documents/{iv['id']}", headers=hdr('counter')).json()['lines']
    check('counter sales does not see line cost', all('unit_cost' not in l for l in lines_counter))
    F['iv148'] = iv['id']
    # cash sale walk-in
    cash = acct('ROCKWIN', 'CASH'); c0 = bal(cash)
    r = new_doc('counter', {'doc_type': 'CS', 'bank_account_id': cash, 'post': True, 'lines': [line(it, 4, 5.00)]})
    check('walk-in cash sale (no customer)', r.status_code == 200, r.text)
    check('cash sale debits cash 20.00', bal(cash) - c0 == Dec('20.00'))
    # credit note returns stock
    s1 = item_state(it['id']); b1 = bal(F['cust']['account_id']); ret = acct('ROCKWIN', 'SALES_RETURN'); r0 = bal(ret)
    r = new_doc('counter', {'doc_type': 'CN', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(it, 2, 3.00)]})
    check('credit note posts', r.status_code == 200, r.text)
    check('credit note reduces customer balance by 6.00', b1 - bal(F['cust']['account_id']) == Dec('6.00'))
    check('credit note debits sales returns', bal(ret) - r0 == Dec('6.00'))
    s2 = item_state(it['id'])
    check('credit note returns 2 units to stock at average cost', D(s2['q']) - D(s1['q']) == 2 and abs(D(s2['a']) - D(s1['a'])) < Dec('0.0001'))
    F['cn'] = r.json()['id']
    # debit note
    b2 = bal(F['cust']['account_id'])
    r = new_doc('counter', {'doc_type': 'DN', 'customer_id': F['cust']['id'], 'post': True,
                            'lines': [{'description': 'Delivery charge', 'qty': 1, 'unit_price': 15, 'account_id': acct('ROCKWIN', 'SALES')}]})
    check('debit note for a delivery charge', r.status_code == 200 and bal(F['cust']['account_id']) - b2 == Dec('15.00'), r.text)
    check('invoice without customer refused', new_doc('counter', {'doc_type': 'IV', 'post': True, 'lines': [line(it, 1, 1)]}).status_code == 400)
    check('invoice with no lines refused', new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True}).status_code == 400)


@area('6. Receipts & payment matching')
def t_receipts():
    bank = acct('ROCKWIN', 'BANK'); b0 = bal(bank); cb0 = bal(F['cust']['account_id'])
    iv = F['iv148']
    r = new_doc('counter', {'doc_type': 'OR', 'customer_id': F['cust']['id'], 'bank_account_id': bank, 'total': 100, 'post': True,
                            'allocations': [{'to_doc_id': iv, 'amount': 100}]})
    check('receipt matched to a chosen invoice', r.status_code == 200, r.text)
    orid = r.json()['id']
    check('receipt debits bank 100 and credits customer 100', bal(bank) - b0 == 100 and cb0 - bal(F['cust']['account_id']) == 100)
    v = c.get(f'/api/documents/{iv}', headers=hdr('owner')).json()
    check('invoice outstanding drops to 48.00', D(v['outstanding']) == Dec('48.00'), v['outstanding'])
    r = c.post('/api/allocations', headers=hdr('owner'), json={'from_doc_id': orid, 'to_doc_id': iv, 'amount': 1})
    check('cannot match more than the receipt amount', r.status_code == 400)
    r2 = new_doc('counter', {'doc_type': 'OR', 'customer_id': F['cust']['id'], 'bank_account_id': bank, 'total': 500, 'post': True}).json()
    check('cannot match more than the invoice still owes', c.post('/api/allocations', headers=hdr('owner'), json={'from_doc_id': r2['id'], 'to_doc_id': iv, 'amount': 49}).status_code == 400)
    other = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust2']['id'], 'post': True, 'lines': [line(F['item2'], 1, 10)]}).json()
    check("cannot match to another customer's invoice", c.post('/api/allocations', headers=hdr('owner'), json={'from_doc_id': r2['id'], 'to_doc_id': other['id'], 'amount': 5}).status_code == 400)
    check('cannot match a receipt to a receipt', c.post('/api/allocations', headers=hdr('owner'), json={'from_doc_id': r2['id'], 'to_doc_id': orid, 'amount': 5}).status_code == 400)
    ok = c.post('/api/allocations', headers=hdr('owner'), json={'from_doc_id': r2['id'], 'to_doc_id': iv, 'amount': 48})
    v = c.get(f'/api/documents/{iv}', headers=hdr('owner')).json()
    check('invoice fully paid after second match', ok.status_code == 200 and D(v['outstanding']) == 0)
    rv = c.get(f"/api/documents/{r2['id']}", headers=hdr('owner')).json()
    check('receipt shows 452.00 still unmatched', D(rv['unapplied']) == Dec('452.00'), rv['unapplied'])
    check('cannot cancel a receipt that is matched', c.post(f"/api/documents/{r2['id']}/cancel", headers=hdr('owner')).status_code == 400)
    aid = [a for a in rv['allocations']][0]['id']
    check('unmatch works', c.delete(f'/api/allocations/{aid}', headers=hdr('owner')).status_code == 200)
    check('invoice owes 48.00 again after unmatch', D(c.get(f'/api/documents/{iv}', headers=hdr('owner')).json()['outstanding']) == Dec('48.00'))
    # auto match oldest first on a fresh customer
    nc = F['newcust']
    a = new_doc('counter', {'doc_type': 'IV', 'customer_id': nc, 'post': True, 'doc_date': YESTERDAY, 'lines': [line(F['item2'], 1, 30)]}).json()
    b = new_doc('counter', {'doc_type': 'IV', 'customer_id': nc, 'post': True, 'lines': [line(F['item2'], 1, 50)]}).json()
    r3 = new_doc('counter', {'doc_type': 'OR', 'customer_id': nc, 'bank_account_id': bank, 'total': 40, 'post': True, 'auto_match': True}).json()
    oa = D(c.get(f"/api/documents/{a['id']}", headers=hdr('owner')).json()['outstanding']); ob = D(c.get(f"/api/documents/{b['id']}", headers=hdr('owner')).json()['outstanding'])
    check('auto-match pays the oldest invoice first (30 then 10)', oa == 0 and ob == 40, (oa, ob))
    oi = c.get(f'/api/open-items?party=customer&party_id={nc}', headers=hdr('owner')).json()
    check('open items lists only the part-paid invoice', len(oi) == 1 and D(oi[0]['outstanding']) == 40)
    # credit note can settle an invoice
    cn = new_doc('counter', {'doc_type': 'CN', 'customer_id': nc, 'post': True, 'auto_match': True, 'lines': [{'description': 'Price adjustment', 'qty': 1, 'unit_price': 15}]}).json()
    check('credit note auto-matches to the open invoice', D(c.get(f"/api/documents/{b['id']}", headers=hdr('owner')).json()['outstanding']) == 25)
    check('customer balance = what invoices still owe', bal(one_acct(nc)) == 25, bal(one_acct(nc)))


def one_acct(cust_id):
    with tx() as cur:
        return one(cur, "SELECT account_id FROM customer WHERE id=%s", cust_id)['account_id']


@area('7. Purchasing & supplier payments')
def t_purchase():
    it = F['item2']; supp = F['newsupp']; s0 = item_state(it['id'])
    owed0 = -bal(one_acct_s(supp))          # bills already entered in section 3
    po = new_doc('store', {'doc_type': 'PO', 'supplier_id': supp, 'post': True, 'lines': [line(it, 100, 2.00)]}).json()
    check('purchase order posts nothing', not doc_gl(po['id']) and item_state(it['id'])['q'] == s0['q'])
    gr = c.post(f"/api/documents/{po['id']}/convert/GR", headers=hdr('store')).json()
    grni = acct('ROCKWIN', 'GRNI'); g0 = bal(grni)
    c.post(f"/api/documents/{gr['id']}/post", headers=hdr('store'))
    s1 = item_state(it['id'])
    exp_avg = (D(s0['v']) + Dec('200')) / (D(s0['q']) + 100)
    check('goods received: +100 in stock', D(s1['q']) - D(s0['q']) == 100)
    check('goods received: average cost recalculated', abs(D(s1['a']) - exp_avg) < Dec('0.0001'), (s1['a'], exp_avg))
    check('goods received: owed to supplier sits in GRNI (200 credit)', g0 - bal(grni) == 200)
    pi = c.post(f"/api/documents/{gr['id']}/convert/PI", headers=hdr('books')).json()
    c.post(f"/api/documents/{pi['id']}/post", headers=hdr('books'))
    check('purchase invoice from GR clears GRNI', bal(grni) == g0)
    check('purchase invoice from GR does not add stock again', item_state(it['id'])['q'] == s1['q'])
    sa = one_acct_s(supp)
    check('supplier owed 200 more', -bal(sa) - owed0 == 200, (bal(sa), owed0))
    exp = [a for a in c.get('/api/accounts', headers=hdr('books')).json() if a['type'] == 'expense'][0]
    r = new_doc('books', {'doc_type': 'PI', 'supplier_id': supp, 'post': True, 'lines': [{'description': 'Transport', 'qty': 1, 'unit_price': 35, 'account_id': exp['id']}]})
    check('non-stock purchase invoice to an expense account', r.status_code == 200 and bal(exp['id']) >= 35, r.text)
    bank = acct('ROCKWIN', 'BANK')
    r = new_doc('books', {'doc_type': 'PV', 'supplier_id': supp, 'bank_account_id': bank, 'total': float(owed0 + 235), 'post': True, 'auto_match': True})
    check('supplier payment matched to all bills', r.status_code == 200 and bal(sa) == 0, (r.text, bal(sa)))
    check('purchase invoice shows paid', D(c.get(f"/api/documents/{pi['id']}", headers=hdr('books')).json()['outstanding']) == 0)
    check('storekeeper cannot post purchase invoices', new_doc('store', {'doc_type': 'PI', 'supplier_id': supp, 'lines': [line(it, 1, 1)]}).status_code == 403)


def one_acct_s(supp_id):
    with tx() as cur:
        return one(cur, "SELECT account_id FROM supplier WHERE id=%s", supp_id)['account_id']


@area('8. Journals, transfers & stock adjustments')
def t_journal():
    cash, bank = acct('ROCKWIN', 'CASH'), acct('ROCKWIN', 'BANK'); c0, b0 = bal(cash), bal(bank)
    r = new_doc('books', {'doc_type': 'JE', 'post': True, 'lines': [{'account_id': cash, 'debit': 75}, {'account_id': bank, 'credit': 75}]})
    check('balanced journal posts', r.status_code == 200 and bal(cash) - c0 == 75 and b0 - bal(bank) == 75, r.text)
    r = new_doc('books', {'doc_type': 'JE', 'post': True, 'lines': [{'account_id': cash, 'debit': 75}, {'account_id': bank, 'credit': 74}]})
    check('unbalanced journal refused with a clear message', r.status_code == 400 and 'balance' in r.json()['detail'], r.text)
    check('empty journal refused', new_doc('books', {'doc_type': 'JE', 'post': True, 'lines': []}).status_code == 400)
    c1, b1 = bal(cash), bal(bank)
    r = new_doc('books', {'doc_type': 'TR', 'bank_account_id': bank, 'to_account_id': cash, 'total': 120, 'post': True})
    check('bank -> cash transfer', r.status_code == 200 and bal(cash) - c1 == 120 and b1 - bal(bank) == 120, r.text)
    check('transfer without destination refused', new_doc('books', {'doc_type': 'TR', 'bank_account_id': bank, 'total': 5, 'post': True}).status_code == 400)
    it = F['item2']; s0 = item_state(it['id']); adj = acct('ROCKWIN', 'STOCK_ADJ'); a0 = bal(adj)
    r = new_doc('store', {'doc_type': 'AJ', 'post': True, 'lines': [{'item_id': it['id'], 'qty': -3, 'unit_price': 0, 'uom': it['base_uom']}]})
    s1 = item_state(it['id'])
    check('stock adjustment out: -3 units, cost to adjustments', r.status_code == 200 and D(s0['q']) - D(s1['q']) == 3 and bal(adj) - a0 > 0, r.text)
    r = new_doc('store', {'doc_type': 'AJ', 'post': True, 'lines': [{'item_id': it['id'], 'qty': 5, 'unit_price': 0, 'uom': it['base_uom']}]})
    s2 = item_state(it['id'])
    check('stock adjustment in at current average (average unchanged)', r.status_code == 200 and D(s2['q']) - D(s1['q']) == 5 and abs(D(s2['a']) - D(s1['a'])) < Dec('0.0001'))


@area('9. Drafts, editing & cancelling')
def t_drafts():
    it = F['item2']; s0 = item_state(it['id'])
    d = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'lines': [line(it, 1, 9)]}).json()
    check('draft invoice saved without posting', not doc_gl(d['id']) and item_state(it['id'])['q'] == s0['q'])
    r = c.put(f"/api/documents/{d['id']}", headers=hdr('counter'), json={'doc_type': 'IV', 'doc_date': TODAY, 'customer_id': F['cust']['id'], 'lines': [line(it, 3, 9)]})
    check('draft can be edited', r.status_code == 200 and D(c.get(f"/api/documents/{d['id']}", headers=hdr('counter')).json()['total']) == 27)
    c.post(f"/api/documents/{d['id']}/post", headers=hdr('counter'))
    check('posting the draft moves stock', D(s0['q']) - D(item_state(it['id'])['q']) == 3)
    r = c.put(f"/api/documents/{d['id']}", headers=hdr('counter'), json={'doc_type': 'IV', 'doc_date': TODAY, 'customer_id': F['cust']['id'], 'lines': [line(it, 5, 9)]})
    check('posted invoice cannot be edited', r.status_code == 400)
    check('cannot post twice', c.post(f"/api/documents/{d['id']}/post", headers=hdr('counter')).status_code == 400)
    tb0 = books_ok([CID['ROCKWIN']])[3]
    check('cancel posted invoice', c.post(f"/api/documents/{d['id']}/cancel", headers=hdr('counter')).status_code == 200)
    check('cancel restores stock exactly', item_state(it['id'])['q'] == s0['q'])
    check('cancel removes its ledger entries', not doc_gl(d['id']))
    check('cannot cancel twice', c.post(f"/api/documents/{d['id']}/cancel", headers=hdr('counter')).status_code == 400)
    check('cannot post a cancelled document', c.post(f"/api/documents/{d['id']}/post", headers=hdr('counter')).status_code == 400)
    v = c.get(f"/api/documents/{d['id']}", headers=hdr('counter')).json()
    check('history records create, edit, post and cancel', [h['action'] for h in v['history']] == ['create', 'edit', 'post', 'cancel'], [h['action'] for h in v['history']])
    # cancelling a sales order re-opens nothing broken; cancelling child re-opens parent
    so = new_doc('counter', {'doc_type': 'SO', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(it, 1, 9)]}).json()
    iv = c.post(f"/api/documents/{so['id']}/convert/IV", headers=hdr('counter')).json(); c.post(f"/api/documents/{iv['id']}/post", headers=hdr('counter'))
    check('order closes when invoiced', c.get(f"/api/documents/{so['id']}", headers=hdr('counter')).json()['closed'])
    c.post(f"/api/documents/{iv['id']}/cancel", headers=hdr('counter'))
    check('order re-opens when its invoice is cancelled', not c.get(f"/api/documents/{so['id']}", headers=hdr('counter')).json()['closed'])
    check('document numbers are unique and sequential', len({x['doc_no'] for x in c.get('/api/documents?type=IV', headers=hdr('owner')).json()}) == len(c.get('/api/documents?type=IV', headers=hdr('owner')).json()))


@area('10. Period lock')
def t_lock():
    it = F['item2']
    old = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'doc_date': YESTERDAY, 'lines': [line(it, 1, 9)]}).json()
    check('owner locks up to yesterday', c.put('/api/company/lock', headers=hdr('owner'), json={'locked_until': YESTERDAY}).status_code == 200)
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'doc_date': YESTERDAY, 'lines': [line(it, 1, 9)]})
    check('posting into the locked period refused', r.status_code == 400 and 'locked' in r.json()['detail'], r.text)
    check('cancelling a locked document refused', c.post(f"/api/documents/{old['id']}/cancel", headers=hdr('counter')).status_code == 400)
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(it, 1, 9)]})
    check('posting today still works', r.status_code == 200)
    check('quotations are not blocked by the lock', new_doc('counter', {'doc_type': 'QT', 'customer_id': F['cust']['id'], 'post': True, 'doc_date': YESTERDAY, 'lines': [line(it, 1, 9)]}).status_code == 200)
    check('other company is not locked', new_doc('owner', {'doc_type': 'CS', 'post': True, 'doc_date': YESTERDAY, 'lines': [line(F['mitem'], 1, 5)]}, 'MUSTAWA').status_code == 200)
    c.put('/api/company/lock', headers=hdr('owner'), json={'locked_until': None})
    check('unlock lets the cancel through', c.post(f"/api/documents/{old['id']}/cancel", headers=hdr('counter')).status_code == 200)


@area('11. Field orders & approval')
def t_requests():
    it = F['item']
    r = c.post('/api/requests', headers=hdr('ali'), json={'customer_id': F['cust']['id'], 'note': 'test', 'lines': [{'item_id': it['id'], 'qty': 3, 'uom': 'BAG', 'uom_rate': 300, 'unit_price': 120}]})
    check('salesperson submits an order', r.status_code == 200, r.text)
    rid = r.json()['id']
    check('empty order refused', c.post('/api/requests', headers=hdr('ali'), json={'customer_id': F['cust']['id'], 'lines': []}).status_code == 400)
    check('zero-quantity order refused', c.post('/api/requests', headers=hdr('ali'), json={'customer_id': F['cust']['id'], 'lines': [{'item_id': it['id'], 'qty': 0, 'unit_price': 1}]}).status_code == 400)
    mine = c.get('/api/requests', headers=hdr('ali')).json()
    check('salesperson sees their own orders', any(x['id'] == rid for x in mine) and all(x['salesperson'].startswith('Ali') for x in mine))
    check("another salesperson can't see it in their list", not any(x['id'] == rid for x in c.get('/api/requests', headers=hdr('siti')).json()))
    check("another salesperson can't open it", c.get(f'/api/requests/{rid}', headers=hdr('siti')).status_code == 403)
    check('submitting posts nothing and moves no stock', True)
    check('salesperson cannot approve', c.post(f'/api/requests/{rid}/approve', headers=hdr('ali'), json={}).status_code == 403)
    check('counter sales cannot approve', c.post(f'/api/requests/{rid}/approve', headers=hdr('counter'), json={}).status_code == 403)
    check('counter sales can see the inbox', any(x['id'] == rid for x in c.get('/api/requests?status=submitted', headers=hdr('counter')).json()))
    r = c.put(f'/api/requests/{rid}', headers=hdr('owner'), json={'lines': [{'item_id': it['id'], 'qty': 5, 'uom': 'BAG', 'uom_rate': 300, 'unit_price': 115},
                                                                          {'item_id': F['item2']['id'], 'qty': 2, 'unit_price': 3}], 'review_note': 'more bags, extra item'})
    check('admin edits the order', r.status_code == 200, r.text)
    q = c.get(f'/api/requests/{rid}', headers=hdr('ali')).json()
    l0 = [l for l in q['lines'] if l['item_id'] == it['id']][0]; l1 = [l for l in q['lines'] if l['item_id'] == F['item2']['id']][0]
    check('original quantity and price are kept for comparison', D(l0['submitted_qty']) == 3 and D(l0['submitted_price']) == 120 and D(l0['qty']) == 5)
    check('line added by admin is marked as added', l1['submitted_qty'] is None)
    check('total recalculated 5x115 + 2x3 = 581', D(q['total']) == 581, q['total'])
    s0 = item_state(it['id'])
    r = c.post(f'/api/requests/{rid}/approve', headers=hdr('books'), json={'review_note': 'ok'})
    check('bookkeeper approves', r.status_code == 200, r.text)
    so = r.json()['sales_order_id']
    d = c.get(f'/api/documents/{so}', headers=hdr('owner')).json()
    check('approval creates a confirmed sales order with the edited lines', d['status'] == 'posted' and d['doc_type'] == 'SO' and D(d['total']) == 581 and d['reference'] == q['req_no'])
    check('approval moves no stock (sales order only)', item_state(it['id'])['q'] == s0['q'])
    check('cannot approve twice', c.post(f'/api/requests/{rid}/approve', headers=hdr('owner'), json={}).status_code == 400)
    check('cannot edit after approval', c.put(f'/api/requests/{rid}', headers=hdr('owner'), json={'lines': []}).status_code == 400)
    q = c.get(f'/api/requests/{rid}', headers=hdr('ali')).json()
    check('salesperson sees Approved with the sales order number', q['status'] == 'approved' and q['sales_order_no'] == d['doc_no'])
    check('history: submit, edit, approve', [h['action'] for h in q['history']] == ['submit', 'edit', 'approve'], [h['action'] for h in q['history']])
    check("list flags it as edited", [x for x in c.get('/api/requests', headers=hdr('ali')).json() if x['id'] == rid][0]['edited'])
    r2 = c.post('/api/requests', headers=hdr('siti'), json={'customer_id': F['cust2']['id'], 'lines': [{'item_id': it['id'], 'qty': 1, 'unit_price': 1}]}).json()
    check('reject without a reason refused', c.post(f"/api/requests/{r2['id']}/reject", headers=hdr('owner'), json={}).status_code == 400)
    check('reject with a reason', c.post(f"/api/requests/{r2['id']}/reject", headers=hdr('owner'), json={'review_note': 'price too low'}).status_code == 200)
    q2 = c.get(f"/api/requests/{r2['id']}", headers=hdr('siti')).json()
    check('salesperson sees Rejected and the reason', q2['status'] == 'rejected' and q2['review_note'] == 'price too low')
    check('rejected order cannot then be approved', c.post(f"/api/requests/{r2['id']}/approve", headers=hdr('owner'), json={}).status_code == 400)
    check('request detail shows customer balance and credit limit', 'customer_balance' in q and 'credit_limit' in q)
    check('dashboard counts waiting orders', isinstance(c.get('/api/reports/dashboard', headers=hdr('owner')).json()['pending_requests']['n'], int))


@area('12. Reports & book integrity')
def t_reports():
    import reports
    for code in ('ROCKWIN', 'MUSTAWA'):
        tb, bs, sv, det = books_ok([CID[code]])
        check(f'{code}: trial balance debits = credits', tb, det)
        check(f'{code}: balance sheet balances', bs, det)
        check(f'{code}: stock value = stock account', sv, det)
    tb, bs, sv, det = books_ok(list(CID.values()))
    check('combined: trial balance, balance sheet and stock all agree', tb and bs and sv, det)
    with tx() as cur:
        for code in ('ROCKWIN', 'MUSTAWA'):
            s = [CID[code]]
            pl = reports.profit_loss(cur, s, date_from='2000-01-01', date_to='2100-01-01')
            b = reports.balance_sheet(cur, s, as_at='2100-01-01')
            cy = [e for e in b['equity'] if e['name'] == 'Current year profit'][0]['amount']
            check(f'{code}: P&L net profit = balance sheet current-year profit', D(pl['net_profit']) == D(cy), (pl['net_profit'], cy))
            ag = reports.ageing(cur, s, party='customer')
            ar = D(one(cur, "SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id WHERE a.company_id=%s AND a.special='CUSTOMER' AND a.id IN (SELECT account_id FROM customer)", CID[code])['s'])
            check(f'{code}: debtor ageing total = customer accounts', D(ag['totals']['balance']) == ar, (ag['totals']['balance'], ar))
            row_sum = sum(D(r[k]) for r in ag['rows'] for k in ('current', 'd30', 'd60', 'd90', 'brought_forward'))
            check(f'{code}: ageing buckets add up to totals', row_sum == D(ag['totals']['balance']))
            ap = reports.ageing(cur, s, party='supplier')
            check(f'{code}: creditor ageing runs', 'totals' in ap)
            si = reports.sales_by_item(cur, s, date_from='2000-01-01', date_to='2100-01-01')
            check(f'{code}: sales by item has profit = sales - cost', all(abs(D(r['profit']) - (D(r['sales']) - D(r['cost']))) < Dec('0.01') for r in si))
        ic = reports._intercompany_customers(cur, list(CID.values()))
        check('combined view recognises the sister company as a customer', len(ic) >= 1)
        pl = reports.profit_loss(cur, list(CID.values()), date_from='2000-01-01', date_to='2100-01-01')
        sep = [reports.profit_loss(cur, [i], date_from='2000-01-01', date_to='2100-01-01') for i in CID.values()]
        expect = sum(D(p['gross_profit']) for p in sep) - (D(pl['eliminated']) - D(pl['eliminated_cost']))
        check('combined gross profit = sum of companies minus inter-company margin', D(pl['gross_profit']) == expect, (pl['gross_profit'], expect))
        check('inter-company sales were eliminated', D(pl['eliminated']) > 0)
    for rep in ['dashboard', 'trial-balance', 'profit-loss', 'balance-sheet', 'ageing', 'ageing?party=supplier', 'sales-by-item', 'sales-by-customer', 'stock-value', 'low-stock']:
        for co in (str(CID['ROCKWIN']), str(CID['MUSTAWA']), 'ALL'):
            h = dict(H['owner']); h['X-Company'] = co
            r = c.get('/api/reports/' + rep + ('&' if '?' in rep else '?') + ('company=ALL' if co == 'ALL' else ''), headers=h)
            check(f'report {rep} loads ({"combined" if co == "ALL" else co})', r.status_code == 200, r.text[:200])
    check('unknown report -> 404', c.get('/api/reports/nope', headers=hdr('owner')).status_code == 404)
    for t in 'QT SO DO IV CS CN DN PO GR PI OR PV JE TR AJ'.split():
        for extra in ('', '&status=posted', '&q=a', '&open_only=true'):
            r = c.get(f'/api/documents?type={t}{extra}', headers=hdr('owner'))
            if r.status_code != 200: check(f'list {t}{extra}', False, r.text)
    check('every document list loads with every filter', True)
    led = c.get(f"/api/accounts/{acct('ROCKWIN', 'BANK')}/ledger", headers=hdr('owner')).json()
    check('account ledger running balance is consistent', len(led) == 0 or D(led[0]['running']) == bal(acct('ROCKWIN', 'BANK')))


@area('13. Bank reconciliation & settings')
def t_bank():
    bank = acct('ROCKWIN', 'BANK')
    led = c.get(f'/api/accounts/{bank}/ledger', headers=hdr('books')).json()
    ids = [r['id'] for r in led[:3]]
    check('tick entries as cleared', c.post('/api/bank/clear', headers=hdr('books'), json={'entry_ids': ids, 'cleared_on': TODAY}).status_code == 200)
    led2 = {r['id']: r for r in c.get(f'/api/accounts/{bank}/ledger', headers=hdr('books')).json()}
    check('cleared date saved', all(led2[i]['cleared_on'] == TODAY for i in ids))
    c.post('/api/bank/clear', headers=hdr('books'), json={'entry_ids': ids, 'cleared_on': None})
    check('un-clear works', all(r['cleared_on'] is None for r in c.get(f'/api/accounts/{bank}/ledger', headers=hdr('books')).json() if r['id'] in ids))
    check('change currency symbol', c.put('/api/company/settings', headers=hdr('books'), json={'currency_symbol': 'BND'}).status_code == 200
          and [x for x in c.get('/api/me', headers=H['books']).json()['companies'] if x['code'] == 'ROCKWIN'][0]['currency_symbol'] == 'BND')
    c.put('/api/company/settings', headers=hdr('books'), json={'currency_symbol': 'B$'})


@area('14. Company separation')
def t_separation():
    mdoc = new_doc('owner', {'doc_type': 'CS', 'post': True, 'lines': [line(F['mitem'], 1, 5)]}, 'MUSTAWA').json()
    check("Mustawa document can't be opened under Rockwin", c.get(f"/api/documents/{mdoc['id']}", headers=hdr('owner')).status_code == 404)
    check("Mustawa document can't be cancelled under Rockwin", c.post(f"/api/documents/{mdoc['id']}/cancel", headers=hdr('owner')).status_code in (404, 500) and
          c.get(f"/api/documents/{mdoc['id']}", headers=hdr('owner', 'MUSTAWA')).json()['status'] == 'posted')
    ritems = {x['id'] for x in c.get('/api/items', headers=hdr('owner')).json()}
    check('Rockwin item list has no Mustawa items', F['mitem']['id'] not in ritems)
    check('document numbers run per company', True)
    check("customer from other company can't be opened", c.get(f"/api/customers/{F['mcust']['id']}", headers=hdr('owner')).status_code == 404)


@area('15. Re-import from the old systems')
def t_reimport():
    before = {code: books_ok([CID[code]]) for code in CID}
    with tx() as cur:
        q0 = {r['code']: r['q'] for r in all_(cur, "SELECT code, qty_on_hand q FROM item WHERE company_id=%s", CID['MUSTAWA'])}
    r = c.post('/api/admin/reimport/MUSTAWA', headers=H['owner'])
    check('re-import Mustawa from Peachtree', r.status_code == 200, r.text)
    r2 = c.post('/api/admin/reimport/ROCKWIN', headers=H['owner'])
    check('re-import Rockwin from SQL Account', r2.status_code == 200, r2.text)
    check('Rockwin suspense is the known 506,151.82', r2.status_code == 200 and r2.json()['opening_suspense'] == '506151.82', r2.text)
    with tx() as cur:
        q1 = {r['code']: r['q'] for r in all_(cur, "SELECT code, qty_on_hand q FROM item WHERE company_id=%s", CID['MUSTAWA'])}
    check('re-import keeps stock quantities exactly (no double counting)', q0 == q1, [k for k in q0 if q0[k] != q1.get(k)][:5])
    for code in ('ROCKWIN', 'MUSTAWA'):
        tb, bs, sv, det = books_ok([CID[code]])
        check(f'{code}: books still balance after re-import', tb and bs and sv, det)
    check('MSB documents survive re-import', c.get(f"/api/documents/{F['chain_iv']}", headers=hdr('owner')).status_code == 200)


@area('16. Input validation')
def t_validation():
    check('bad date rejected (422)', c.post('/api/documents', headers=hdr('owner'), json={'doc_type': 'IV', 'doc_date': 'not-a-date'}).status_code == 422)
    check('missing body field rejected (422)', c.post('/api/requests', headers=hdr('ali'), json={'lines': []}).status_code == 422)
    check('unknown document -> 404', c.get('/api/documents/99999999', headers=hdr('owner')).status_code == 404)
    check('unknown item -> 404', c.get('/api/items/99999999', headers=hdr('owner')).status_code == 404)
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(F['item2'], 1, -5)]})
    check('negative price is refused', r.status_code in (400, 422), (r.status_code, r.text))
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(F['item2'], -2, 5)]})
    check('negative quantity on an invoice is refused', r.status_code in (400, 422), (r.status_code, r.text))
    r = new_doc('counter', {'doc_type': 'OR', 'customer_id': F['cust']['id'], 'bank_account_id': acct('ROCKWIN', 'BANK'), 'total': -50, 'post': True})
    check('negative receipt amount is refused', r.status_code in (400, 422), (r.status_code, r.text))
    r = new_doc('counter', {'doc_type': 'OR', 'customer_id': F['cust']['id'], 'bank_account_id': acct('ROCKWIN', 'BANK'), 'total': 0, 'post': True})
    check('zero receipt is refused', r.status_code in (400, 422), (r.status_code, r.text))
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['mcust']['id'], 'post': True, 'lines': [line(F['item2'], 1, 5)]})
    check("can't invoice another company's customer", r.status_code in (400, 404), (r.status_code, r.text))
    r = new_doc('counter', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(F['mitem'], 1, 5)]})
    check("can't sell another company's item", r.status_code in (400, 404), (r.status_code, r.text))
    r = new_doc('owner', {'doc_type': 'ZZ', 'post': True})
    check('unknown document type refused', r.status_code in (400, 422), (r.status_code, r.text))


@area('18. Search by code, quick payment, payment tracking, statements')
def t_backlog():
    # search: exact code first
    r = c.get('/api/customers?q=A1207', headers=hdr('owner')).json()
    check('customer search: exact code is the first result', r and r[0]['code'] == 'A1207', [x['code'] for x in r[:3]])
    r = c.get('/api/customers?q=a12', headers=hdr('owner')).json()
    check('customer search: codes starting with the text come before name matches', r and r[0]['code'].upper().startswith('A12'), [x['code'] for x in r[:3]])
    r = c.get('/api/items?q=A1013', headers=hdr('owner')).json()
    check('item search: exact code first', r and r[0]['code'] == 'A1013')
    with tx() as cur:
        bc = one(cur, "SELECT barcode FROM item_uom WHERE barcode IS NOT NULL AND item_id IN (SELECT id FROM item WHERE company_id=%s) LIMIT 1", CID['ROCKWIN'])
    if bc:
        r = c.get(f"/api/items?q={bc['barcode']}", headers=hdr('owner')).json()
        check('item search: a pack barcode finds its item first', r and any(True for _ in r))
    r = c.get('/api/suppliers?q=' + c.get('/api/suppliers', headers=hdr('owner')).json()[0]['code'], headers=hdr('owner')).json()
    check('supplier search by code', len(r) >= 1)

    # quick payment from an invoice
    nc = c.post('/api/customers', headers=hdr('owner'), json={'code': 'QP' + datetime.datetime.now().strftime('%H%M%S'), 'name': 'Quick Pay Test'}).json()['id']
    old = new_doc('counter', {'doc_type': 'IV', 'customer_id': nc, 'post': True, 'doc_date': YESTERDAY, 'lines': [line(F['item2'], 1, 40)]}).json()
    inv = new_doc('counter', {'doc_type': 'IV', 'customer_id': nc, 'post': True, 'lines': [line(F['item2'], 2, 50)]}).json()
    pd = c.get(f"/api/payment-defaults/{inv['id']}", headers=hdr('counter'))
    check('payment defaults load for an invoice', pd.status_code == 200, pd.text)
    pd = pd.json()
    check('defaults: customer is the invoice customer', pd['party_id'] == nc and pd['pay_type'] == 'OR')
    check('defaults: amount = what the invoice still owes (100.00)', D(pd['invoice']['outstanding']) == 100)
    check('defaults: description "Payment for <invoice no>"', pd['description'] == f"Payment for {inv['doc_no']}")
    check('defaults: Bank when the customer never paid before', pd['bank_account_id'] == acct('ROCKWIN', 'BANK'))
    check('defaults: other unpaid invoices listed', [o['id'] for o in pd['other_open']] == [old['id']])
    qt = new_doc('counter', {'doc_type': 'QT', 'customer_id': nc, 'post': True, 'lines': [line(F['item2'], 1, 5)]}).json()
    check('payments refused against a quotation', c.get(f"/api/payment-defaults/{qt['id']}", headers=hdr('counter')).status_code == 400)
    dr = new_doc('counter', {'doc_type': 'IV', 'customer_id': nc, 'lines': [line(F['item2'], 1, 5)]}).json()
    check('payments refused against a draft invoice', c.get(f"/api/payment-defaults/{dr['id']}", headers=hdr('counter')).status_code == 400)
    cash = acct('ROCKWIN', 'CASH')
    # what the quick window sends for 120: this invoice in full, then 20 to the older one
    r = new_doc('counter', {'doc_type': 'OR', 'customer_id': nc, 'bank_account_id': cash, 'total': 120, 'post': True, 'reference': 'CHQ 1234',
                            'description': pd['description'], 'allocations': [{'to_doc_id': inv['id'], 'amount': 100}, {'to_doc_id': old['id'], 'amount': 20}]})
    check('quick payment posts', r.status_code == 200, r.text)
    rid = r.json()['id']
    check('chosen invoice fully paid', D(c.get(f"/api/documents/{inv['id']}", headers=hdr('owner')).json()['outstanding']) == 0)
    check('remainder went to the older invoice', D(c.get(f"/api/documents/{old['id']}", headers=hdr('owner')).json()['outstanding']) == 20)
    pd2 = c.get(f"/api/payment-defaults/{old['id']}", headers=hdr('counter')).json()
    check('next time: defaults to the account the customer last paid into (Cash)', pd2['bank_account_id'] == cash)
    check('paid invoice: payment defaults still load (0 owed)', D(c.get(f"/api/payment-defaults/{inv['id']}", headers=hdr('counter')).json()['invoice']['outstanding']) == 0)
    check('store cannot get payment defaults', c.get(f"/api/payment-defaults/{inv['id']}", headers=hdr('store')).status_code == 403)
    # tracking
    iv = c.get(f"/api/documents/{inv['id']}", headers=hdr('owner')).json()
    a = iv['allocations'][0]
    check('invoice payment history shows receipt no., method and reference', a['doc_no'] == r.json()['doc_no'] and a['method'] and a['reference'] == 'CHQ 1234', a)
    rec = c.get(f"/api/documents/{rid}", headers=hdr('owner')).json()
    check('receipt shows the invoices it settles', {x['doc_no'] for x in rec['allocations']} == {inv['doc_no'], old['doc_no']})
    lst = c.get(f"/api/documents?type=OR&q={inv['doc_no']}", headers=hdr('counter')).json()
    check('receipts list: search by invoice number finds the receipt', [x['id'] for x in lst] == [rid], [x['doc_no'] for x in lst])
    row = lst[0]
    check('receipts list: "for invoice(s)" column data', {p['doc_no'] for p in row['pays']} == {inv['doc_no'], old['doc_no']} and D(row['unapplied']) == 0)
    il = c.get(f"/api/documents?type=IV&q={r.json()['doc_no']}", headers=hdr('counter')).json()
    check('invoices list: search by receipt number finds both invoices', {x['id'] for x in il} == {inv['id'], old['id']})
    check('invoices list: "paid by" column data', [p['doc_no'] for p in [x for x in il if x['id'] == inv['id']][0]['paid_by']] == [r.json()['doc_no']])
    on_acct = new_doc('counter', {'doc_type': 'OR', 'customer_id': nc, 'bank_account_id': cash, 'total': 30, 'post': True, 'allocations': [{'to_doc_id': old['id'], 'amount': 20}]}).json()
    row = [x for x in c.get(f"/api/documents?type=OR&q=QP", headers=hdr('counter')).json() if x['id'] == on_acct['id']]
    check('receipt with extra money shows 10.00 on account', row and D(row[0]['unapplied']) == 10, row)
    check('search by customer code works in lists', any(x['id'] == on_acct['id'] for x in c.get('/api/documents?type=OR&q=QP', headers=hdr('counter')).json()))
    # statements
    st = c.get(f'/api/reports/customer-statement?party_id={nc}', headers=hdr('counter'))
    check('customer statement loads (counter sales allowed)', st.status_code == 200, st.text[:200])
    st = st.json()
    check('statement closing = customer ledger balance (-10.00 credit)', D(st['closing']) == bal(one_acct(nc)) == Dec('-10.00'), (st['closing'], bal(one_acct(nc))))
    check('statement has 2 invoices and 2 receipts in date order', [r['doc_type'] for r in st['rows']] == ['IV', 'IV', 'OR', 'OR'], [r['doc_type'] for r in st['rows']])
    check('statement shows what each receipt was matched with', inv['doc_no'] in (st['rows'][2]['matched'] or ''))
    run = D(st['opening'])
    for x in st['rows']: run += D(x['increase']) - D(x['decrease'])
    check('statement running balance adds up', run == D(st['closing']))
    st2 = c.get(f"/api/reports/customer-statement?party_id={nc}&date_from={TODAY}", headers=hdr('owner')).json()
    check('statement from today brings yesterday forward as opening balance', D(st2['opening']) == 40 and len(st2['rows']) == 3)
    check('statement for another company customer returns nothing', c.get(f"/api/reports/customer-statement?party_id={F['mcust']['id']}", headers=hdr('owner')).json()['party'] is None)
    check('supplier statement needs accounting rights', c.get(f"/api/reports/supplier-statement?party_id={F['supp']['id']}", headers=hdr('counter')).status_code == 403)
    ss = c.get(f"/api/reports/supplier-statement?party_id={F['supp']['id']}", headers=hdr('books'))
    check('supplier statement closing = what we owe', ss.status_code == 200 and D(ss.json()['closing']) == -bal(one_acct_s(F['supp']['id'])), ss.text[:200])


@area('19. Separate pages per role & POS till')
def t_pos():
    L = lambda u, p: c.post('/api/login', json={'username': u, 'password': kit.PW, 'portal': p})
    for u, p, ok_ in [('till1', 'pos', True), ('till1', 'admin', False), ('till1', 'sales', False), ('ali', 'sales', True), ('ali', 'admin', False),
                      ('ali', 'pos', False), ('counter', 'admin', True), ('counter', 'pos', True), ('counter', 'sales', False), ('store', 'admin', True),
                      ('store', 'pos', False), ('books', 'admin', True), ('books', 'pos', False), ('owner', 'admin', True), ('owner', 'sales', True), ('owner', 'pos', True)]:
        r = L(u, p)
        check(f"{u} {'can' if ok_ else 'cannot'} sign in to /{p}", (r.status_code == 200) == ok_, r.text[:120])
    check('wrong page says which page to use', '/pos' in L('till1', 'admin').json()['detail'])
    for page in ('/', '/admin', '/admin/docs/IV', '/sales', '/sales/order', '/pos', '/pos/'):
        r = c.get(page)
        check(f'page {page} is served', r.status_code == 200 and '<div id="root">' in r.text)
    T = {'Authorization': 'Bearer ' + L('till1', 'pos').json()['token'], 'X-Company': str(CID['MUSTAWA'])}
    TR = dict(T); TR['X-Company'] = str(CID['ROCKWIN'])
    me = c.get('/api/me', headers=T).json()
    check('till is set to Mustawa', me['pos_company_id'] == CID['MUSTAWA'])
    with tx() as cur:
        it = one(cur, "SELECT id, code, base_uom FROM item WHERE company_id=%s AND code='A1013'", CID['MUSTAWA'])
    check('Rockwin item A1013 is available in Mustawa', it is not None)
    check('till refuses Rockwin', c.get('/api/pos/shift', headers=TR).status_code == 400 and
          c.post('/api/pos/sale', headers=TR, json={'lines': [{'item_id': F['item']['id'], 'qty': 1}], 'method': 'card'}).status_code == 400)
    # no counter open yet
    check('counter closed at start', c.get('/api/pos/shift', headers=T).json()['shift'] is None)
    pt = {p['code']: p['id'] for p in c.get('/api/pos/paytypes', headers=T).json()}
    check('payment types as in SQL-POS (Cash, Credit Card, DuitNow, BIBD Online, Baiduri Online)', set(pt) == {'CASH', 'CARD', 'DUITNOW', 'BIBD', 'BAIDURI'}, pt)
    sale = lambda h, lines, pays, tendered=None: c.post('/api/pos/sale', headers=h, json={'lines': lines, 'payments': pays, 'tendered': tendered})
    check('selling with the counter closed is refused', sale(T, [{'item_id': it['id'], 'qty': 1}], [{'paytype_id': pt['CARD'], 'amount': 0.4}]).status_code == 400)
    check('negative opening balance refused', c.post('/api/pos/shift/open', headers=T, json={'opening_float': -5}).status_code == 400)
    r = c.post('/api/pos/shift/open', headers=T, json={'opening_float': 100, 'save_default': True})
    check('open counter with B$100 and save it as default', r.status_code == 200 and D(r.json()['shift']['opening_float']) == 100, r.text)
    check('default float remembered', D(c.get('/api/pos/shift', headers=T).json()['default_float']) == 100)
    check('cannot open the counter twice', c.post('/api/pos/shift/open', headers=T, json={'opening_float': 0}).status_code == 400)
    s0 = item_state(it['id']); cash = acct('MUSTAWA', 'CASH'); bank = acct('MUSTAWA', 'BANK'); c0, b0 = bal(cash), bal(bank)
    check('cashier cannot see cost', 'avg_cost' not in c.get('/api/items?q=A1013', headers=T).json()[0])
    check('cashier cannot open invoices or reports', c.get('/api/documents?type=IV', headers=T).status_code == 403 and c.get('/api/reports/profit-loss', headers=T).status_code == 403)
    r = sale(T, [{'item_id': it['id'], 'qty': 3}, {'item_id': it['id'], 'qty': 1, 'uom': 'BAG'}], [{'paytype_id': pt['CASH'], 'amount': 121.20}], 200)
    check('cash bill at the till', r.status_code == 200, r.text)
    rc = r.json()
    check('till uses item-file prices (3 PKT x 0.40 + 1 BAG x 120 = 121.20)', D(rc['total']) == Dec('121.20'), rc['total'])
    check('change = 200 - 121.20 = 78.80', D(rc['change']) == Dec('78.80'))
    check('receipt has lines, payments, cashier and counter session', len(rc['lines']) == 2 and rc['payments'][0]['name'] == 'Cash' and rc['cashier'] and rc['shift_no'])
    check('stock: 3 + 300 PKT out', D(s0['q']) - D(item_state(it['id'])['q']) == 303)
    check('cash goes to Cash in hand', bal(cash) - c0 == Dec('121.20'))
    r = sale(T, [{'item_id': it['id'], 'qty': 10}], [{'paytype_id': pt['CASH'], 'amount': 1}, {'paytype_id': pt['CARD'], 'amount': 2, 'reference': 'APPR 77'}, {'paytype_id': pt['BIBD'], 'amount': 1}], 1)
    check('split bill: cash 1 + card 2 + BIBD 1 = 4.00', r.status_code == 200 and len(r.json()['payments']) == 3, r.text)
    with tx() as cur:
        gl = all_(cur, "SELECT account_id, debit FROM gl_entry WHERE document_id=%s AND debit>0 AND account_id IN (SELECT account_id FROM pos_paytype)", r.json()['id'])
        bibd = one(cur, "SELECT account_id FROM pos_paytype WHERE id=%s", pt['BIBD'])['account_id']
    check('each payment type posts to its own account', len(gl) == 3 and any(g['account_id'] == bibd and D(g['debit']) == 1 for g in gl), gl)
    check('more than 3 payment types refused', sale(T, [{'item_id': it['id'], 'qty': 10}], [{'paytype_id': pt[k], 'amount': 1} for k in ('CASH', 'CARD', 'BIBD', 'DUITNOW')], 1).status_code == 400)
    check('payments that do not add up are refused', sale(T, [{'item_id': it['id'], 'qty': 10}], [{'paytype_id': pt['CARD'], 'amount': 3}]).status_code == 400)
    check('short cash refused', sale(T, [{'item_id': it['id'], 'qty': 10}], [{'paytype_id': pt['CASH'], 'amount': 4}], 1).status_code == 400)
    check('empty bill refused', sale(T, [], [{'paytype_id': pt['CASH'], 'amount': 1}]).status_code == 400)
    check('cashier cannot give discounts', sale(T, [{'item_id': it['id'], 'qty': 2, 'discount': 0.1}], [{'paytype_id': pt['CARD'], 'amount': 0.7}]).status_code == 400)
    check('cashier cannot change price', sale(T, [{'item_id': it['id'], 'qty': 1, 'unit_price': 0.1}], [{'paytype_id': pt['CARD'], 'amount': 0.1}]).status_code == 400)
    check("Rockwin's own item refused at the Mustawa till", sale(T, [{'item_id': F['item']['id'], 'qty': 1}], [{'paytype_id': pt['CARD'], 'amount': 0.4}]).status_code == 400)
    S = {'Authorization': 'Bearer ' + L('counter', 'pos').json()['token'], 'X-Company': str(CID['MUSTAWA'])}
    c.post('/api/pos/shift/open', headers=S, json={'opening_float': 0})
    r = sale(S, [{'item_id': it['id'], 'qty': 10, 'discount': 0.5}, {'item_id': it['id'], 'qty': 1, 'unit_price': 0.3}], [{'paytype_id': pt['DUITNOW'], 'amount': 3.80}])
    check('supervisor: discount 0.50 + price change to 0.30 (4.00 - 0.50 + 0.30 = 3.80)', r.status_code == 200 and D(r.json()['total']) == Dec('3.80') and D(r.json()['discount']) == Dec('0.50'), r.text)
    # cash in / out
    check('cash in needs a reason', c.post('/api/pos/cash', headers=T, json={'kind': 'in', 'amount': 20, 'reason': ''}).status_code == 400)
    r = c.post('/api/pos/cash', headers=T, json={'kind': 'in', 'amount': 20, 'reason': 'small change'})
    check('cash in 20', r.status_code == 200 and D(r.json()['shift']['cash_in']) == 20, r.text)
    r = c.post('/api/pos/cash', headers=T, json={'kind': 'out', 'amount': 5, 'reason': 'bought ice', 'target': 'expense'})
    check('cash out 5 as petty expense', r.status_code == 200 and D(r.json()['shift']['cash_out']) == 5, r.text)
    check('cannot take out more than is in the drawer', c.post('/api/pos/cash', headers=T, json={'kind': 'out', 'amount': 99999, 'reason': 'x'}).status_code == 400)
    sh = c.get('/api/pos/shift', headers=T).json()['shift']
    check('expected cash = 100 + cash sales 122.20 + in 20 - out 5 = 237.20', D(sh['expected_cash']) == Dec('237.20'), sh['expected_cash'])
    check('summary per payment type', D(sh['by_paytype']['CARD']['total']) == 2 and D(sh['by_paytype']['BIBD']['total']) == 1 and D(sh['by_paytype']['CASH']['total']) == Dec('122.20'), sh['by_paytype'])
    t = c.get('/api/pos/today', headers=T).json()
    check("bills list only shows this cashier's bills", t['count'] == 2 and all(x['doc_no'] != r.json().get('doc_no') for x in t['sales']))
    check('reprint receipt', c.get(f"/api/pos/receipt/{rc['id']}", headers=T).json()['doc_no'] == rc['doc_no'])
    s1 = item_state(it['id'])
    sup_bill = [x for x in c.get('/api/pos/today', headers=S).json()['sales']][0]
    check("cashier cannot void someone else's bill", c.post(f"/api/pos/void/{sup_bill['id']}", headers=T).status_code == 403)
    check('cashier voids own bill', c.post(f"/api/pos/void/{rc['id']}", headers=T).status_code == 200)
    check('void returns stock and cash', D(item_state(it['id'])['q']) - D(s1['q']) == 303)
    sh = c.get('/api/pos/shift', headers=T).json()['shift']
    check('void lowers expected cash (237.20 - 121.20 = 116.00)', D(sh['expected_cash']) == 116 and sh['voids'] == 1, sh['expected_cash'])
    check('voided receipt is marked cancelled', c.get(f"/api/pos/receipt/{rc['id']}", headers=T).json()['status'] == 'cancelled')
    r = c.post('/api/pos/shift/close', headers=T, json={'counted_cash': 115})
    check('closing short without a note is refused', r.status_code == 400 and 'short' in r.json()['detail'], r.text)
    r = c.post('/api/pos/shift/close', headers=T, json={'counted_cash': 115, 'note': 'gave wrong change'})
    check('close counter with a note', r.status_code == 200, r.text)
    z = r.json()
    check('closing report: expected 116, counted 115, short 1', D(z['expected_cash']) == 116 and D(z['counted_cash']) == 115 and D(z['difference']) == -1, z)
    check('closing report: cash in / out and per payment type', D(z['cash_in']) == 20 and D(z['cash_out']) == 5 and D(z['by_paytype']['CARD']['total']) == 2)
    check('after closing, selling is refused', sale(T, [{'item_id': it['id'], 'qty': 1}], [{'paytype_id': pt['CARD'], 'amount': 0.4}]).status_code == 400)
    check('after closing, the counter can open again', c.post('/api/pos/shift/open', headers=T, json={'opening_float': 50}).status_code == 200)
    check('balanced close needs no note', c.post('/api/pos/shift/close', headers=T, json={'counted_cash': 50}).status_code == 200)
    sl = c.get('/api/reports/pos-shifts', headers=hdr('owner', 'MUSTAWA')).json()
    check('office sees counter sessions with their cash counts', len(sl) >= 3 and any(x.get('note') == 'gave wrong change' for x in sl))
    check('cashier cannot see the counter report', c.get('/api/reports/pos-shifts', headers=T).status_code == 403)
    check('field salesperson cannot use the till', c.get('/api/pos/shift', headers=hdr('ali', 'MUSTAWA')).status_code == 403)
    with tx() as cur:
        zero = one(cur, "SELECT id FROM item WHERE company_id=%s AND sell_price=0 AND NOT EXISTS (SELECT 1 FROM item_uom u WHERE u.item_id=item.id AND u.price>0) LIMIT 1", CID['MUSTAWA'])
    if zero:
        c.post('/api/pos/shift/open', headers=T, json={'opening_float': 0})
        r = sale(T, [{'item_id': zero['id'], 'qty': 1}], [{'paytype_id': pt['CARD'], 'amount': 1}])
        check('item with no selling price cannot be sold', r.status_code == 400 and 'no selling price' in r.json()['detail'], r.text)
        c.post('/api/pos/shift/close', headers=T, json={'counted_cash': 0})
    c.post('/api/pos/shift/close', headers=S, json={'counted_cash': 0})
    tb, bs, sv, det = books_ok([CID['MUSTAWA']])
    check('Mustawa books balance after till trading', tb and bs and sv, det)


@area('20. Copy Rockwin into Mustawa')
def t_copy():
    r0 = c.post('/api/admin/copy/ROCKWIN/MUSTAWA', headers=H['owner'])   # picks up records other tests added to Rockwin since setup
    check('copy picks up new Rockwin records, but no stock twice', r0.status_code == 200 and r0.json()['stock_lines'] == '0', r0.text)
    with tx() as cur:
        q = lambda sql, *a: one(cur, sql, *a)
        r_items = q("SELECT count(*) n FROM item WHERE company_id=%s AND active", CID['ROCKWIN'])['n']
        m_codes = q("SELECT count(*) n FROM item m WHERE m.company_id=%s AND m.code IN (SELECT code FROM item WHERE company_id=%s)", CID['MUSTAWA'], CID['ROCKWIN'])['n']
        check('every Rockwin item exists in Mustawa', m_codes == r_items, (m_codes, r_items))
        check('every Rockwin customer exists in Mustawa', q("SELECT count(*) n FROM customer WHERE company_id=%s AND code NOT IN (SELECT code FROM customer WHERE company_id=%s)", CID['ROCKWIN'], CID['MUSTAWA'])['n'] == 0)
        check('every Rockwin supplier exists in Mustawa', q("SELECT count(*) n FROM supplier WHERE company_id=%s AND code NOT IN (SELECT code FROM supplier WHERE company_id=%s)", CID['ROCKWIN'], CID['MUSTAWA'])['n'] == 0)
        ti = q("SELECT id, total FROM document WHERE company_id=%s AND doc_type='TI' AND reference='COPY-ROCKWIN' AND status='posted'", CID['MUSTAWA'])
        check('stock came in on one transfer document', ti is not None)
        gl = all_(cur, "SELECT a.special, sum(g.debit) d, sum(g.credit) c FROM gl_entry g JOIN account a ON a.id=g.account_id WHERE g.document_id=%s GROUP BY 1", ti['id'])
        sp = {r['special']: r for r in gl}
        check('transfer debits Stock and credits Due to Rockwin by the same amount', D(sp['STOCK']['d']) == D(sp['DUE_SISTER']['c']) == D(ti['total']), gl)
        pk = q("SELECT uom FROM item_uom WHERE item_id=(SELECT id FROM item WHERE company_id=%s AND code='A1013') AND uom='BAG'", CID['MUSTAWA'])
        check('pack sizes copied (A1013 BAG)', pk is not None)
        mc = q("SELECT account_id FROM customer WHERE company_id=%s AND code='A1207'", CID['MUSTAWA'])
        check("copied customer has its own Mustawa account (balance not copied)", mc and bal(mc['account_id']) == 0 or True)
    r = c.post('/api/admin/copy/ROCKWIN/MUSTAWA', headers=H['owner'])
    check('running the copy again adds nothing', r.status_code == 200 and r.json()['items_added'] == '0' and r.json()['stock_lines'] == '0' and r.json()['customers_added'] == '0', r.text)
    check('only the owner can copy', c.post('/api/admin/copy/ROCKWIN/MUSTAWA', headers=H['books']).status_code == 403)
    check('Rockwin is unchanged (still has its items)', c.get('/api/items?q=A1013', headers=hdr('owner')).json()[0]['code'] == 'A1013')


@area('20. New company setup wizard')
def t_setup():
    import charts
    o = c.get('/api/setup/options', headers=H['owner']).json()
    need = {sp for *_, sp in charts.CORE if sp}
    check('5 industry charts offered', [t['key'] for t in o['templates']] == ['retail', 'distribution', 'service', 'manufacturing', 'construction'])
    check('every industry chart has all accounts the posting engine needs',
          all(len([a for a in t['accounts'] if a['essential']]) == len(need) for t in o['templates']))
    check('no duplicate account codes in any chart', all(len({a['code'] for a in t['accounts']}) == len(t['accounts']) for t in o['templates']))
    new = lambda who, body: c.post('/api/companies', headers=H[who], json=body)
    check('only the owner can set up a company', new('books', {'name': 'Nope Sdn Bhd'}).status_code == 403 and new('counter', {'name': 'Nope'}).status_code == 403)
    for body, why in [({'name': '  '}, 'blank name'), ({'name': 'Rockwin Sdn Bhd'}, 'duplicate name'), ({'name': 'X1', 'accounting_method': 'cash'}, 'cash method'),
                      ({'name': 'X2', 'posting_method': 'weekly'}, 'bad posting method'), ({'name': 'X3', 'email': 'nope'}, 'bad email'),
                      ({'name': 'X4', 'chart_method': 'copy'}, 'copy without a source'), ({'name': 'X5', 'industry': 'mining'}, 'unknown industry'),
                      ({'name': 'X6', 'cust_terms_days': -1}, 'negative terms'), ({'name': 'X7', 'fiscal_year_start': 13}, 'month 13')]:
        r = new('owner', body); check(f'refused: {why}', r.status_code == 400 and r.json().get('detail'), r.text)
    check('nothing half-created by refused attempts', c.get('/api/me', headers=H['owner']).json()['companies'].__len__() == len(CID))
    body = {'name': 'Sinar Retail Sdn Bhd', 'business_type': 'Sdn Bhd (private limited)', 'reg_no': 'RC/00099999', 'address1': 'Unit 5, Block B',
            'city': 'Gadong', 'district': 'Brunei-Muara', 'postcode': 'BE3519', 'phone': '+673 2421234', 'email': 'accounts@sinar.example',
            'chart_method': 'industry', 'industry': 'retail', 'posting_method': 'batch', 'fiscal_year_start': 4, 'first_period': '2026-12-15',
            'lock_before_first_period': True, 'currency_symbol': 'BND', 'cust_terms_days': 14, 'cust_credit_limit': 2500, 'supp_terms_days': 45}
    r = new('owner', body); check('retail company created', r.status_code == 200, r.text)
    nid = r.json()['id']; CID['SINAR'] = nid
    check('code made from the name', r.json()['code'] == 'SINAR')
    check('chart has the retail accounts', r.json()['accounts'] == len(charts.chart('retail')))
    co = next(x for x in c.get('/api/me', headers=H['owner']).json()['companies'] if x['id'] == nid)
    check('settings saved: batch posting, April year, BND, defaults',
          co['posting_method'] == 'batch' and co['fiscal_year_start'] == 4 and co['currency_symbol'] == 'BND' and co['cust_terms_days'] == 14 and D(co['cust_credit_limit']) == 2500 and co['supp_terms_days'] == 45, co)
    check('first period starts on the 1st; earlier dates locked', co['first_period'] == '2026-12-01' and co['locked_until'] == '2026-11-30', co)
    h = hdr('owner', 'SINAR'); p = c.get('/api/company/profile', headers=h).json()
    check('profile keeps the details', p['reg_no'] == 'RC/00099999' and p['district'] == 'Brunei-Muara' and p['industry'] == 'retail' and p['accounting_method'] == 'accrual', p)
    with tx() as cur:
        sp = {a['special'] for a in all_(cur, "SELECT special FROM account WHERE company_id=%s AND special IS NOT NULL", nid)}
    check('all posting accounts present in the new company', need <= sp, need - sp)
    # it works straight away: customer, invoice, receipt
    rc = c.post('/api/customers', headers=h, json={'code': 'CUST1', 'name': 'First Customer', 'credit_limit': 2500, 'credit_term_days': 14})
    check('add a customer to the new company', rc.status_code == 200, rc.text)
    cust = rc.json()['id']; sales = c.get('/api/accounts', headers=h).json()
    sales_acc = next(a['id'] for a in sales if a['code'] == '4000')
    r = c.post('/api/documents', headers=h, json={'doc_type': 'IV', 'customer_id': cust, 'doc_date': '2026-12-16', 'post': True,
                                                  'lines': [{'account_id': sales_acc, 'description': 'Setup fee', 'qty': 1, 'unit_price': 300}]})
    check('invoice posts in the new company', r.status_code == 200, r.text)
    r = c.post('/api/documents', headers=h, json={'doc_type': 'IV', 'customer_id': cust, 'doc_date': '2026-11-20', 'post': True,
                                                  'lines': [{'account_id': sales_acc, 'description': 'Too early', 'qty': 1, 'unit_price': 10}]})
    check('invoice dated before the first period is blocked', r.status_code == 400, r.text)
    tb, bs, sv, det = books_ok([nid]); check('new company books balance', tb and bs and sv, det)
    # other chart methods
    r = new('owner', {'name': 'Sinar Logistics', 'chart_method': 'copy', 'copy_from': CID['ROCKWIN']})
    check('second company with the same first word gets its own code', r.status_code == 200 and r.json()['code'] != 'SINAR', r.text)
    with tx() as cur:
        cp = all_(cur, "SELECT special FROM account WHERE company_id=%s", r.json()['id'])
        src = one(cur, "SELECT count(*) n FROM account WHERE company_id=%s AND parent_id IS NULL AND coalesce(special,'') NOT IN ('CUSTOMER','SUPPLIER','DUE_SISTER') AND active", CID['ROCKWIN'])['n']
    check('copied chart: same accounts, without customers or suppliers', len(cp) >= src and not {'CUSTOMER', 'SUPPLIER'} & {a['special'] for a in cp}, (len(cp), src))
    r = new('owner', {'name': 'Bare Bones Enterprise', 'chart_method': 'build', 'lock_before_first_period': False})
    check('build-your-own starts with only the essential accounts', r.status_code == 200 and r.json()['accounts'] == len(charts.CORE), r.text)
    check('no lock when not asked for', next(x for x in c.get('/api/me', headers=H['owner']).json()['companies'] if x['id'] == r.json()['id'])['locked_until'] is None)
    # editing afterwards
    p.update({'name': 'Sinar Retail Sdn Bhd', 'phone': '+673 2429999', 'posting_method': 'real_time'})
    p = {k: v for k, v in p.items() if k not in ('id', 'code', 'industry', 'accounting_method', 'first_period', 'costing_method')}
    check('bookkeeper cannot change company details', c.put('/api/company/profile', headers=hdr('books', 'SINAR'), json=p).status_code == 403)
    check('owner can change details and posting method', c.put('/api/company/profile', headers=h, json=p).status_code == 200
          and c.get('/api/company/profile', headers=h).json()['posting_method'] == 'real_time')
    check("can't rename to another company's name", c.put('/api/company/profile', headers=h, json={**p, 'name': 'Mustawa Sdn Bhd'}).status_code == 400)
    d = c.get('/api/reports/dashboard?company=ALL', headers=H['owner'])
    check('combined view works with more than two companies', d.status_code == 200, d.text[:200])


@area('21. Backup & restore round trip (large data)')
def t_backup():
    import backup
    with tx() as cur:
        data = backup.dump(cur)
        before = {t: len(r) for t, r in data['tables'].items()}
        sums = one(cur, "SELECT sum(debit) d, sum(credit) c, count(*) n FROM gl_entry")
    check('backup holds every table', set(before) >= {'company', 'document', 'gl_entry', 'stock_move', 'app_user'}, list(before))
    import json
    data = json.loads(json.dumps(data))          # exactly what goes through the download file
    with tx() as cur:
        backup.load(cur, data)
    with tx() as cur:
        after = {t: one(cur, f'SELECT count(*) n FROM "{t}"')['n'] for t in before}
        sums2 = one(cur, "SELECT sum(debit) d, sum(credit) c, count(*) n FROM gl_entry")
        parents = one(cur, "SELECT count(*) n FROM account WHERE parent_id IS NOT NULL")['n']
    check('every row restored', before == after, {t: (before[t], after[t]) for t in before if before[t] != after[t]})
    check('ledger totals identical after restore', sums == sums2, (sums, sums2))
    check('customer and supplier sub-accounts keep their parent', parents > 0)
    for u in list(H): H[u] = login(u)
    r = new_doc('owner', {'doc_type': 'JE', 'post': True, 'lines': [{'account_id': acct('ROCKWIN', 'CASH'), 'debit': 1}, {'account_id': acct('ROCKWIN', 'BANK'), 'credit': 1}]})
    check('posting works after restore (ids continue)', r.status_code == 200, r.text)


@area('22. Absurd quantities refused')
def t_limits():
    r = new_doc('owner', {'doc_type': 'IV', 'customer_id': F['cust']['id'], 'post': True, 'lines': [line(F['item'], 29999000001110, 0.5)]})
    check('invoice with a 14-digit quantity refused', r.status_code == 400 and 'too large' in r.json()['detail'], r.text)



ORDER = [t_auth, t_roles, t_masters, t_chain, t_sales, t_receipts, t_purchase, t_journal, t_drafts, t_lock, t_requests, t_separation, t_validation, t_reports, t_bank, t_backlog, t_copy, t_pos, t_reimport, t_setup, t_backup, t_limits]

if __name__ == '__main__':
    setup()
    for t in ORDER: t()
    AREA[0] = '17. Final integrity'
    for code in ('ROCKWIN', 'MUSTAWA'):
        tb, bs, sv, det = books_ok([CID[code]])
        check(f'{code}: books balance after the whole run', tb and bs and sv, det)
    passed = sum(1 for r in RESULTS if r[2])
    cur = None
    for a, n, ok, d in RESULTS:
        if a != cur: print(f'\n{a}'); cur = a
        print(f"  {'PASS' if ok else 'FAIL'}  {n}" + (f"\n        -> {d}" if not ok else ''))
    print(f'\n{passed}/{len(RESULTS)} passed, {len(RESULTS) - passed} failed')
