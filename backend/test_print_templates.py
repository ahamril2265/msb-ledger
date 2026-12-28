"""Letterhead and print templates, on a scratch database (created and dropped here). How pages are laid out is tested in frontend/tests.
Run:  python test_print_templates.py"""
import base64, datetime, io, json, os, subprocess, zlib
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_templates_check'
pg = lambda exe, *a: subprocess.run([os.path.join(PG, exe), '-h', 'localhost', '-p', '5434', '-U', 'msb', *a, DB], check=True)
pg('dropdb.exe', '--if-exists', '--force'); pg('createdb.exe')
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'host=localhost port=5434 user=msb dbname={DB}'
HERE = os.path.dirname(os.path.abspath(__file__))
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:400]))
try:
    from db import tx, one, all_
    import migrate
    with tx() as cur: cur.execute(open(os.path.join(HERE, 'schema.sql')).read()); migrate.apply(cur); migrate.apply(cur)
    import testkit as kit, main, printing
    from PIL import Image
    c = kit.client(main.app); now = str(datetime.date.today())
    r = c.post('/api/start/create', json={'name': 'Mustawa', 'chart_method': 'industry', 'industry': 'distribution', 'staff_logins': True, 'reg_no': 'RC-1', 'address1': '1 Test Road',
                                         'owner_username': 'boss', 'owner_password': 'Str0ng-lorry-pass', 'first_period': '2020-01-01'})
    cid = str(r.json()['id']); kit.set_passwords('books', 'counter', 'store', 'ali', 'till1'); kit.enrol('boss')
    H = {**kit.bearer(kit.token(r)), 'X-Company': cid}
    HU = lambda u, portal=None, comp=cid: {**kit.sign_in(c, u, portal=portal), 'X-Company': comp}
    staff = {'bookkeeper': HU('books'), 'counter sales': HU('counter'), 'storekeeper': HU('store'), 'field sales': HU('ali', 'sales'), 'cashier': HU('till1', 'pos')}
    other = c.post('/api/companies', headers=H, json={'name': 'Rockwin', 'chart_method': 'industry', 'industry': 'retail', 'first_period': '2020-01-01'})
    H2 = {**H, 'X-Company': str(other.json()['id'])}
    setup = lambda h=H: c.get('/api/print/setup', headers=h).json()
    def pic(fmt='PNG', size=(200, 80), mode='RGB'):
        b = io.BytesIO(); Image.new(mode, size, 'navy' if mode == 'RGB' else 0).save(b, fmt); return b.getvalue()
    url = lambda raw, kind='png': f'data:image/{kind};base64,' + base64.b64encode(raw).decode()

    # ---- letterhead
    s = setup()
    check('nothing set up yet: default letterhead, no templates', s['letterhead']['logo'] is None and s['letterhead']['receipt_message'].startswith('Thank you') and s['templates'] == [], s)
    check('company details come along for printing', s['company']['reg_no'] == 'RC-1' and s['company']['address1'] == '1 Test Road', s['company'])
    lh = {k: v for k, v in s['letterhead'].items()}
    save = lambda h=H, **k: c.put('/api/print/letterhead', headers=h, json={**lh, **k})
    logo = url(pic())
    r = save(logo=logo, footer='Bank: BIBD 001', align='center', show_tax_no=True); s = setup()
    check('the owner saves a logo and options', r.status_code == 200 and s['letterhead']['logo'] == logo and s['letterhead']['footer'] == 'Bank: BIBD 001' and s['letterhead']['align'] == 'center', r.text)
    check('a JPEG logo works too', save(logo=url(pic('JPEG'), 'jpeg')).status_code == 200)
    check('the other company keeps its own letterhead', setup(H2)['letterhead']['logo'] is None)
    save(logo=logo)
    bad = {'SVG': 'data:image/svg+xml;base64,' + base64.b64encode(b'<svg onload="alert(1)"/>').decode(), 'a web address': 'https://example.com/a.png', 'a script address': 'javascript:alert(1)',
           'text named PNG': url(b'hello'), 'a GIF named PNG': url(pic('GIF', mode='L')), 'a TIFF named PNG': url(pic('TIFF')), 'a JPEG named PNG': url(pic('JPEG')),
           'a cut-off PNG': url(pic()[:60]), 'broken encoding': 'data:image/png;base64,@@@', 'extra text after it': logo + '" onerror="x', 'too many pixels': url(pic(size=(3001, 4)))}
    for what, v in bad.items(): check(f'logo refused: {what}', save(logo=v).status_code == 400, save(logo=v).text)
    def bomb():
        import struct
        chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
        return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 60000, 60000, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b'\0' * 1000)) + chunk(b'IEND', b'')
    check('logo refused: a tiny file that claims to be gigantic', save(logo=url(bomb())).status_code == 400)
    check('logo refused: over 300 KB', save(logo=url(os.urandom(310_000))).status_code in (400, 422))
    check('a refused logo leaves the old one in place', setup()['letterhead']['logo'] == logo)
    check('unknown or out-of-range options are refused', [save(**k).status_code for k in ({'evil': 1}, {'align': 'up'}, {'logo_height': 900}, {'footer': 'x' * 301})] == [422] * 4)

    # ---- templates
    base = printing.Design().model_dump()
    T = lambda h=H, kind='IV', name='Letter style', default=False, **d: c.post('/api/print/templates', headers=h, json={'kind': kind, 'name': name, 'is_default': default, 'design': {**base, **d}})
    r = T(title='Tax Invoice', columns=[{'key': 'discount', 'show': False}, {'key': 'amount', 'label': 'Total', 'w': 30}], signatures=['Received by']); a = r.json().get('id')
    t = setup()['templates']
    check('a template is saved and comes back the same', r.status_code == 200 and t[0]['design']['title'] == 'Tax Invoice' and t[0]['design']['columns'][1] == {'key': 'amount', 'label': 'Total', 'show': True, 'w': 30} and not t[0]['is_default'], r.text)
    box = {'id': 'b1', 'type': 'text', 'x': 10, 'y': 5, 'w': 60, 'h': 8, 'text': 'No. {doc_no}', 'size': 12, 'bold': True}
    r = c.put(f'/api/print/templates/{a}', headers=H, json={'kind': 'IV', 'name': 'By hand', 'is_default': True, 'design': {**base, 'header': {'height': 60, 'boxes': [box, {**box, 'id': 'b2', 'type': 'logo', 'text': ''}]}}})
    t = setup()['templates'][0]
    check('a page arranged by hand is saved', r.status_code == 200 and t['name'] == 'By hand' and t['design']['header']['boxes'][0]['text'] == 'No. {doc_no}' and t['is_default'], r.text)
    b = T(name='Second', default=True).json()['id']
    d = {x['name']: x['is_default'] for x in setup()['templates']}
    check('only one default for each document', d == {'By hand': False, 'Second': True}, d)
    check('the same name twice is refused, whatever its capitals', T(name='second').status_code == 400 and T(name=' SECOND ').status_code == 400)
    check('the same name is fine for another document', T(kind='QT', name='Second').status_code == 200)
    check('"Standard" is reserved for the built-in look', T(name='standard').status_code == 400)
    setd = lambda kind, i, h=H: c.post('/api/print/default', headers=h, json={'kind': kind, 'id': i})
    check('the default can be switched, and back to Standard', setd('IV', a).status_code == 200 and [x['id'] for x in setup()['templates'] if x['is_default']] == [a]
          and setd('IV', None).status_code == 200 and not any(x['is_default'] for x in setup()['templates']))
    check('a quotation template cannot be the invoice default', setd('IV', next(x['id'] for x in setup()['templates'] if x['kind'] == 'QT')).status_code == 400)
    check('a template cannot be moved to another document', c.put(f'/api/print/templates/{a}', headers=H, json={'kind': 'QT', 'name': 'x', 'design': base}).status_code == 400)
    check('every report, document and the till receipt can have one', all(T(kind=k, name='All', paper='80mm' if k == 'RECEIPT' else 'A4').status_code == 200 for k in printing.KINDS))
    check('receipts need receipt paper, and nothing else may use it', T(kind='RECEIPT', name='r', paper='A4').status_code == 400 and T(name='r', paper='80mm').status_code == 400)
    junk = [{'paper': 'A0'}, {'color': 'red;background:url(//evil)'}, {'font': 'x'}, {'size': 99}, {'margin': -1}, {'title': 'x' * 121}, {'signatures': ['a'] * 5}, {'surprise': 1},
            {'columns': [{'key': 'a b"', 'show': True}]}, {'header': {'height': 9999, 'boxes': []}}, {'header': {'height': 50, 'boxes': [{**box, 'type': 'script'}]}},
            {'header': {'height': 50, 'boxes': [{**box, 'color': '#12345g'}]}}, {'header': {'height': 50, 'boxes': [{**box, 'x': -5}]}}, {'header': {'height': 50, 'boxes': [{**box, 'id': f'b{i}'} for i in range(81)]}}]
    got = [T(name='junk', **j).status_code for j in junk]
    check('anything outside the fixed choices is refused', got == [422] * len(junk), got)
    check('no numbers that are not numbers', c.post('/api/print/templates', headers={**H, 'Content-Type': 'application/json'}, content='{"kind":"IV","name":"n","design":{"margin":NaN}}').status_code == 422)
    check('two boxes with one id, or a column twice, are refused', T(name='j', header={'height': 50, 'boxes': [box, box]}).status_code == 400 and T(name='j', columns=[{'key': 'qty'}, {'key': 'qty'}]).status_code == 400)
    check('an unknown report is refused', T(kind='salaries').status_code == 400 and setd('salaries', None).status_code == 400)

    # ---- who may do what
    n = len(setup()['templates'])
    for who, h in staff.items():
        check(f'{who}: can print with the templates', len(setup(h)['templates']) == n and setup(h)['can_edit'] is False)
        got = [T(h=h, name='mine').status_code, c.put(f'/api/print/templates/{a}', headers=h, json={'kind': 'IV', 'name': 'x', 'design': base}).status_code,
               c.delete(f'/api/print/templates/{a}', headers=h).status_code, setd('IV', a, h).status_code, save(h=h).status_code]
        check(f'{who}: cannot change them', got == [403] * 5, got)
    check('signed out: nothing', c.get('/api/print/setup', headers={'X-Company': cid}).status_code == 401 and T(h={'X-Company': cid}).status_code == 401)
    check("one company cannot see, change, delete or use another's templates", setup(H2)['templates'] == [] and c.put(f'/api/print/templates/{a}', headers=H2, json={'kind': 'IV', 'name': 'x', 'design': base}).status_code == 404
          and c.delete(f'/api/print/templates/{a}', headers=H2).status_code == 404 and setd('IV', a, H2).status_code == 404)
    r = c.delete(f'/api/print/templates/{b}', headers=H)
    check('the owner deletes a template; a second time it is gone', r.status_code == 200 and c.delete(f'/api/print/templates/{b}', headers=H).status_code == 404 and len(setup()['templates']) == n - 1)
    with tx() as cur: acts = [x['action'] for x in all_(cur, "SELECT DISTINCT action FROM audit_log WHERE entity IN ('print_template','letterhead') ORDER BY 1")]
    check('every change is in the audit trail', acts == ['create', 'default', 'delete', 'update'], acts)

    # ---- what a printed document needs
    cu = c.post('/api/customers', headers=H, json={'code': 'C1', 'name': 'Kedai Satu', 'address': '5 Jalan Ujian', 'city': 'Bandar', 'phone': '223', 'credit_term_days': 14})
    cu = cu.json()['id']
    acct = next(x['id'] for x in c.get('/api/accounts', headers=H).json() if x['type'] == 'income')
    r = c.post('/api/documents', headers=H, json={'doc_type': 'IV', 'doc_date': now, 'customer_id': cu, 'post': True, 'lines': [{'account_id': acct, 'description': 'Delivery', 'qty': 1, 'unit_price': 25}]})
    d = c.get(f"/api/documents/{r.json().get('id')}", headers=H).json()
    check("an invoice carries the customer's address, phone and terms", (d.get('party_address'), d.get('party_city'), d.get('party_phone'), d.get('terms_days')) == ('5 Jalan Ujian', 'Bandar', '223', 14), r.text + str(d)[:300])
    st = c.get('/api/reports/customer-statement', headers=H, params={'party_id': cu, 'date_from': now, 'date_to': now}).json()
    check('a statement carries the address too', st['party'].get('address') == '5 Jalan Ujian' and st['party'].get('city') == 'Bandar', st.get('party'))

    # ---- audit packs: the logo is printed, and a final pack never changes
    pid = c.post('/api/audit-packs', headers=H, json={'date_from': '2026-01-01', 'date_to': '2026-12-31'}).json()['id']
    pdf = lambda i: c.get(f'/api/audit-packs/{i}/file/pdf', headers=H).content
    import re
    images = lambda b: len(re.findall(rb'/Subtype\s*/Image', b))
    withlogo = pdf(pid); check('the audit pack PDF shows the logo', withlogo[:4] == b'%PDF' and images(withlogo) >= 1, images(withlogo))
    check('the pack screen does not carry the whole picture', 'logo' not in c.get(f'/api/audit-packs/{pid}', headers=H).json()['company'])
    c.post(f'/api/audit-packs/{pid}/finalize', headers=H, json={'lock_period': False})
    save(logo=None); prof = c.get('/api/company/profile', headers=H).json()
    c.put('/api/company/profile', headers=H, json={**{k: prof[k] for k in main.PROFILE}, 'name': 'New Name Sdn Bhd', 'address1': '99 Moved Road'})
    check('a final pack keeps the logo, name and address it was issued with', images(pdf(pid)) >= 1 and c.get(f'/api/audit-packs/{pid}', headers=H).json()['company']['name'] == 'Mustawa')
    p2 = c.post('/api/audit-packs', headers=H, json={'date_from': '2026-01-01', 'date_to': '2026-12-31'}).json()['id']
    check('a new pack uses the new details, and no logo once it is removed', images(pdf(p2)) == 0 and c.get(f'/api/audit-packs/{p2}', headers=H).json()['company']['name'] == 'New Name Sdn Bhd')
    with tx() as cur: cur.execute("UPDATE letterhead SET logo='data:image/png;base64,AAAA' WHERE company_id=%s", (cid,))
    check('a damaged logo does not stop a pack from downloading', pdf(p2)[:4] == b'%PDF')

    # ---- backup, restore, deleting a company
    import backup
    save(logo=logo)
    with tx() as cur:
        data = json.loads(json.dumps(backup.dump(cur))); before = (setup(), data['tables']['print_template'])
        T(name='After the backup'); backup.load(cur, data)
        same = json.loads(json.dumps(backup.dump(cur)))['tables']['print_template'] == before[1]
        check('a backup keeps the logo and every template', same and one(cur, "SELECT logo FROM letterhead WHERE company_id=%s", cid)['logo'] == logo)
        cur.execute("INSERT INTO print_template(company_id,kind,name,design) VALUES (%s,'IV','Theirs','{}')", (H2['X-Company'],))
        backup.delete_company(cur, int(cid)); left = all_(cur, "SELECT company_id FROM print_template"); lh2 = one(cur, "SELECT count(*) n FROM letterhead WHERE company_id=%s", cid)['n']
        check("deleting a company removes its letterhead and templates, not the other company's", [x['company_id'] for x in left] == [int(H2['X-Company'])] and lh2 == 0, left)
finally:
    pg('dropdb.exe', '--if-exists', '--force')
for n, good, d in R: print(('  ok    ' if good else '  FAIL  ') + n + ('' if good else f'\n          -> {d}'))
print(f'\n{sum(g for _, g, _ in R)}/{len(R)} passed')
raise SystemExit(0 if all(g for _, g, _ in R) else 1)
