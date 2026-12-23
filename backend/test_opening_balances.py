"""Beginning balances, product categories and customer/supplier accounts, on a scratch database (created and dropped here).
Run:  python test_opening_balances.py"""
import datetime, os, subprocess
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_opening_check'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'host=localhost port=5434 user=msb dbname={DB}'
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:300]))
try:
    from db import tx, one
    with tx() as cur: cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    from fastapi.testclient import TestClient
    import main, testkit as kit
    c = TestClient(main.app)
    today = datetime.date.today()
    r = c.post('/api/setup/first', json={'name': 'Opening Test Sdn Bhd', 'chart_method': 'industry', 'industry': 'distribution', 'staff_logins': True,
                                         'owner_username': 'boss', 'owner_password': 'Str0ng-pass', 'first_period': str(today.replace(day=1))})
    cid = str(r.json()['id']); kit.set_passwords('books', 'counter', 'store', 'ali', 'siti', 'till1')
    H = {'Authorization': 'Bearer ' + r.json()['token'], 'X-Company': cid}
    HU = lambda u: {'Authorization': 'Bearer ' + c.post('/api/login', json={'username': u, 'password': kit.PW}).json()['token'], 'X-Company': cid}
    hs, hc, hb = HU('store'), HU('counter'), HU('books')
    # ---- product categories
    check('storekeeper adds categories', c.post('/api/item-categories', headers=hs, json={'name': 'carry  bag'}).status_code == 200
          and c.post('/api/item-categories', headers=hs, json={'name': 'CONTAINER'}).status_code == 200)
    check('duplicate category refused (case-insensitive)', c.post('/api/item-categories', headers=hs, json={'name': 'Carry Bag'}).status_code == 400)
    check('counter sales cannot add categories', c.post('/api/item-categories', headers=hc, json={'name': 'X'}).status_code == 403)
    cats = {k['name']: k for k in c.get('/api/item-categories', headers=hc).json()}
    check('counter sales can read the list (for item lookups)', set(cats) == {'carry bag', 'CONTAINER'}, cats)
    it = c.post('/api/items', headers=hs, json={'code': 'B1', 'description': 'Bag', 'item_group': 'CARRY BAG', 'base_uom': 'PKT', 'sell_price': 1})
    check('an item takes a category from the list (any case, stored as listed)', it.status_code == 200 and c.get(f'/api/items/{it.json()["id"]}', headers=hs).json()['item_group'] == 'carry bag', it.text)
    item = it.json()['id']
    bad = c.post('/api/items', headers=hs, json={'code': 'B2', 'description': 'X', 'item_group': 'NOT A CATEGORY', 'base_uom': 'PKT'})
    check('an item with a category not in the list is refused', bad.status_code == 400 and 'not one of your product categories' in bad.json()['detail'])
    check('an item may have no category', c.post('/api/items', headers=hs, json={'code': 'B3', 'description': 'Loose', 'base_uom': 'PCS', 'sell_price': 2}).status_code == 200)
    r = c.put(f'/api/item-categories/{cats["carry bag"]["id"]}', headers=hs, json={'name': 'CARRY BAG'})
    check('renaming a category renames it on its items', r.status_code == 200 and r.json()['items_renamed'] == 1 and c.get(f'/api/items/{item}', headers=hs).json()['item_group'] == 'CARRY BAG')
    check('a category with items cannot be removed', c.delete(f'/api/item-categories/{cats["carry bag"]["id"]}', headers=hs).status_code == 400)
    check('an empty category can be removed', c.delete(f'/api/item-categories/{cats["CONTAINER"]["id"]}', headers=hs).status_code == 200)
    with tx() as cur: cur.execute("UPDATE item SET item_group='IMPORTED GROUP' WHERE code='B3' AND company_id=%s", (int(cid),))
    check('categories already used by items (e.g. imported) join the list', 'IMPORTED GROUP' in [k['name'] for k in c.get('/api/item-categories', headers=hs).json()])
    # ---- every customer and supplier has its own account
    cu = c.post('/api/customers', headers=H, json={'code': 'C1', 'name': 'Customer One'}).json()['id']
    c.post('/api/customers', headers=H, json={'code': 'C2', 'name': 'Customer Two'})
    su = c.post('/api/suppliers', headers=H, json={'code': 'S1', 'name': 'Supplier One'}).json()['id']
    allacc = c.get('/api/accounts?all=1&parties=1', headers=H).json()
    custs = [a for a in allacc if a['special'] == 'CUSTOMER']; sups = [a for a in allacc if a['special'] == 'SUPPLIER']
    ar = next(a for a in allacc if a['special'] == 'AR_CONTROL')
    check('each new customer and supplier gets its own account under the control account',
          len(custs) == 2 and len(sups) == 1 and all(a['parent_id'] == ar['id'] for a in custs) and custs[0]['party'] == 'customer', custs)
    check('the picker list does not include them', not [a for a in c.get('/api/accounts', headers=H).json() if a['special'] in ('CUSTOMER', 'SUPPLIER')])
    # ---- beginning balances
    check('counter sales cannot see beginning balances', c.get('/api/opening-balances', headers=hc).status_code == 403)
    g = c.get('/api/opening-balances', headers=hb).json()
    check('defaults to the day before the first period', g['as_at'] == str(today.replace(day=1) - datetime.timedelta(days=1)) and g['posted'] is False and g['stock_editable'])
    check('control, stock and suspense accounts are not typed in directly',
          not [a for a in g['accounts'] if a['special'] in ('CUSTOMER', 'SUPPLIER', 'AR_CONTROL', 'AP_CONTROL', 'STOCK', 'OB_SUSPENSE')])
    acc = {a['code']: a['id'] for a in g['accounts']}
    body = {'as_at': g['as_at'], 'accounts': [{'id': acc['1010'], 'amount': 50000}, {'id': acc['3000'], 'amount': 40000}, {'id': acc['2500'], 'amount': 10000}],
            'customers': [{'id': cu, 'amount': 1200}], 'suppliers': [{'id': su, 'amount': 800}], 'items': [{'id': item, 'qty': 1000, 'unit_cost': 0.3}]}
    r = c.put('/api/opening-balances', headers=hb, json=body)
    check('bookkeeper saves beginning balances (dated inside the locked period)', r.status_code == 200 and r.json()['document'] and r.json()['stock_document'], r.text)
    g = c.get('/api/opening-balances', headers=hb).json()
    check('the difference goes to opening balance equity: 50,000 + 1,200 + 300 - 40,000 - 10,000 - 800 = 700', float(g['suspense']) == 700, g['suspense'])
    tb = c.get('/api/reports/trial-balance', headers=hb).json()
    check('books balance', tb['total_debit'] == tb['total_credit'])
    ag = c.get('/api/reports/ageing?party=customer', headers=hb).json()['rows']
    check("the customer's opening amount is brought forward in ageing", [(x['code'], x['balance'], x['brought_forward']) for x in ag] == [('C1', 1200.0, 1200.0)], ag)
    ap = c.get('/api/reports/ageing?party=supplier', headers=hb).json()['rows']
    check("the supplier's opening amount is owed", ap and ap[0]['balance'] == 800.0, ap)
    sv = c.get('/api/reports/stock-value', headers=hb).json(); itv = c.get(f'/api/items/{item}', headers=hs).json()
    check('opening stock: 1,000 at 0.30 = 300, equal to the stock account', sv['total'] == sv['ledger'] == 300 and float(itv['qty_on_hand']) == 1000 and abs(float(itv['avg_cost']) - 0.3) < 1e-9)
    check('opening balances are not in the period profit and loss', float(c.get('/api/reports/profit-loss', headers=hb).json()['net_profit']) == 0)
    # change and re-save: replaced, not added
    body['accounts'][1]['amount'] = 40700; body['items'] = [{'id': item, 'qty': 900, 'unit_cost': 0.3}]
    c.put('/api/opening-balances', headers=hb, json=body)
    g = c.get('/api/opening-balances', headers=hb).json()
    check('saving again replaces the figures (not added on top)', float(next(a['amount'] for a in g['accounts'] if a['code'] == '3000')) == 40700
          and float(g['items'][0]['qty']) == 900 and float(g['suspense']) == -30, (g['suspense'], g['items'][0]))
    with tx() as cur:
        n = one(cur, "SELECT count(*) n FROM document WHERE company_id=%s AND doc_type='OB' AND status='posted'", int(cid))['n']
    check('only one beginning-balances document and one stock document stay posted', n == 2, n)
    check('ordinary postings are still blocked in the locked period', c.post('/api/documents', headers=hb, json={'doc_type': 'JE', 'doc_date': g['as_at'], 'post': True,
          'lines': [{'account_id': acc['1010'], 'debit': 1}, {'account_id': acc['3000'], 'credit': 1}]}).status_code == 400)
    # trading starts
    c.post('/api/documents', headers=H, json={'doc_type': 'IV', 'customer_id': cu, 'doc_date': str(today), 'post': True,
                                             'lines': [{'item_id': item, 'qty': 10, 'unit_price': 1, 'uom': 'PKT', 'uom_rate': 1}]})
    g = c.get('/api/opening-balances', headers=hb).json()
    check('opening stock locks once trading starts', g['stock_editable'] is False)
    body['items'] = [{'id': item, 'qty': 500, 'unit_cost': 0.3}]
    r = c.put('/api/opening-balances', headers=hb, json=body)
    check('changing opening stock after trading is refused', r.status_code == 400 and 'stock adjustment' in r.json()['detail'], r.text)
    body['items'] = None; body['accounts'][0]['amount'] = 52000
    check('account opening balances stay editable after trading', c.put('/api/opening-balances', headers=hb, json=body).status_code == 200
          and float(next(a['amount'] for a in c.get('/api/opening-balances', headers=hb).json()['accounts'] if a['code'] == '1010')) == 52000)
    itv = c.get(f'/api/items/{item}', headers=hs).json()
    check('stock and its average were not disturbed by re-saving', float(itv['qty_on_hand']) == 890 and abs(float(itv['avg_cost']) - 0.3) < 1e-9, itv)
    tb = c.get('/api/reports/trial-balance', headers=hb).json()
    check('books still balance', tb['total_debit'] == tb['total_credit'])
    check('a future date is refused', c.put('/api/opening-balances', headers=hb, json={**body, 'as_at': str(today + datetime.timedelta(days=3))}).status_code == 400)
    with tx() as cur:
        other = one(cur, "SELECT id FROM account WHERE company_id<>%s LIMIT 1", int(cid))
    if other:
        check("another company's account is refused", c.put('/api/opening-balances', headers=hb, json={**body, 'accounts': [{'id': other['id'], 'amount': 1}]}).status_code == 400)
    passed = sum(1 for _, ok, _ in R if ok)
    for n_, ok, d in R: print(f"  {'PASS' if ok else 'FAIL'}  {n_}" + (f"\n        -> {d}" if not ok else ''))
    print(f'\n{passed}/{len(R)} passed, {len(R) - passed} failed')
finally:
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
