"""One owner per company, on a scratch database (created and dropped here): setting a company up creates its owner, and no owner or
staff login can reach another owner's company in any way.
Run:  python test_one_owner.py"""
import copy, json, os, re, subprocess, sys
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin'); HERE = os.path.dirname(os.path.abspath(__file__))
DB = 'msb_one_owner_check'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'host=localhost port=5434 user=msb dbname={DB}'
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:400]))
STAFF = ('books', 'counter', 'store', 'ali', 'siti', 'till1')


def upgrade():
    """Databases from before: every login saw every company."""
    import migrate
    text = open(os.path.join(HERE, 'migrations.sql'), encoding='utf-8').read(); old = text[:text.index('-- One owner per company.')]
    def fresh(cur): cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public"); cur.execute(open(os.path.join(HERE, 'schema.sql')).read())
    people = "INSERT INTO app_user(username,full_name,role,password_hash,active) VALUES ('gone','G','admin','x',false),('one','O','admin','x',true),('two','T','admin','x',true),('sue','S','sales','x',true)"
    with tx() as cur:
        fresh(cur); cur.execute(old); cur.execute(people); cur.execute("INSERT INTO company(code,name) VALUES ('A','A Co'),('B','B Co')")
        migrate.apply(cur); migrate.apply(cur)
        co = {x['owner_id'] for x in all_(cur, "SELECT owner_id FROM company")}; u = {x['username']: (x['role'], x['owner_id']) for x in all_(cur, "SELECT username, role, owner_id FROM app_user")}
        check('upgrade: the first working owner gets the companies and staff, other owners become their bookkeepers', co == {2} and u == {'gone': ('bookkeeper', 2), 'one': ('admin', None), 'two': ('bookkeeper', 2), 'sue': ('sales', 2)}, (co, u))
        fresh(cur); cur.execute(old); cur.execute(people); migrate.apply(cur)
        u = {x['username']: (x['role'], x['owner_id']) for x in all_(cur, "SELECT username, role, owner_id FROM app_user")}
        check('upgrade with no company yet: owner logins stay owners', [u[x][0] for x in ('one', 'two')] == ['admin'] * 2 and u['sue'] == ('sales', 2), u)
        fresh(cur); migrate.apply(cur)


def ask(m, path, by=None, **k):
    """One request; a crash inside the server counts as status 500 instead of stopping the suite."""
    try: return (by or c).request(m, path, **k)
    except Exception as e: return SimpleNamespace(status_code=500, text=repr(e))


def setup(name, owner, **kw):
    return c.post('/api/start/create', json={'name': name, 'industry': 'distribution', 'owner_username': owner, 'owner_full_name': owner.title() + ' Owner', 'owner_password': PW,
                                             'staff_logins': True, 'lock_before_first_period': False, **kw})


def fill(H, cid, tag):
    """A company with a bit of everything, all of it carrying the tag."""
    h = {**H, 'X-Company': str(cid)}
    def ok(r): assert r.status_code == 200, r.text; return r.json()
    d = {'h': h, 'cid': cid}
    d['cust'] = ok(c.post('/api/customers', headers=h, json={'code': 'C1', 'name': f'{tag} Customer'}))['id']
    d['supp'] = ok(c.post('/api/suppliers', headers=h, json={'code': 'S1', 'name': f'{tag} Supplier'}))['id']
    d['cat'] = ok(c.post('/api/item-categories', headers=h, json={'name': f'{tag} CATEGORY'}))['id']
    d['item'] = ok(c.post('/api/items', headers=h, json={'code': 'I1', 'description': f'{tag} Item', 'item_group': f'{tag} CATEGORY', 'base_uom': 'PCS', 'sell_price': 3, 'barcode': '955000'}))['id']
    d['loc'] = ok(c.post('/api/stock-locations', headers=h, json={'name': f'{tag} Van'}))['id']
    doc = lambda t, **k: ok(c.post('/api/documents', headers=h, json={'doc_type': t, 'doc_date': str(TODAY), 'post': True, **k}))['id']
    d['pi'] = doc('PI', supplier_id=d['supp'], lines=[{'item_id': d['item'], 'qty': 50, 'unit_price': 2}])
    d['iv'] = doc('IV', customer_id=d['cust'], description=f'{tag} note', lines=[{'item_id': d['item'], 'qty': 4, 'unit_price': 3}])
    acc = ok(c.get('/api/accounts', headers=h)); d['bank'] = next(a['id'] for a in acc if a['special'] == 'BANK'); d['acc'] = next(a['id'] for a in acc if a['code'] == '4000')
    d['or'] = doc('OR', customer_id=d['cust'], bank_account_id=d['bank'], total=5, allocations=[{'to_doc_id': d['iv'], 'amount': 5}])
    d['draft'] = ok(c.post('/api/documents', headers=h, json={'doc_type': 'IV', 'doc_date': str(TODAY), 'customer_id': d['cust'], 'lines': [{'item_id': d['item'], 'qty': 1, 'unit_price': 3}]}))['id']
    d['req'] = ok(c.post('/api/requests', headers=h, json={'customer_id': d['cust'], 'note': f'{tag} order', 'lines': [{'item_id': d['item'], 'qty': 1, 'unit_price': 3}]}))['id']
    d['pack'] = ok(c.post('/api/audit-packs', headers=h, json={'date_from': '2026-01-01', 'date_to': str(TODAY), 'title': f'{tag} pack'}))['id']
    d['tpl'] = ok(c.post('/api/print/templates', headers=h, json={'kind': 'IV', 'name': f'{tag} style', 'is_default': True, 'design': {}}))['id']
    with tx() as cur: d['alloc'] = one(cur, "SELECT id FROM allocation WHERE company_id=%s", cid)['id']
    return d


def belongings(owner_id):
    """Everything an owner has, as one text: equal before and after means nothing was touched."""
    import backup
    with tx() as cur:
        d = backup.dump(cur, owner_id)['tables']; d.pop('app_user')        # sign-in details change by themselves
        d['audit_log'] = [x for x in d['audit_log'] if x['entity'] != 'system']       # downloading a backup is itself logged
        return json.dumps(d, sort_keys=True, default=str)


def differs(a, b):
    """Which tables, and the first row, for a failure message."""
    a, b = json.loads(a), json.loads(b)
    return {t: [x for x in a[t] + b[t] if (x in a[t]) != (x in b[t])][:2] for t in a if a[t] != b[t]}


def created():
    """Setting a company up: no sign-in, the setup code, and a new login for its owner."""
    for bad in ('', 'wrong-code-0123456789'):
        r = c.post('/api/start/create', headers={'X-Setup-Code': bad}, json={'name': 'Sneaky Co', 'owner_username': 'sneaky', 'owner_password': PW})
        check(f"creating a company {'without the' if not bad else 'with a wrong'} setup code is refused, also on a set-up system", r.status_code == 403 and 'code' in r.text, r.text)
    check('...nothing was created', [x['name'] for x in c.get('/api/start/companies').json()] == ['Alpha Trading'])
    check('the start screen knows the code is needed', c.get('/api/setup/status').json() == {'first_run': False, 'code_needed': True})
    check('loading a backup or the sample stays refused once set up, even with the code', [c.post('/api/setup/' + x, json={}).status_code for x in ('restore', 'sample')] == [409, 409])
    r = setup('Beta Trading', 'ALICE'); check("another company's username cannot be taken over", r.status_code == 400 and 'already taken' in r.text and not kit.token(r), r.text)
    r = setup('alpha trading', 'bob'); check('the same company name twice is refused, and leaves no login behind', r.status_code == 400 and c.post('/api/login', json={'username': 'bob', 'password': PW}).status_code == 401, r.text)
    o = c.get('/api/setup/options').json(); check('the wizard shows visitors no company to copy from', o['companies'] == [] and o['templates'], o['companies'])
    r = setup('Copy Co', 'carl', chart_method='copy', copy_from=A['cid']); check("...and copying another owner's chart is refused", r.status_code == 400 and 'carl' not in str(c.get('/api/users', headers=A['h']).json()), r.text)
    r = setup('Beta Trading', 'bob')
    check('a second company is created without anyone signing in, and its new owner is signed in', r.status_code == 200 and r.json()['user']['username'] == 'bob' and kit.token(r), r.text)
    check('its sample staff get free usernames', [x['username'] for x in r.json()['staff']] == [x + '2' for x in ('books', 'counter', 'store', 'ali', 'siti')] + ['till12'], r.json()['staff'])
    with tx() as cur: own = {x['name']: x['u'] for x in all_(cur, "SELECT co.name, u.username u FROM company co JOIN app_user u ON u.id=co.owner_id")}
    check('each company has its own owner', own == {'Alpha Trading': 'alice', 'Beta Trading': 'bob'}, own)
    with ThreadPoolExecutor(4) as ex: rs = sorted(x.status_code for x in ex.map(lambda i: setup(f'Race {i} Co', 'racer', staff_logins=False), range(4)))
    check('the same username asked for four times at once is given once', rs == [200, 400, 400, 400], rs)
    h = kit.sign_in(c, 'racer', PW); kit.enrol('racer'); h = kit.sign_in(c, 'racer', PW)
    c.post('/api/me/confirm', headers=h, json={'password': PW, 'code': kit.code('racer')})
    check('starting again removes only that owner', c.post('/api/admin/reset', headers=h, json={'confirm': 'RESET'}).status_code == 200 and [x['name'] for x in c.get('/api/start/companies').json()] == ['Alpha Trading', 'Beta Trading'])


def apart():
    """Bob and Bob's staff against Alice's company, through every address the server has."""
    me = c.get('/api/me', headers=B['h']).json()
    check('an owner sees only their own company', [x['name'] for x in me['companies']] == ['Beta Trading'] and me['pos_company_id'] == B['cid'], me['companies'])
    check('...and so do their staff', all([x['name'] for x in c.get('/api/me', headers=S[u]).json()['companies']] == [n] for u, n in (('books', 'Alpha Trading'), ('till1', 'Alpha Trading'), ('books2', 'Beta Trading'), ('till12', 'Beta Trading'))))
    for who, n in ((B['h'], 'bob'), (S['books2'], 'books2'), (S['till12'], 'till12')):
        r = c.get('/api/customers', headers={**who, 'X-Company': str(A['cid'])})
        check(f"{n} cannot open the other company", r.status_code in (400, 403) and 'ALPHA' not in r.text, r.text)
    L = lambda u, cid, pw=kit.PW: c.post('/api/login', json={'username': u, 'password': pw, 'portal': 'admin', 'company_id': cid})
    r = L('books', B['cid']); check('picking a company and signing in with a login from another one is refused, with the reason', r.status_code == 403 and "doesn't belong" in r.text and not kit.token(r), r.text)
    check('...the right one works', L('books', A['cid']).status_code == 200)
    # every GET, with Alice's record numbers, while in Bob's own company
    num = {'cust_id': 'cust', 'item_id': 'item', 'lid': 'loc', 'kid': 'cat', 'aid': 'acc', 'acc_id': 'acc', 'doc_id': 'iv', 'alloc_id': 'alloc', 'rid': 'req', 'tid': 'tpl', 'uid': 'uid', 'pid': 'pack'}
    def fill_in(p, d, **more): return re.sub(r'\{(\w+)\}', lambda m: str(more.get(m[1]) or d.get(num.get(m[1]), 1)), p)
    paths = main.app.openapi()['paths']
    gets = [fill_in(p, A, name='X', kind=k, code='955000') for p, ms in paths.items() if 'get' in ms and p.startswith('/api/') and p != '/api/start/companies' for k in (('pdf', 'xlsx') if '{kind}' in p else ('',))]
    gets = [g for g in gets if not g.endswith('/reports/X')] + [f'/api/reports/{n}{q}' for n in main.REPORTS for q in (f"?party_id={A['cust']}", f"?company=ALL&party_id={A['supp']}", f"?company={A['cid']}&party=supplier&party_id={A['supp']}&item_id={A['item']}")]
    gets += [f"/api/open-items?party={p}&party_id={A[k]}" for p, k in (('customer', 'cust'), ('supplier', 'supp'))]
    who = (B['h'], *({**S[u], 'X-Company': str(B['cid'])} for u in ('books2', 'counter2', 'ali2')))
    def read(h):
        mine = kit.client(main.app)
        return [(g, ask('get', g, mine, headers=h)) for g in gets]
    with ThreadPoolExecutor(4) as ex: got = [x for rs in ex.map(read, who) for x in rs]
    seen, own = len(got), sum('BETA' in r.text for _, r in got)
    leaks = [(g, r.status_code, r.text[:80]) for g, r in got if 'ALPHA' in r.text.upper().replace('ALPHABET', '') or 'alice' in r.text.lower() or r.status_code >= 500]
    check(f'{seen} reads with the other company\'s record numbers show nothing of it', not leaks and own > 50, (own, leaks[:5]))
    # every change, with Alice's record numbers
    before = belongings(A['uid']); worked = []
    bodies = {'post': [{}, {'allocations': [{'to_doc_id': A['iv'], 'amount': 1}], 'from_doc_id': A['or'], 'to_doc_id': A['iv'], 'amount': 1, 'doc_ids': [A['or']], 'cleared': True, 'reason': 'x', 'confirm': 'x', 'kind': 'IV', 'template_id': A['tpl'], 'id': A['tpl']}],
              'put': [{'name': 'Hacked', 'full_name': 'Hacked', 'role': 'sales', 'active': True, 'code': '4000', 'design': {}, 'kind': 'IV', 'is_default': True, 'reset_password': True, 'lines': [], 'doc_type': 'IV', 'doc_date': str(TODAY), 'customer_id': A['cust']}], 'delete': [None]}
    # complete, valid requests where the general one above would be turned away for its form alone
    exact = {('put', '/api/accounts/{aid}'): {'code': '4999', 'name': 'Hacked', 'type': 'income'}, ('put', '/api/print/templates/{tid}'): {'kind': 'IV', 'name': 'Hacked', 'is_default': True, 'design': {}},
             ('put', '/api/audit-packs/{pid}'): {'title': 'Hacked', 'date_from': '2026-01-01', 'date_to': str(TODAY), 'compare': True, 'prepared_by': 'x', 'approved_by': 'x', 'cover_note': 'x', 'edits': {}},
             ('post', '/api/requests/{rid}/reject'): {'review_note': 'no'}}
    skip = {'/api/login', '/api/logout', '/api/companies', '/api/start/create', '/api/admin/reset', '/api/admin/restore', '/api/company/delete'} | {p for p in paths if p.startswith(('/api/me', '/api/setup'))}
    tried, judged = 0, set()
    for p, ms in paths.items():
        if '{' not in p or p in skip: continue
        for m in set(ms) - {'get'}:
            for j in [exact[m, p]] if (m, p) in exact else bodies[m]:
                r = ask(m, fill_in(p, A, src='ALPHA', dst='ALPHA', code='ALPHA', to='DO'), headers=B['h'], json=j); tried += 1
                if r.status_code < 400 or r.status_code >= 500: worked.append((m, p, r.status_code, r.text[:80]))
                if r.status_code != 422: judged.add((m, p))
    check(f'{tried} changes aimed at the other company\'s records are refused', not worked and tried > 20, worked)
    want = {(m, p) for p, ms in paths.items() if '{' in p and p not in skip for m in set(ms) - {'get'}}
    check('...every one of them because of whose record it is, not a badly formed request', judged == want, want - judged)
    # her records named inside his own new documents
    doc = lambda **k: c.post('/api/documents', headers=B['h'], json={'doc_date': str(TODAY), 'post': True, **k}).status_code
    good = {'item_id': B['item'], 'qty': 1, 'unit_price': 1}
    rs = [doc(doc_type='IV', customer_id=A['cust'], lines=[good]), doc(doc_type='IV', customer_id=B['cust'], lines=[{**good, 'item_id': A['item']}]), doc(doc_type='IV', customer_id=B['cust'], location_id=A['loc'], lines=[good]),
          doc(doc_type='JE', lines=[{'account_id': A['bank'], 'debit': 1}, {'account_id': B['bank'], 'credit': 1}]), doc(doc_type='OR', customer_id=B['cust'], bank_account_id=A['bank'], total=1),
          doc(doc_type='OR', customer_id=B['cust'], bank_account_id=B['bank'], total=1, allocations=[{'to_doc_id': A['iv'], 'amount': 1}]), c.post('/api/print/default', headers=B['h'], json={'kind': 'IV', 'template_id': A['tpl'], 'id': A['tpl']}).status_code,
          c.post('/api/allocations', headers=B['h'], json={'from_doc_id': B['or'], 'to_doc_id': A['iv'], 'amount': 1}).status_code]
    check('documents cannot use the other company\'s customers, items, places, accounts or invoices', all(400 <= x < 500 for x in rs), rs)
    check('nothing of the other company changed', belongings(A['uid']) == before)
    mine = [doc(doc_type='JE', lines=[{'account_id': B['acc'], 'debit': 1}, {'account_id': B['bank'], 'credit': 1}]), doc(doc_type='OR', customer_id=B['cust'], bank_account_id=B['bank'], total=1, allocations=[{'to_doc_id': B['iv'], 'amount': 1}]),
            doc(doc_type='IV', customer_id=B['cust'], location_id=B['loc'], lines=[{'account_id': B['acc'], 'description': 'Fee', 'qty': 1, 'unit_price': 1}])]
    check('...while the same requests with their own records work', mine == [200] * 3, mine)


def logins():
    """One owner per company, who manages only their own staff."""
    u = c.get('/api/users', headers=B['h']).json()['users']
    check('the list shows only their own logins', {x['username'] for x in u} == {'bob'} | set(STAFF2), [x['username'] for x in u])
    add = lambda role: c.post('/api/users', headers=B['h'], json={'username': 'extra', 'full_name': 'E', 'role': role})
    r = add('admin'); check('a second owner for the company is refused', r.status_code == 400 and 'one owner' in r.text, r.text)
    ids = {x['username']: x['id'] for x in u}; put = lambda i, **k: c.put(f'/api/users/{i}', headers=B['h'], json={'full_name': 'N', 'role': 'sales', 'active': True, **k})
    r = put(ids['books2'], role='admin'); check('...also by changing a staff role', r.status_code == 400 and 'one owner' in r.text, r.text)
    check('...and the owner cannot step down or switch themselves off', [put(ids['bob']).status_code, put(ids['bob'], role='admin', active=False).status_code] == [400, 400])
    with tx() as cur: hers = {x['username']: x['id'] for x in all_(cur, "SELECT id, username FROM app_user WHERE owner_id=%s OR id=%s", A['uid'], A['uid'])}
    rs = [put(hers['books'], reset_password=True).status_code, put(hers['alice'], role='admin').status_code, put(hers['alice'], active=False).status_code] + [c.post(f"/api/users/{hers[x]}/mfa-reset", headers=B['h']).status_code for x in ('books', 'alice')]
    check("another owner's logins cannot be changed or reset", rs[:1] + rs[3:] == [404] * 3 and set(rs) <= {400, 404}, rs)
    r = add('sales'); check('a new staff login works in this company only', r.status_code == 200); kit.set_passwords('extra')
    check('...and sees just that one', [x['name'] for x in c.get('/api/me', headers=kit.sign_in(c, 'extra')).json()['companies']] == ['Beta Trading'])
    r = c.post('/api/companies', headers=B['h'], json={'name': 'Beta Second', 'chart_method': 'copy', 'copy_from': A['cid']}); check("a signed-in owner cannot copy another owner's chart", r.status_code == 400, r.text)
    r = c.post('/api/companies', headers=B['h'], json={'name': 'Beta Second', 'chart_method': 'copy', 'copy_from': B['cid'], 'lock_before_first_period': False})
    check('an owner can add another company of their own', r.status_code == 200 and [x['name'] for x in c.get('/api/me', headers=B['h']).json()['companies']] == ['Beta Trading', 'Beta Second'], r.text); B['cid2'] = r.json()['id']
    check('...the wizard offers only their own to copy', [x['name'] for x in c.get('/api/setup/options', headers=B['h']).json()['companies']] == ['Beta Trading', 'Beta Second'])
    ids = [x['id'] for x in c.get('/api/me', headers=B['h']).json()['companies']]
    allv = c.get('/api/reports/dashboard?company=ALL', headers=B['h']).json(); one_ = c.get('/api/reports/dashboard', headers=B['h']).json()
    check('...and "all companies" adds up only their own', float(allv['stock_value']) == float(one_['stock_value']) == 92 and len(ids) == 2, (allv['stock_value'], one_['stock_value']))
    check('...while the other owner still sees one', len(c.get('/api/me', headers=A['h']).json()['companies']) == 1)


def deleting():
    """A login made by mistake can be deleted; one that has made any record cannot."""
    users = lambda H=None: {x['username']: x for x in c.get('/api/users', headers=H or B['h']).json()['users']}
    gone = lambda uid, H=None: c.delete(f'/api/users/{uid}', headers=H or B['h'])
    def made(name, role):
        r = kit.add_login(c, B['h'], name, role); assert r.status_code == 200, r.text
        return r.json()['id']
    u = users(); check('the list says who can be deleted: not the owner', u['bob']['can_delete'] is False and u['store2']['can_delete'] is True, {k: v['can_delete'] for k, v in u.items()})
    i = made('mistyped', 'sales'); h = kit.sign_in(c, 'mistyped'); r = c.put('/api/me/password', headers=h, json={'current': PW_KIT, 'new': 'copper lantern drifting 4'}); assert r.status_code == 200, r.text
    h = kit.sign_in(c, 'mistyped', 'copper lantern drifting 4'); check('setting: they signed in and chose a password', c.get('/api/me', headers=h).status_code == 200)
    check('only the owner can delete a login', [gone(i, {**S[x], 'X-Company': str(B['cid'])}).status_code for x in STAFF2 if x not in ('ali2', 'siti2', 'till12')] == [403] * 3)
    check("another owner cannot", gone(i, A['h']).status_code == 404 and 'mistyped' in users())
    r = gone(i); check('a login that made no records is deleted', r.status_code == 200 and 'mistyped' not in users(), r.text)
    check('...is signed out at once, and cannot sign in again', c.get('/api/me', headers=h).status_code == 401 and kit.login(c, 'mistyped', 'copper lantern drifting 4').status_code == 401)
    with tx() as cur: a = one(cur, "SELECT user_id, detail FROM audit_log WHERE entity='user' AND entity_id=%s AND action='delete'", i)
    check('...and the audit trail says who deleted what, with what that login had changed', a and a['user_id'] == B['uid'] and a['detail']['username'] == 'mistyped' and [x['action'] for x in a['detail']['own_changes']] == ['password_change'], a)
    check('...a second try finds nothing', gone(i).status_code == 404)
    j = made('mistyped', 'cashier'); check('...and the username is free again', j != i and gone(j).status_code == 200)
    r = gone(B['uid']); check('the owner cannot delete themselves', r.status_code == 400 and 'own login' in r.text, r.text)
    # one login for each kind of record that can name it
    import backup
    with tx() as cur: links = sorted((t, col) for t, col, up in backup._foreign_keys(cur) if up == 'app_user' and t not in ('user_session', 'known_device', 'audit_log'))
    k = made('worker', 'field_sales'); hk = {**kit.sign_in(c, 'worker'), 'X-Company': str(B['cid'])}
    r = c.post('/api/requests', headers=hk, json={'customer_id': B['cust'], 'lines': [{'item_id': B['item'], 'qty': 1, 'unit_price': 3}]}); assert r.status_code == 200, r.text
    r = gone(k); check('someone who submitted an order is kept', r.status_code == 400 and 'Switch it off instead' in r.text and users()['worker']['can_delete'] is False, r.text)
    look, main._made_records = main._made_records, lambda cur, uids: set()      # as if the order had come in just after we looked
    try: r = gone(k)
    finally: main._made_records = look
    check('...also when the order arrives at the very moment of deleting', r.status_code == 400 and 'Switch it off instead' in r.text and c.get('/api/me', headers=hk).status_code == 200, r.text)
    kept = []
    for t, col in links:                             # put the name on an existing record, look, and take it off again
        n = made('probe', 'sales')
        with tx() as cur:
            row = one(cur, f'SELECT ctid::text c, "{col}" was FROM "{t}" LIMIT 1')
            if row: cur.execute(f'UPDATE "{t}" SET "{col}"=%s WHERE ctid=%s::tid', (n, row['c']))
            x = main._made_records(cur, [n]); cur.connection.rollback()
        kept.append((t, col, bool(row), n in x)); assert gone(n).status_code == 200
    check(f'every one of the {len(links)} places that can name a login is looked at', len(links) >= 8 and all(seen for _, _, there, seen in kept if there), [x for x in kept if x[2] and not x[3]])
    check('...with a real record tried in most of them', sum(there for *_, there, _ in kept) >= 6, [x[:2] for x in kept if not x[2]])
    c.put(f'/api/users/{k}', headers=B['h'], json={'full_name': 'worker', 'role': 'field_sales', 'active': False}); check('...and can still be switched off', users()['worker']['active'] is False and c.get('/api/me', headers=hk).status_code == 401)
    r = c.get('/api/admin/backup', headers=B['h']); check('a backup still downloads afterwards', r.status_code == 200 and 'mistyped' in r.text, r.text[:200])


def confirm(d, user): assert c.post('/api/me/confirm', headers=d['h'], json={'password': PW, 'code': kit.code(user)}).status_code == 200


def back_in(d, user, name='Beta Trading'):
    kit.enrol(user); d['h'] = kit.sign_in(c, user, PW); cid = next(x['id'] for x in c.get('/api/me', headers=d['h']).json()['companies'] if x['name'] == name)
    d['h'] = {**d['h'], 'X-Company': str(cid)}; confirm(d, user); return cid


def backups():
    """Backup, restore, reset and delete reach only the owner's own companies."""
    import backup
    confirm(A, 'alice'); confirm(B, 'bob')
    with tx() as cur: hash_a = str(all_(cur, "SELECT * FROM app_user WHERE id=%s OR owner_id=%s ORDER BY id", A['uid'], A['uid']))
    ba, bb = c.get('/api/admin/backup', headers=A['h']), c.get('/api/admin/backup', headers=B['h'])
    check("a backup holds the owner's own companies and logins only", 'BETA' in bb.text and 'ALPHA' not in bb.text and 'alice' not in bb.text and {x['username'] for x in bb.json()['tables']['app_user']} == {'bob', 'extra', 'worker'} | set(STAFF2)
          and bb.json()['summary']['companies'] == ['Beta Trading', 'Beta Second'] and 'ALPHA' in ba.text and 'BETA' not in ba.text, bb.json()['summary'])
    ba, bb = ba.json(), bb.json(); alice = belongings(A['uid'])
    with tx() as cur: count = lambda d: {t: len(r) for t, r in d['tables'].items()}; whole, a, b = count(backup.dump(cur)), count(backup.dump(cur, A['uid'])), count(backup.dump(cur, B['uid']))
    check('the two owners together are the whole system, row for row', all(v == a[t] + b[t] for t, v in whole.items()), {t: (v, a[t], b[t]) for t, v in whole.items() if v != a[t] + b[t]})
    # tampered files
    def spoil(f): d = copy.deepcopy(bb); f(d['tables']); return c.post('/api/admin/restore', headers=B['h'], json=d)
    mine = lambda: belongings(B['uid'])
    bob = mine()
    tries = {'a document in the other company': lambda t: t['document'][0].update(company_id=A['cid']), "a line on the other company's document": lambda t: t['document_line'][0].update(document_id=A['iv']),
             "the other owner's company": lambda t: t['company'][0].update(owner_id=A['uid']), 'staff of the other owner': lambda t: t['app_user'][-1].update(owner_id=A['uid']),
             'a ledger entry on their account': lambda t: t['gl_entry'][0].update(account_id=A['bank']), 'document numbers of their company': lambda t: t['doc_sequence'][0].update(company_id=A['cid']),
             'a second owner': lambda t: t['app_user'][-1].update(role='admin', owner_id=None), 'an owner under an owner': lambda t: t['app_user'][-1].update(role='admin'),
             'a missing owner': lambda t: t['company'][0].update(owner_id=None), 'the same record twice': lambda t: t['customer'].append(dict(t['customer'][0])), 'a number that is not one': lambda t: t['customer'][0].update(id='1; DROP TABLE x')}
    rs = {n: spoil(f) for n, f in tries.items()}
    check('changed backup files are refused', all(r.status_code == 400 for r in rs.values()), {n: (r.status_code, r.text[:90]) for n, r in rs.items() if r.status_code != 400})
    check('...and change nothing for anyone', mine() == bob and belongings(A['uid']) == alice, (differs(mine(), bob), differs(belongings(A['uid']), alice)))
    # restore your own
    c.post('/api/customers', headers=B['h'], json={'code': 'C9', 'name': 'BETA after the backup'})
    r = c.post('/api/admin/restore', headers=B['h'], json=bb); check('restoring your own backup works, with the same usernames', r.status_code == 200 and r.json()['renamed'] == {}, r.text[:300])
    check('...the other owner stays signed in and untouched; you sign in again', c.get('/api/me', headers=A['h']).status_code == 200 and belongings(A['uid']) == alice and c.get('/api/me', headers=B['h']).status_code == 401, differs(belongings(A['uid']), alice))
    back_in(B, 'bob'); check('...and everything is as it was in the backup', mine() == bob, differs(mine(), bob))
    # a backup whose record numbers and names are in use by someone else here: Bob opens a copy of Alice's
    rows = lambda h: [c.get('/api/reports/' + n, headers=h).json() for n in ('stock-by-location', 'sales-by-item')]
    tb = lambda h: [(x['code'], x['debit'], x['credit']) for x in c.get('/api/reports/trial-balance', headers=h).json()['rows']]
    r = c.post('/api/admin/restore', headers=B['h'], json=ba); ren = r.json().get('renamed', {})
    check("a backup from elsewhere that uses the same numbers and usernames restores beside the other owner's", r.status_code == 200 and ren.get('alice') == 'alice2' and ren.get('books') and set(ren) == {'alice', *STAFF}, r.text[:300])
    check('...without touching the other owner', belongings(A['uid']) == alice and c.get('/api/me', headers=A['h']).status_code == 200, differs(belongings(A['uid']), alice))
    with tx() as cur: hash_b = str(all_(cur, "SELECT * FROM app_user WHERE id=%s OR owner_id=%s ORDER BY id", A['uid'], A['uid'])); dup = one(cur, "SELECT count(DISTINCT code) n FROM company")['n']
    check('...nor their logins', [x.split("'password_hash': ")[1][:70] for x in hash_a.split("'id': ")[1:]] == [x.split("'password_hash': ")[1][:70] for x in hash_b.split("'id': ")[1:]] and dup == 2)
    cp = dict(A); cid = back_in(cp, 'alice2', 'Alpha Trading'); cp['cid'] = cid
    check('...the copy is complete: same books, same stock, its own numbers', cid != A['cid'] and tb(cp['h']) == tb(A['h']) and [x['total'] for x in rows(cp['h'])[:1]] == [x['total'] for x in rows(A['h'])[:1]], (tb(cp['h'])[:3], tb(A['h'])[:3]))
    docs = c.get('/api/documents?type=IV', headers=cp['h']).json(); d = c.get(f"/api/documents/{docs[-1]['id']}", headers=cp['h']).json()
    check('...its documents keep their lines and history', d['lines'] and d['history'] and docs[-1]['id'] not in (A['iv'], A['draft']), (len(d['lines']), d['history']))
    r = c.post('/api/documents', headers=cp['h'], json={'doc_type': 'IV', 'doc_date': str(TODAY), 'post': True, 'customer_id': d['customer_id'], 'lines': [{'item_id': d['lines'][0]['item_id'], 'qty': 1, 'unit_price': 3}]})
    check('...and new documents carry on from it', r.status_code == 200 and belongings(A['uid']) == alice, r.text)
    # delete and reset
    confirm(cp, 'alice2'); r = c.post('/api/company/delete', headers=cp['h'], json={'confirm_name': 'Alpha Trading'})
    check("deleting a company leaves another owner's company of the same name alone", r.status_code == 200 and belongings(A['uid']) == alice and [x['id'] for x in c.get('/api/start/companies').json()] == [A['cid']], r.text)
    r = c.post('/api/companies', headers=cp['h'], json={'name': 'Fresh Start Co'}); check('...its owner stays and sets up another, without a second login', r.status_code == 200 and len(c.get('/api/me', headers=cp['h']).json()['companies']) == 1, r.text)
    r = c.post('/api/admin/reset', headers=cp['h'], json={'confirm': 'RESET'})
    check('starting again deletes only their own companies and logins', r.status_code == 200 and belongings(A['uid']) == alice and c.get('/api/me', headers=A['h']).status_code == 200 and c.get('/api/setup/status').json()['first_run'] is False, r.text)
    with tx() as cur: check('...every one of them', one(cur, "SELECT count(*) n FROM app_user WHERE id<>%s AND owner_id IS DISTINCT FROM %s", A['uid'], A['uid'])['n'] == 0)
    r = c.post('/api/admin/reset', headers=A['h'], json={'confirm': 'RESET'})
    check('when the last owner starts again, the system is as new', r.status_code == 200 and c.get('/api/setup/status').json()['first_run'], r.text)
    # an older backup, from before owners were kept apart
    old = copy.deepcopy(ba); t = old['tables']
    for x in t['company'] + t['app_user']: x.pop('owner_id')
    t['app_user'].append({**next(u for u in t['app_user'] if u['username'] == 'alice'), 'id': 9999, 'username': 'partner'})
    r = c.post('/api/setup/restore', json=old); check('a backup from an older version opens on an empty system', r.status_code == 200, r.text[:300]); kit.enrol('alice')
    h = kit.sign_in(c, 'alice', PW); check('...with its first owner as the owner, and everyone else as their staff', len(c.get('/api/me', headers=h).json()['companies']) == 1
          and {u['username']: u['role'] for u in c.get('/api/users', headers=h).json()['users']}.items() >= {'alice': 'admin', 'partner': 'bookkeeper', 'ali': 'field_sales'}.items())


try:
    from db import tx, one, all_
    with tx() as cur: cur.execute(open(os.path.join(HERE, 'schema.sql')).read())
    import datetime, testkit as kit, main
    upgrade()
    c = kit.client(main.app); PW = 'violet kettle marching 9'; PW_KIT = kit.PW; TODAY = datetime.date.today(); STAFF2 = [x + '2' for x in STAFF]
    r = setup('Alpha Trading', 'alice'); assert r.status_code == 200, r.text
    def person(d, r, user, tag):
        kit.enrol(user); H = kit.sign_in(c, user, PW); d.update(uid=r['user']['id'], **fill(H, r['id'], tag)); confirm(d, user)
    A, B = {}, {}
    person(A, r.json(), 'alice', 'ALPHA'); created()
    with tx() as cur: b = one(cur, "SELECT co.id, co.owner_id FROM company co WHERE name='Beta Trading'")
    person(B, {'id': b['id'], 'user': {'id': b['owner_id']}}, 'bob', 'BETA')
    kit.set_passwords(*STAFF, *STAFF2); S = {u: kit.sign_in(c, u) for u in (*STAFF, *STAFF2)}
    import time
    for t in (apart, logins, deleting, backups): t0 = time.time(); t(); print(f'        ({t.__name__}: {time.time() - t0:.0f}s)')
finally:
    for n, ok, d in R: print(('  ok   ' if ok else '  FAIL ') + n + (f'\n         -> {d}' if d else ''))
    print(f'{sum(o for _, o, _ in R)}/{len(R)} passed, {sum(not o for _, o, _ in R)} failed')
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
