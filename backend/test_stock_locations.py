"""Stock locations, transfers between them and the stock-by-location report, on scratch databases (created and dropped here).
Run:  python test_stock_locations.py"""
import datetime, gzip, io, json, os, subprocess
from decimal import Decimal
Dec = lambda x: Decimal(str(x))          # figures arrive as JSON numbers: compare what was written, not its binary approximation
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_locations_check'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'host=localhost port=5434 user=msb dbname={DB}'
HERE = os.path.dirname(os.path.abspath(__file__))
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:400]))
try:
    from db import tx, one, all_
    with tx() as cur: cur.execute(open(os.path.join(HERE, 'schema.sql')).read())
    # ---- an existing company with stock, from before there were locations, is upgraded without losing anything
    with tx() as cur:
        text = open(os.path.join(HERE, 'migrations.sql'), encoding='utf-8').read()
        cur.execute(text[:text.index('-- Stock locations: the places')])
        cur.execute("""INSERT INTO company(code,name) VALUES ('OLD','Old Books Sdn Bhd');
            INSERT INTO account(company_id,code,name,type,special) VALUES (1,'1200','Stock','asset','STOCK'),(1,'3900','Suspense','equity','OB_SUSPENSE');
            INSERT INTO item(company_id,code,description,qty_on_hand,avg_cost,stock_value) VALUES (1,'OLD1','Old item',10,2,20);
            INSERT INTO document(company_id,doc_type,doc_no,doc_date,status) VALUES (1,'OB','OB-00001','2026-01-01','posted'),(1,'JE','JV-00001','2026-01-02','posted');
            INSERT INTO stock_move(company_id,item_id,document_id,move_date,qty,unit_cost,value,qty_after,avg_cost_after) VALUES (1,1,1,'2026-01-01',10,2,20,10,2)""")
        import migrate; migrate.apply(cur); migrate.apply(cur)
        m = one(cur, "SELECT l.name, l.is_default, d.location_id=l.id doc FROM stock_move m JOIN stock_location l ON l.id=m.location_id JOIN document d ON d.id=m.document_id")
        check('upgrading puts existing stock and its documents in "Main"', m == {'name': 'Main', 'is_default': True, 'doc': True}, m)
        check('documents that move no goods get no location', one(cur, "SELECT location_id FROM document WHERE doc_type='JE'")['location_id'] is None)
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public"); cur.execute(open(os.path.join(HERE, 'schema.sql')).read()); migrate.apply(cur)
    import testkit as kit, main, engine
    c = kit.client(main.app)
    today = datetime.date.today(); ago = lambda n: str(today - datetime.timedelta(days=n)); now = str(today)
    r = c.post('/api/start/create', json={'name': 'Mustawa', 'chart_method': 'industry', 'industry': 'distribution', 'staff_logins': True,
                                         'owner_username': 'boss', 'owner_password': 'Str0ng-lorry-pass', 'first_period': '2020-01-01'})
    cid = str(r.json()['id']); kit.set_passwords('books', 'counter', 'store', 'ali', 'siti', 'till1'); kit.enrol('boss')
    H = {**kit.bearer(kit.token(r)), 'X-Company': cid}
    HU = lambda u, comp=cid: {**kit.bearer(kit.token(c.post('/api/login', json={'username': u, 'password': kit.PW}))), 'X-Company': comp}
    hs, hc, hf, ht, hb = HU('store'), HU('counter'), HU('ali'), HU('till1'), HU('books')

    def doc(t, lines, h=H, post=True, **k): return c.post('/api/documents', headers=h, json={'doc_type': t, 'doc_date': now, 'lines': lines, 'post': post, **k})
    def places(item, h=H): return {l['name']: float(l['qty']) for l in c.get(f'/api/items/{item}', headers=h).json()['locations']}
    def report(h=H, **q): return c.get('/api/reports/stock-by-location', headers=h, params=q)
    def sound(when):
        """The promises that must hold after every single step."""
        with tx() as cur:
            bad = all_(cur, """SELECT i.code, i.qty_on_hand, i.stock_value, coalesce(sum(m.qty),0) q, coalesce(sum(m.value),0) v FROM item i LEFT JOIN stock_move m ON m.item_id=i.id
                               GROUP BY i.id HAVING i.qty_on_hand <> coalesce(sum(m.qty),0) OR i.stock_value <> coalesce(sum(m.value),0)""")
            lost = one(cur, "SELECT count(*) n FROM stock_move WHERE location_id IS NULL")['n']
            gl = one(cur, "SELECT sum(debit)-sum(credit) d FROM gl_entry")['d']
        d = report().json(); s = lambda rows, f: sum((Dec(str(f(x))) for x in rows), Dec(0))
        why = [d['total'], d['ledger'], d['all_stock'], str(s(d['locations'], lambda l: l['value'])), [(r['code'], r['qty'], r['value'], r['at']) for r in d['rows']]]
        ok = not bad and not lost and not gl and Dec(d['total']) == Dec(d['ledger']) == Dec(d['all_stock']) == s(d['locations'], lambda l: l['value']) \
            and all(s(r['at'].values(), lambda x: x['qty']) == Dec(r['qty']) and s(r['at'].values(), lambda x: x['value']) == Dec(r['value']) for r in d['rows'])
        check(f'places add up to the stock and the ledger {when}', ok, (bad, lost, gl, why))

    # ---- the list of locations
    L = c.get('/api/stock-locations', headers=hs).json()
    check('a new company starts with one default location, Main', [(l['name'], l['is_default'], l['active']) for l in L] == [('Main', True, True)], L)
    MAIN = L[0]['id']
    add = lambda n, h=hs: c.post('/api/stock-locations', headers=h, json={'name': n})
    SHOP, VAN = add('Shop').json()['id'], add('  Van   1 ').json()['id']
    check('names are tidied', 'Van 1' in [l['name'] for l in c.get('/api/stock-locations', headers=hs).json()])
    check('the same name twice is refused, whatever the capitals', add('sHOP').status_code == 400 and add('   ').status_code == 400)
    check('sales, field staff and cashiers can see the list but not change it',
          all(c.get('/api/stock-locations', headers=h).status_code == 200 and add('X', h).status_code == 403
              and c.put(f'/api/stock-locations/{VAN}', headers=h, json={'active': False}).status_code == 403
              and c.delete(f'/api/stock-locations/{VAN}', headers=h).status_code == 403 for h in (hc, hf, ht)))
    check('nobody signed out sees it', c.get('/api/stock-locations').status_code == 401)

    # ---- goods in and out at a chosen place
    c.post('/api/item-categories', headers=H, json={'name': 'BAG'})
    A = c.post('/api/items', headers=H, json={'code': 'A1', 'description': 'Bag', 'item_group': 'BAG', 'base_uom': 'PCS', 'sell_price': 2, 'barcode': '111', 'uoms': [{'uom': 'CTN', 'rate': 10, 'price': 18}]}).json()['id']
    B = c.post('/api/items', headers=H, json={'code': 'B1', 'description': '=1+1', 'base_uom': 'PCS', 'sell_price': 5}).json()['id']
    cu = c.post('/api/customers', headers=H, json={'code': 'C1', 'name': 'Customer'}).json()['id']; su = c.post('/api/suppliers', headers=H, json={'code': 'S1', 'name': 'Supplier'}).json()['id']
    ln = lambda i, q, p=0, **k: {'item_id': i, 'qty': q, 'unit_price': p, 'uom': 'PCS', **k}
    gr = doc('GR', [ln(A, 100, 1), ln(B, 7, 3.3333)], hs, supplier_id=su, doc_date=ago(20))
    check('goods received without a choice go to the default location', gr.status_code == 200 and places(A) == {'Main': 100} and c.get(f'/api/documents/{gr.json()["id"]}', headers=H).json()['location_name'] == 'Main', gr.text)
    gr2 = doc('GR', [ln(A, 50, 2)], hs, supplier_id=su, location_id=SHOP, doc_date=ago(10)).json()['id']
    check('goods received into a chosen location', places(A) == {'Main': 100, 'Shop': 50}, places(A))
    sound('after receiving')
    it = c.get(f'/api/items/{A}', headers=H).json()
    check('one average cost for the whole company', Dec(it['avg_cost']).quantize(Dec('0.0001')) == Dec('1.3333'), it['avg_cost'])
    # ---- transfers
    def books():
        with tx() as cur: return (one(cur, "SELECT count(*) n, sum(debit) d FROM gl_entry"), all_(cur, "SELECT id, qty_on_hand, avg_cost, stock_value FROM item ORDER BY id"))
    was = books()
    st = doc('ST', [ln(A, 3, 999, uom='CTN', uom_rate=10)], hs, location_id=MAIN, to_location_id=VAN)
    check('a transfer moves goods (in packs too)', st.status_code == 200 and places(A) == {'Main': 70, 'Shop': 50, 'Van 1': 30}, (st.text, places(A)))
    check('a transfer changes no cost, value, total quantity or ledger entry', books() == was)
    d = c.get(f'/api/documents/{st.json()["id"]}', headers=hs).json()
    check('a transfer has its own number, places and no price', d['doc_no'] == 'ST-00001' and (d['location_name'], d['to_location_name']) == ('Main', 'Van 1') and Dec(d['total']) == 0 and Dec(d['lines'][0]['unit_price']) == 0 and not d['gl'], d)
    lst = c.get('/api/documents?type=ST', headers=hs).json()
    check('the list shows from and to', (lst[0]['location_name'], lst[0]['to_location_name']) == ('Main', 'Van 1'))
    sound('after a transfer')
    bad = lambda **k: (lambda r: r.status_code == 400 and r.json()['detail'])(doc('ST', k.pop('lines', [ln(A, 1)]), hs, **k))
    check('refused: more than is there', 'has only 70 of A1' in (bad(location_id=MAIN, to_location_id=SHOP, lines=[ln(A, 71)]) or ''))
    check('refused: more than is there, split over two lines', 'has only' in (bad(location_id=MAIN, to_location_id=SHOP, lines=[ln(A, 40), ln(A, 40)]) or ''))
    check('refused: goods that arrived after the transfer date', 'has only 0 of A1 on' in (bad(location_id=SHOP, to_location_id=VAN, doc_date=ago(15)) or ''), bad(location_id=SHOP, to_location_id=VAN, doc_date=ago(15)))
    check('refused: same place, missing place, no item, nothing at all, minus quantity', all((bad(location_id=MAIN, to_location_id=MAIN), bad(location_id=MAIN), bad(to_location_id=MAIN),
          bad(location_id=MAIN, to_location_id=SHOP, lines=[{'description': 'x', 'qty': 1}]), bad(location_id=MAIN, to_location_id=SHOP, lines=[]), bad(location_id=MAIN, to_location_id=SHOP, lines=[ln(A, -1)]))))
    check('a refused transfer leaves nothing behind', places(A) == {'Main': 70, 'Shop': 50, 'Van 1': 30} and len(c.get('/api/documents?type=ST', headers=hs).json()) == 1)
    check('only stock staff, the bookkeeper and the owner can transfer', all(doc('ST', [ln(A, 1)], h, location_id=MAIN, to_location_id=SHOP).status_code == 403 for h in (hc, hf, ht)))
    c.put('/api/company/lock', headers=H, json={'locked_until': ago(5)})
    check('a transfer in a locked period is refused', 'locked' in (bad(location_id=MAIN, to_location_id=SHOP, doc_date=ago(6)) or ''))
    c.put('/api/company/lock', headers=H, json={'locked_until': None})
    dr = doc('ST', [ln(A, 5)], hs, post=False, location_id=MAIN, to_location_id=SHOP).json()['id']
    check('a draft transfer moves nothing until it is posted', places(A)['Main'] == 70)
    e = c.put(f'/api/documents/{dr}', headers=hs, json={'doc_type': 'ST', 'doc_date': now, 'location_id': MAIN, 'to_location_id': VAN, 'lines': [ln(A, 6)], 'post': True})
    check('a draft can change its places, then be posted', e.status_code == 200 and places(A) == {'Main': 64, 'Shop': 50, 'Van 1': 36}, places(A))
    check('cancelling a transfer brings the goods back', c.post(f'/api/documents/{dr}/cancel', headers=hs).status_code == 200 and places(A) == {'Main': 70, 'Shop': 50, 'Van 1': 30}, places(A))
    sound('after cancelling a transfer')
    # ---- every kind of document uses its own place
    iv = doc('IV', [ln(A, 30, 2)], hc, customer_id=cu, location_id=VAN).json()['id']
    check('an invoice takes goods from the chosen place', places(A) == {'Main': 70, 'Shop': 50}, places(A))
    x = c.post(f'/api/documents/{st.json()["id"]}/cancel', headers=hs)
    check('a transfer whose goods were sold can no longer be cancelled', x.status_code == 400 and 'Van 1 has only 0' in x.json()['detail'], x.text)
    cn = doc('CN', [ln(A, 4, 2)], hc, customer_id=cu, location_id=SHOP)
    check('returned goods go to the chosen place', places(A) == {'Main': 70, 'Shop': 54}, (cn.text, places(A)))
    doc('AJ', [ln(A, -4)], hs, location_id=SHOP); doc('AJ', [ln(A, 2, 1)], hs, location_id=VAN)
    check('stock adjustments correct the chosen place', places(A) == {'Main': 70, 'Shop': 50, 'Van 1': 2}, places(A))
    doc('CS', [ln(A, 1, 2)], hc, location_id=SHOP)
    c.post(f'/api/documents/{iv}/cancel', headers=hc)
    check('cancelling an invoice returns the goods to where they came from', places(A) == {'Main': 70, 'Shop': 49, 'Van 1': 32}, places(A))
    pi = doc('PI', [ln(B, 3, 4)], hb, supplier_id=su, location_id=SHOP)
    check('a purchase invoice receives into the chosen place', places(B) == {'Main': 7, 'Shop': 3}, pi.text)
    do = doc('DO', [ln(A, 9, 2)], hs, customer_id=cu, location_id=SHOP).json()['id']
    iv2 = c.post(f'/api/documents/{do}/convert/IV', headers=hc).json()['id']
    c.post(f'/api/documents/{iv2}/post', headers=hc)
    check('a delivery takes the goods once; its invoice takes none', places(A) == {'Main': 70, 'Shop': 40, 'Van 1': 32} and c.get(f'/api/documents/{iv2}', headers=hc).json()['location_id'] == SHOP, places(A))
    so = doc('SO', [ln(A, 1, 2)], hc, customer_id=cu, location_id=VAN).json()['id']
    check('orders and quotations hold no place: goods are not moved yet', c.get(f'/api/documents/{so}', headers=hc).json()['location_id'] is None)
    sound('after sales, returns, purchases and adjustments')
    # ---- another company's places
    r = c.post('/api/companies', headers=H, json={'name': 'Second Sdn Bhd', 'chart_method': 'industry', 'industry': 'retail', 'first_period': '2020-01-01'})
    cid2 = str(r.json()['id']); H2 = {**H, 'X-Company': cid2}; MAIN2 = c.get('/api/stock-locations', headers=H2).json()[0]['id']
    check("another company's location is refused everywhere", doc('GR', [ln(A, 1, 1)], supplier_id=su, location_id=MAIN2).status_code == 400 and bad(location_id=MAIN, to_location_id=MAIN2)
          and c.put(f'/api/stock-locations/{MAIN2}', headers=H, json={'name': 'X'}).status_code == 404 and c.delete(f'/api/stock-locations/{MAIN2}', headers=H).status_code == 404
          and report(location_id=MAIN2).status_code == 400 and MAIN2 not in [l['id'] for l in c.get('/api/stock-locations', headers=H).json()])
    with tx() as cur: due = one(cur, "SELECT id FROM company WHERE code=%s", 'SECOND')
    c.post('/api/items', headers=H2, json={'code': 'Z1', 'description': 'Other', 'base_uom': 'PCS', 'sell_price': 1})
    # ---- the report
    d = report().json(); row = {x['code']: x for x in d['rows']}; at = lambda code, loc: row[code]['at'].get(str(loc))
    check('the report has a column per place and each quantity', [l['name'] for l in d['locations']] == ['Main', 'Shop', 'Van 1'] and [Dec(at('A1', x)['qty']) for x in (MAIN, SHOP, VAN)] == [70, 40, 32] and Dec(row['A1']['qty']) == 142, row['A1'])
    p = report(as_at=ago(12)).json()
    check('a past date shows the stock of that day', {x['code']: float(x['qty']) for x in p['rows']} == {'A1': 100, 'B1': 7} and Dec(p['total']) == Dec(p['ledger']) == Dec('123.33'), p)
    check('before there was any stock it is empty', report(as_at=ago(100)).json()['rows'] == [] and Dec(report(as_at=ago(100)).json()['ledger']) == 0)
    s = report(location_id=SHOP).json()
    check('one location only', [(x['code'], float(x['qty'])) for x in s['rows']] == [('A1', 40), ('B1', 3)] and len(s['locations']) == 1 and Dec(s['total']) == Dec(next(l['value'] for l in d['locations'] if l['id'] == SHOP)), s)
    g = report(category='bag').json()
    check('one category only', [x['code'] for x in g['rows']] == ['A1'] and g['categories'] == ['(none)', 'BAG'] and Dec(g['all_stock']) == Dec(g['ledger']), g)
    check('who may see it: owner, bookkeeper and storekeeper', [report(h).status_code for h in (H, hb, hs, hc, hf, ht)] == [200, 200, 200, 403, 403, 403])
    check('odd choices are refused, not a crash', report(location_id='1 OR 1=1').status_code == 400 and report(as_at='soon').status_code == 400 and report(category="x' OR '1'='1").json()['rows'] == [])
    both = report(company='ALL').json()
    check('all companies together', {l['company'] for l in both['locations']} == {'MUSTAWA', 'SECOND'} and Dec(both['total']) == Dec(both['ledger']), both['locations'])
    from openpyxl import load_workbook
    f = c.get('/api/reports/stock-by-location/xlsx', headers=hs)
    ws = load_workbook(io.BytesIO(f.content)).active; cells = [[x.value for x in rw] for rw in ws.iter_rows()]
    line = next(x for x in cells if str(x[0]).startswith('A1')); foot = next(x for x in cells if x[0] == 'Value at each location')
    check('Excel has the same figures', f.status_code == 200 and line[3:7] == [70, 40, 32, 142] and Dec(str(foot[7])) == Dec(d['total']), (line, foot))
    b1 = next(x for rw in ws.iter_rows() for x in rw if x.value and '=1+1' in str(x.value))
    check('typed names are never Excel formulas', b1.data_type == 's')
    add('=2+3'); f = c.get('/api/reports/stock-by-location/xlsx', headers=hs)
    check('not even a location called "=2+3"', [x.data_type for rw in load_workbook(io.BytesIO(f.content)).active.iter_rows() for x in rw if x.value == '=2+3'] == ['s'])
    check('Excel follows the same permissions', [c.get('/api/reports/stock-by-location/xlsx', headers=h).status_code for h in (hc, hf, ht, {})] == [403, 403, 403, 401])
    # ---- selling more than a place has is allowed, as it always was, and shown
    doc('CS', [ln(B, 5, 5)], hc, location_id=SHOP)
    check('a place can go below zero by selling, and the report shows it', places(B) == {'Main': 7, 'Shop': -2}, places(B)); sound('with a negative place')
    doc('CS', [ln(B, 5, 5)], hc, location_id=MAIN)
    check('goods at two places that cancel out still show', places(B) == {'Main': 2, 'Shop': -2} and any(x['code'] == 'B1' and float(x['qty']) == 0 for x in report().json()['rows'])); sound('when the total is zero')
    # ---- everyone who checks stock sees where it is
    f = c.get('/api/items?q=A1', headers=hf).json()[0]
    check('field sales see the quantity at each place, without cost', {l['name']: float(l['qty']) for l in f['locations']} == {'Main': 70, 'Shop': 40, 'Van 1': 32} and 'avg_cost' not in f, f)
    mv = c.get(f'/api/items/{A}', headers=hs).json()['moves']
    check('the stock card names the place of every movement', all(m['location'] in ('Main', 'Shop', 'Van 1') for m in mv) and len(mv) > 8)
    # ---- the till
    c.put(f'/api/stock-locations/{SHOP}', headers=hs, json={'is_till': True})
    ps = c.get('/api/pos/shift', headers=ht).json()
    check("the till's own place is offered first", [x['name'] for x in ps['locations']][:2] == ['Shop', 'Main'], ps)
    check('a counter cannot open on a place that is not there', c.post('/api/pos/shift/open', headers=ht, json={'opening_float': 0, 'location_id': MAIN2}).status_code == 400)
    sh = c.post('/api/pos/shift/open', headers=ht, json={'opening_float': 50}).json()['shift']
    cash = next(p['id'] for p in c.get('/api/pos/paytypes', headers=ht).json() if p['kind'] == 'cash')
    sale = lambda h: c.post('/api/pos/sale', headers=h, json={'lines': [{'item_id': A, 'qty': 2}], 'payments': [{'paytype_id': cash, 'amount': 4}], 'tendered': 4})
    a = sale(ht); check('a till sale takes goods from the till\'s place', a.status_code == 200 and sh['location'] == 'Shop' and places(A) == {'Main': 70, 'Shop': 38, 'Van 1': 32}, (a.text, places(A)))
    o = c.post('/api/pos/shift/open', headers=hc, json={'opening_float': 0, 'location_id': VAN}); sale(hc)
    check('a second till can sell from another place', o.json()['shift']['location'] == 'Van 1' and places(A) == {'Main': 70, 'Shop': 38, 'Van 1': 30}, places(A))
    c.post(f'/api/pos/void/{a.json()["id"]}', headers=ht)
    check('voiding a bill returns the goods to the till\'s place', places(A)['Shop'] == 40)
    check('the shift report opens with shifts in it and names the place', [x['location'] for x in c.get('/api/reports/pos-shifts', headers=H).json()] == ['Van 1', 'Shop'])
    sound('after till sales')
    # ---- switching off, default, delete
    put = lambda i, **k: c.put(f'/api/stock-locations/{i}', headers=hs, json=k)
    check('a place with stock cannot be switched off', 'still stock' in put(VAN, active=False).json()['detail'])
    check('nor the default one', 'default' in put(MAIN, active=False).json()['detail'])
    doc('ST', [ln(A, 30)], hs, location_id=VAN, to_location_id=MAIN)
    check('nor one a till is selling from', 'till is selling' in put(VAN, active=False).json()['detail'])
    c.post('/api/pos/shift/close', headers=hc, json={'counted_cash': 4})
    dv = doc('GR', [ln(A, 1, 1)], hs, post=False, supplier_id=su, location_id=VAN).json()['id']
    check('an empty, unused one can be', put(VAN, active=False).status_code == 200)
    check('nothing new can go to a place that is off', doc('GR', [ln(A, 1, 1)], supplier_id=su, location_id=VAN).status_code == 400 and 'switched off' in c.post(f'/api/documents/{dv}/post', headers=hs).json()['detail'])
    check('an off place cannot become the default or the till\'s', put(VAN, is_default=True).status_code == 400 and put(VAN, is_till=True).status_code == 400)
    check('it leaves today\'s report but stays in the past ones', 'Van 1' not in [l['name'] for l in report().json()['locations']])
    check('the default can be moved, and there is always exactly one', put(SHOP, is_default=True).status_code == 200 and [l['name'] for l in c.get('/api/stock-locations', headers=hs).json() if l['is_default']] == ['Shop'] and put(SHOP, is_default=False).status_code == 400)
    doc('GR', [ln(A, 1, 1)], hs, supplier_id=su); check('goods then go to the new default', places(A)['Shop'] == 41, places(A))
    check('a place with a history cannot be deleted', c.delete(f'/api/stock-locations/{VAN}', headers=hs).status_code == 400)
    T = add('Mistake').json()['id']; check('an unused one can', c.delete(f'/api/stock-locations/{T}', headers=hs).status_code == 200)
    check('renaming keeps everything', put(SHOP, name='Gadong shop').status_code == 200 and places(A)['Gadong shop'] == 41)
    with tx() as cur: acts = {r['action'] for r in all_(cur, "SELECT action FROM audit_log WHERE entity='stock_location'")}
    check('changes to locations are in the audit trail', acts == {'create', 'edit', 'delete'}, acts)
    # ---- two transfers of the last goods at the same moment
    from concurrent.futures import ThreadPoolExecutor
    n = int(places(A)['Gadong shop'])
    with ThreadPoolExecutor(6) as ex: got = [r.status_code for r in ex.map(lambda _: doc('ST', [ln(A, n)], hs, location_id=SHOP, to_location_id=MAIN), range(6))]
    check('several people moving the last goods at once: one wins', sorted(got) == [200] + [400] * 5 and 'Gadong shop' not in places(A), (got, places(A))); sound('after simultaneous transfers')
    # ---- beginning stock
    ob = lambda q: c.put('/api/opening-balances', headers=H2, json={'as_at': '2019-12-31', 'items': [{'id': Z, 'qty': q, 'unit_cost': 1.5}]})
    Z = c.get('/api/items', headers=H2).json()[0]['id']
    check('beginning stock starts at the default location', ob(12).status_code == 200 and places(Z, H2) == {'Main': 12}); sound('after beginning balances')
    # ---- audit pack, backup and restore, deleting a company
    r = c.post('/api/audit-packs', headers=H, json={'title': 'P', 'date_from': ago(300), 'date_to': now}); assert r.status_code == 200, r.text
    pid = r.json()['id']
    pk = c.get(f'/api/audit-packs/{pid}', headers=H).json()
    check('the audit pack still agrees with the ledger', pk and not [w for x in pk.get('reports', []) for w in x.get('warnings') or []], [x.get('warnings') for x in pk.get('reports', [])])
    import backup
    snap = lambda: (places(A), places(Z, H2), [report(h=x).json() for x in (H, H2)])
    before = snap()
    with tx() as cur: data = json.loads(json.dumps(backup.dump(cur)))
    with tx() as cur: sess = all_(cur, "SELECT * FROM user_session")
    def restore(dt):
        with tx() as cur:
            backup.load(cur, dt)
            for x in sess: cur.execute("INSERT INTO user_session(id,user_id,created_at,expires_at,confirmed_until) VALUES (%s,%s,%s,%s,%s)", (x['id'], x['user_id'], x['created_at'], x['expires_at'], x['confirmed_until']))
    restore(data); check('backup and restore keep every place', snap() == before)
    old = json.loads(json.dumps(data)); del old['tables']['stock_location']         # as an older version wrote it
    old['tables']['document'] = [{k: v for k, v in x.items() if 'location' not in k} for x in old['tables']['document'] if x['doc_type'] != 'ST']
    st_ids = {x['id'] for x in data['tables']['document'] if x['doc_type'] == 'ST'}
    old['tables']['document_line'] = [x for x in old['tables']['document_line'] if x['document_id'] not in st_ids]
    for t in ('stock_move', 'pos_shift'): old['tables'][t] = [{k: v for k, v in x.items() if k != 'location_id'} for x in old['tables'][t] if x.get('document_id') not in st_ids]
    restore(old); check('a backup from before there were locations restores into Main', list(places(A)) == ['Main'] and list(places(Z, H2)) == ['Main'], places(A)); sound('after restoring an old backup')
    restore(data)
    with tx() as cur: backup.delete_company(cur, int(cid2)); left = one(cur, "SELECT count(*) n FROM stock_location WHERE company_id=%s", int(cid2))['n']
    check('deleting a company takes its locations with it', left == 0 and places(A) == before[0])
    # ---- the bundled sample company
    with gzip.open(os.path.join(HERE, 'sample', 'sample_company.json.gz')) as fh: sample = json.load(fh)
    for u in sample['tables']['app_user']: u['password_hash'] = kit._HASH
    with tx() as cur: backup.load(cur, sample)
    kit.set_passwords(); kit.enrol('owner'); hs = {**kit.sign_in(c, 'store')}
    for cc in ('1', '2'):
        d = c.get('/api/reports/stock-by-location', headers={**hs, 'X-Company': cc}).json()
        check(f'the sample company {cc} has stock at three places and agrees with its ledger', [l['name'] for l in d['locations']] == ['Main store', 'Delivery van', 'Shop'] and all(Dec(l['value']) > 0 for l in d['locations']) and Dec(d['total']) == Dec(d['ledger']), d['locations'])
except Exception:
    import traceback; R.append(('the suite ran to the end', False, traceback.format_exc()[-1500:]))
finally:
    try:
        import db
        if getattr(db, 'pool', None): db.pool.close()
    except Exception: pass
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB], check=False)
for n, okk, d in R:
    if not okk: print('FAIL', n, '\n     ->', d)
print(f'{sum(o for _, o, _ in R)}/{len(R)} passed')
