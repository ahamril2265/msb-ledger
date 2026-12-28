"""First-run checks on a scratch, completely empty database (created and dropped by this script).
Run:  python test_first_run.py"""
import os, re, subprocess, sys
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_first_run_check'
BASE = 'host=localhost port=5434 user=msb'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'{BASE} dbname={DB}'
try:
    from db import tx
    with tx() as cur: cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    import testkit as kit, main
    c = kit.client(main.app)
    R = []
    def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:300]))
    body = {'name': 'Kedai Contoh Sdn Bhd', 'chart_method': 'industry', 'industry': 'retail', 'owner_username': 'Boss', 'owner_full_name': 'Hajah Boss',
            'owner_password': 'Str0ng-lorry-pass', 'staff_logins': True, 'first_period': '2026-12-01'}
    check('empty system reports first run', c.get('/api/setup/status').json() == {'first_run': True, 'code_needed': True})
    # ---- setup code: nobody can take over an empty system without it ----
    first3 = [('/api/setup/first', body), ('/api/setup/restore', {'x': 1}), ('/api/setup/sample', {}), ('/api/setup/unlock', {})]
    for bad, why in ((None, 'no code'), ('test-setup-code-012345678X', 'wrong code')):
        rs = [c.post(p, json=j, headers={'X-Setup-Code': bad or ''}) for p, j in first3]
        check(f'every first-run endpoint refuses {why}', [x.status_code for x in rs] == [403] * 4, [x.text for x in rs])
    check('nothing was created', c.get('/api/setup/status').json()['first_run'])
    for i in range(12): r = c.post('/api/setup/unlock', headers={'X-Setup-Code': f'guess-{i}'})
    check('guessing the code is limited, even with the right one afterwards', r.status_code == 429 and c.post('/api/setup/unlock').status_code == 429)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    check('the right code opens setup', c.post('/api/setup/unlock').status_code == 200)
    saved, main.SETUP_CODE = main.SETUP_CODE, ''
    r = c.post('/api/setup/unlock'); check('a server without MSB_SETUP_CODE stays locked and says how to fix it', r.status_code == 403 and 'MSB_SETUP_CODE' in r.json()['detail'], r.text)
    from starlette.testclient import TestClient
    pc = TestClient(main.app, client=('127.0.0.1', 5000), headers={'X-Client': 'test'})
    check('on your own PC no code is needed', pc.get('/api/setup/status').json() == {'first_run': True, 'code_needed': False} and pc.post('/api/setup/unlock').status_code == 200)
    check('...but a proxied visitor is not "your own PC"', pc.post('/api/setup/unlock', headers={'X-Forwarded-For': '203.0.113.9'}).status_code == 403)
    os.environ['VERCEL'] = '1'; check('...nor is anything on Vercel', pc.post('/api/setup/unlock').status_code == 403); del os.environ['VERCEL']
    main.SETUP_CODE = 'short'; check('a short code is not accepted as protection', c.post('/api/setup/unlock', headers={'X-Setup-Code': 'short'}).status_code == 403)
    main.SETUP_CODE = saved
    check('setup options open without signing in on a first run', c.get('/api/setup/options').status_code == 200)
    check('nobody can sign in yet', c.post('/api/login', json={'username': 'owner', 'password': kit.PW}).status_code == 401)
    for patch, why in [({'owner_username': 'a b'}, 'username with a space'), ({'owner_username': 'ab'}, 'username too short'),
                       ({'owner_password': 'short'}, 'password under 12'), ({'owner_password': 'boss'.ljust(8, 'x'), 'owner_username': 'bossxxxx'}, 'password = username'),
                       ({'owner_username': 'till1'}, 'username taken by a sample staff login'), ({'name': ''}, 'no company name'),
                       ({'accounting_method': 'cash'}, 'cash accounting')]:
        r = c.post('/api/setup/first', json={**body, **patch})
        check(f'refused: {why}', r.status_code == 400, r.text)
    check('nothing created by refused attempts', c.get('/api/setup/status').json()['first_run'])
    r = c.post('/api/setup/first', json=body)
    check('first run creates the company and the owner', r.status_code == 200 and kit.token(r) and r.json()['user']['role'] == 'admin', r.text)
    check('username stored in lower case', r.json()['user']['username'] == 'boss')
    H = kit.bearer(kit.token(r))
    made = r.json()['staff']; pws = [x['password'] for x in made]
    check('each staff login gets its own random password, shown once', len(made) == 6 and len(set(pws)) == 6 and all(len(p) == 14 for p in pws) and not {'demo123'} & set(pws), made)
    check('...and each one works on its page', all(c.post('/api/login', json={'username': x['username'], 'password': x['password'], 'portal': x['page'][1:]}).status_code == 200 for x in made))
    kit.set_passwords(*[x['username'] for x in made])
    check('until two-step sign-in is on, the owner can do nothing else', c.get('/api/users', headers=H).status_code == 403 and c.get('/api/me', headers=H).json()['mfa']['setup_needed'])
    kit.enrol('boss'); H = kit.sign_in(c, 'boss', 'Str0ng-lorry-pass')
    with tx() as cur: cur.execute("UPDATE app_user SET password_hash=%s WHERE username='books'", (kit.hash_of('demo123'),))
    r0 = c.post('/api/login', json={'username': 'books', 'password': 'demo123'})
    check('a login still on the old sample password is refused and told why', r0.status_code == 401 and 'old sample password' in r0.json()['detail'], r0.text)
    kit.set_passwords('books')
    me = c.get('/api/me', headers=H).json()
    check('the returned token signs the owner straight in', me['user']['full_name'] == 'Hajah Boss' and [x['name'] for x in me['companies']] == ['Kedai Contoh Sdn Bhd'])
    check('till sells for the new company', me['pos_company_id'] == me['companies'][0]['id'])
    check('no longer a first run', c.get('/api/setup/status').json() == {'first_run': False})
    check('second first-run attempt refused', c.post('/api/setup/first', json={**body, 'name': 'Takeover Sdn Bhd', 'owner_username': 'intruder'}).status_code == 409)
    check('wizard choices open without signing in (the owner signs in at the end)', c.get('/api/setup/options').status_code == 200)
    lst = c.get('/api/start/companies').json()
    check('start screen lists company names before sign-in, nothing more', [x['name'] for x in lst] == ['Kedai Contoh Sdn Bhd'] and set(lst[0]) == {'id', 'code', 'name'}, lst)
    nb = {'name': 'Cawangan Dua Sdn Bhd', 'chart_method': 'industry', 'industry': 'service'}
    check('create from the start screen: wrong owner password refused', c.post('/api/start/create', json={**nb, 'owner_username': 'boss', 'owner_password': 'nope-nope'}).status_code == 401)
    check('create from the start screen: non-owner refused', c.post('/api/start/create', json={**nb, 'owner_username': 'books', 'owner_password': kit.PW}).status_code == 403)
    check('nothing created by refused attempts', len(c.get('/api/start/companies').json()) == 1)
    r = c.post('/api/start/create', json={**nb, 'owner_username': 'BOSS', 'owner_password': 'Str0ng-lorry-pass', 'owner_code': kit.code('boss')})
    check('owner signs in at the end and the company is created', r.status_code == 200 and kit.token(r) and r.json()['user']['username'] == 'boss', r.text)
    check('...and it appears on the start screen list', 'Cawangan Dua Sdn Bhd' in [x['name'] for x in c.get('/api/start/companies').json()])
    check('bad company details refused even with the right owner', c.post('/api/start/create', json={'name': '', 'owner_username': 'boss', 'owner_password': 'Str0ng-lorry-pass', 'owner_code': kit.code('boss')}).status_code == 400)
    check('owner signs in with the chosen password', c.post('/api/login', json={'username': 'BOSS', 'password': 'Str0ng-lorry-pass', 'portal': 'admin'}).status_code == 200)
    check('wrong password refused', c.post('/api/login', json={'username': 'boss', 'password': kit.PW}).status_code == 401)
    check('sample staff logins work on their pages', all(c.post('/api/login', json={'username': u, 'password': kit.PW, 'portal': p}).status_code == 200
                                                       for u, p in [('books', 'admin'), ('ali', 'sales'), ('till1', 'pos')]))
    check('owner can set up a second company', c.post('/api/companies', headers=H, json={'name': 'Second Co', 'chart_method': 'copy', 'copy_from': me['companies'][0]['id']}).status_code == 200)
    # ---- employee logins ----
    hb = kit.sign_in(c, 'books', kit.PW)
    check('only the owner sees the logins list', c.get('/api/users', headers=H).status_code == 200 and c.get('/api/users', headers=hb).status_code == 403)
    r = c.post('/api/users', headers=H, json={'username': 'Aminah', 'full_name': 'Aminah (Cashier)', 'role': 'cashier'}); kit.set_passwords('aminah')
    check('owner creates a cashier login', r.status_code == 200, r.text); aid = r.json()['id']
    check('new cashier signs in at the till', c.post('/api/login', json={'username': 'aminah', 'password': kit.PW, 'portal': 'pos'}).status_code == 200)
    check('...but not at the office', c.post('/api/login', json={'username': 'aminah', 'password': kit.PW, 'portal': 'admin'}).status_code == 403)
    for ubody, why in [({'username': 'aminah', 'full_name': 'X', 'role': 'sales'}, 'duplicate username'),
                      ({'username': 'x y', 'full_name': 'X', 'role': 'sales'}, 'space in username'),
                      ({'username': 'newone', 'full_name': 'X', 'role': 'king'}, 'unknown role'),
                      ({'username': 'newone', 'full_name': ' ', 'role': 'sales'}, 'no name')]:
        check(f'login refused: {why}', c.post('/api/users', headers=H, json=ubody).status_code == 400)
    check('bookkeeper cannot create logins', c.post('/api/users', headers=hb, json={'username': 'sneaky', 'full_name': 'S', 'role': 'admin'}).status_code == 403)
    r = c.put(f'/api/users/{aid}', headers=H, json={'full_name': 'Aminah', 'role': 'sales', 'active': True, 'reset_password': True}); kit.set_passwords('aminah')
    check('owner changes role and resets password', r.status_code == 200 and c.post('/api/login', json={'username': 'aminah', 'password': kit.PW, 'portal': 'admin'}).status_code == 200, r.text)
    ta = kit.token(c.post('/api/login', json={'username': 'aminah', 'password': kit.PW}))
    c.put(f'/api/users/{aid}', headers=H, json={'full_name': 'Aminah', 'role': 'sales', 'active': False})
    check('switched-off login cannot sign in', c.post('/api/login', json={'username': 'aminah', 'password': kit.PW}).status_code == 401)
    check('...and an open session stops working', c.get('/api/me', headers=kit.bearer(ta)).status_code == 401)
    oid = me['user']['id']
    check("owner can't demote or switch off themselves", c.put(f'/api/users/{oid}', headers=H, json={'full_name': 'B', 'role': 'sales', 'active': True}).status_code == 400
          and c.put(f'/api/users/{oid}', headers=H, json={'full_name': 'B', 'role': 'admin', 'active': False}).status_code == 400)
    r2 = kit.add_login(c, H, 'partner', 'admin', 'Partner')
    kit.enrol('partner'); hp = kit.sign_in(c, 'partner', kit.PW)
    check('second owner can switch off the first owner', c.put(f'/api/users/{oid}', headers=hp, json={'full_name': 'Hajah Boss', 'role': 'admin', 'active': False}).status_code == 200)
    check('...but not leave no active owner at all', c.put(f"/api/users/{r2.json()['id']}", headers=hp, json={'full_name': 'Partner', 'role': 'admin', 'active': False}).status_code == 400)
    c.put(f'/api/users/{oid}', headers=hp, json={'full_name': 'Hajah Boss', 'role': 'admin', 'active': True})
    check("switching a login back on does not revive its old session", c.get('/api/me', headers=H).status_code == 401)
    H = kit.sign_in(c, 'boss', 'Str0ng-lorry-pass')
    # ---- own password ----
    check('change own password needs the current one', c.put('/api/me/password', headers=hb, json={'current': 'wrong', 'new': 'Green-new-lorry-1'}).status_code == 400)
    check('change own password', c.put('/api/me/password', headers=hb, json={'current': kit.PW, 'new': 'Green-new-lorry-1'}).status_code == 200
          and c.post('/api/login', json={'username': 'books', 'password': 'Green-new-lorry-1'}).status_code == 200)
    hb = kit.sign_in(c, 'books', 'Green-new-lorry-1')   # old session ended by the change
    # ---- backup, restore, reset ----
    hc = {**H, 'X-Company': str(me['companies'][0]['id'])}
    cust = c.post('/api/customers', headers=hc, json={'code': 'C1', 'name': 'Backup Customer'}).json()['id']
    acc4000 = next(a['id'] for a in c.get('/api/accounts', headers=hc).json() if a['code'] == '4000')
    inv = c.post('/api/documents', headers=hc, json={'doc_type': 'IV', 'customer_id': cust, 'doc_date': '2026-12-16', 'post': True,
                                                     'lines': [{'account_id': acc4000, 'description': 'Fee', 'qty': 1, 'unit_price': 250}]})
    check('an invoice to back up', inv.status_code == 200, inv.text)
    check('only the owner can download a backup', c.get('/api/admin/backup', headers=hb).status_code == 403)
    b = c.get('/api/admin/backup', headers=H)
    bk = b.json()
    check('backup downloads as a JSON file', b.status_code == 200 and 'attachment' in b.headers.get('content-disposition', '') and bk['format'] == 'msb-ledger-backup')
    check('backup summary', bk['summary']['documents'] >= 1 and 'Kedai Contoh Sdn Bhd' in bk['summary']['companies'], bk['summary'])
    before = {t: len(rows) for t, rows in bk['tables'].items()}      # what the backup holds
    c.post('/api/customers', headers=hc, json={'code': 'C2', 'name': 'Made After Backup'})
    check('restore refuses a file that is not a backup', c.post('/api/admin/restore', headers=H, json={'hello': 1}).status_code == 400)
    check('only the owner can restore', c.post('/api/admin/restore', headers=hb, json=bk).status_code == 403)
    r = c.post('/api/admin/restore', headers=H, json=bk)
    check('restore succeeds', r.status_code == 200, r.text[:300])
    with tx() as cur:
        after = {t: cur.execute(f'SELECT count(*) n FROM "{t}"').fetchone()['n'] for t in bk['tables']}
        later = cur.execute("SELECT count(*) n FROM customer WHERE code='C2'").fetchone()['n']
    check('every table has exactly the backed-up rows', before == after, {t: (before[t], after[t]) for t in before if before[t] != after[t]})
    check('things made after the backup are gone', later == 0)
    H2 = kit.sign_in(c, 'boss', 'Str0ng-lorry-pass')
    hc2 = {**H2, 'X-Company': str(me['companies'][0]['id'])}
    check('restored invoice still there and books balance', any(d['doc_no'] == inv.json()['doc_no'] for d in c.get('/api/documents?type=IV', headers=hc2).json())
          and (lambda tb: abs(float(tb['total_debit']) - float(tb['total_credit'])) < 0.005)(c.get('/api/reports/trial-balance', headers=hc2).json()))
    nc = c.post('/api/customers', headers=hc2, json={'code': 'C3', 'name': 'After Restore'})
    check('new records after a restore get fresh ids', nc.status_code == 200, nc.text)
    check('reset needs the word RESET', c.post('/api/admin/reset', headers=H2, json={'confirm': 'reset'}).status_code == 400)
    check('only the owner can reset', c.post('/api/admin/reset', headers=hb, json={'confirm': 'RESET'}).status_code in (401, 403))
    check('reset wipes everything', c.post('/api/admin/reset', headers=H2, json={'confirm': 'RESET'}).status_code == 200
          and c.get('/api/setup/status').json()['first_run'])
    check('after a reset nobody is signed in', c.get('/api/me', headers=H2).status_code == 401)
    r = c.post('/api/setup/first', json=body)
    check('first-time setup works again after a reset', r.status_code == 200, r.text)
    kit.enrol('boss'); H = kit.sign_in(c, 'boss', 'Str0ng-lorry-pass')
    r = c.post('/api/admin/restore', headers=H, json=bk)
    check('a backup restores onto a freshly set-up system', r.status_code == 200 and c.post('/api/login', json={'username': 'books', 'password': 'Green-new-lorry-1'}).status_code == 200, r.text[:200])
    # ---- start screen: sample company and opening a backup without signing in ----
    with tx() as cur: cur.execute("TRUNCATE app_user, company, account, audit_log RESTART IDENTITY CASCADE")
    check('start screen tests begin from an empty system', c.get('/api/setup/status').json()['first_run'])
    import time; t0 = time.time()
    r = c.post('/api/setup/sample')
    check('explore a sample company loads it', r.status_code == 200 and r.json()['summary']['companies'] == ['Rockwin Sdn Bhd', 'Mustawa Sdn Bhd'], r.text[:200])
    lg = {x['username']: x for x in r.json()['logins']}
    check('sample logins: random passwords, returned once, and they work', len(lg) == 7 and len({x['password'] for x in lg.values()}) == 7
          and all(c.post('/api/login', json={'username': u, 'password': x['password']}).status_code == 200 for u, x in lg.items()), r.text[:200])
    kit.set_passwords(); kit.enrol('owner')
    print(f'        (sample loaded in {time.time() - t0:.1f}s)')
    hs = kit.sign_in(c, 'owner', kit.PW)
    m = c.get('/api/me', headers=hs).json()
    tb = c.get('/api/reports/trial-balance', headers={**hs, 'X-Company': str(m['companies'][0]['id'])}).json()
    check('sample signs in as owner and its books balance', abs(float(tb['total_debit']) - float(tb['total_credit'])) < 0.005)
    check('sample cannot be loaded over a set-up system', c.post('/api/setup/sample').status_code == 409)
    # ---- delete a company ----
    ids = {x['name']: x['id'] for x in m['companies']}
    hm = {**hs, 'X-Company': str(ids['Mustawa Sdn Bhd'])}; hr = {**hs, 'X-Company': str(ids['Rockwin Sdn Bhd'])}
    hbk = {**kit.sign_in(c, 'books', kit.PW), 'X-Company': str(ids['Mustawa Sdn Bhd'])}
    tb_r = c.get('/api/reports/trial-balance', headers=hr).json()
    check('only the owner can delete a company', c.post('/api/company/delete', headers=hbk, json={'confirm_name': 'Mustawa Sdn Bhd'}).status_code == 403)
    check('delete needs the exact company name', c.post('/api/company/delete', headers=hm, json={'confirm_name': 'Mustawa'}).status_code == 400)
    r = c.post('/api/company/delete', headers=hm, json={'confirm_name': 'mustawa sdn bhd'})
    check('owner deletes a company', r.status_code == 200 and r.json()['deleted'] == 'Mustawa Sdn Bhd' and r.json()['documents'] > 0, r.text)
    with tx() as cur:
        left = {t: cur.execute(f'SELECT count(*) n FROM "{t}" WHERE company_id=%s', (ids['Mustawa Sdn Bhd'],)).fetchone()['n']
                for t in ('account', 'customer', 'supplier', 'item', 'document', 'gl_entry', 'stock_move', 'allocation', 'order_request', 'pos_shift', 'pos_paytype')}
        orphans = cur.execute("SELECT (SELECT count(*) FROM document_line WHERE document_id NOT IN (SELECT id FROM document)) + (SELECT count(*) FROM item_uom WHERE item_id NOT IN (SELECT id FROM item)) n").fetchone()['n']
    check('none of its data is left behind', not any(left.values()) and orphans == 0, (left, orphans))
    check('it is gone from the start screen', [x['name'] for x in c.get('/api/start/companies').json()] == ['Rockwin Sdn Bhd'])
    check('the other company is untouched', c.get('/api/reports/trial-balance', headers=hr).json() == tb_r)
    check('logins are kept', c.post('/api/login', json={'username': 'books', 'password': kit.PW}).status_code == 200)
    check('the deleted company can no longer be opened', c.get('/api/customers', headers=hm).status_code == 400)
    r = c.post('/api/company/delete', headers=hr, json={'confirm_name': 'Rockwin Sdn Bhd'})
    check('the last company can be deleted too', r.status_code == 200 and c.get('/api/start/companies').json() == [] and c.get('/api/setup/status').json() == {'first_run': False})
    lone = kit.sign_in(c, 'owner'); m = c.get('/api/me', headers=lone).json()
    check('with no company left the owner can still sign in', m['user']['role'] == 'admin' and m['companies'] == [], m)
    r = c.post('/api/companies', headers=lone, json={**nb, 'name': 'Started Again Sdn Bhd', 'code': 'AGAIN'})
    check('...and set up a new first company, without signing in again', r.status_code == 200 and [x['name'] for x in c.get('/api/start/companies').json()] == ['Started Again Sdn Bhd'], r.text[:300])
    check('a backup cannot be opened without signing in once set up', c.post('/api/setup/restore', json=bk).status_code == 409)
    with tx() as cur: cur.execute("TRUNCATE app_user, company, account, audit_log RESTART IDENTITY CASCADE")
    check('open an existing company: junk refused', c.post('/api/setup/restore', json={'x': 1}).status_code == 400)
    r = c.post('/api/setup/restore', json=bk)
    check('open an existing company from a backup file', r.status_code == 200 and c.post('/api/login', json={'username': 'boss', 'password': 'Str0ng-lorry-pass'}).status_code == 200, r.text[:200])
    with tx() as cur: cur.execute("TRUNCATE app_user, company, account, audit_log RESTART IDENTITY CASCADE")
    # without sample staff
    with tx() as cur: cur.execute("TRUNCATE app_user, company, account, audit_log RESTART IDENTITY CASCADE")
    r = c.post('/api/setup/first', json={**body, 'staff_logins': False})
    check('without sample staff only the owner login exists', r.status_code == 200 and c.post('/api/login', json={'username': 'books', 'password': kit.PW}).status_code == 401, r.text)
    kit.enrol('boss')
    # ---- security fixes ----
    H = kit.sign_in(c, 'boss', 'Str0ng-lorry-pass')
    cid0 = str(c.get('/api/me', headers=H).json()['companies'][0]['id'])
    for u, role in (('cash2', 'cashier'), ('field2', 'field_sales'), ('count2', 'sales'), ('book2', 'bookkeeper')):
        kit.add_login(c, H, u, role)
    tk = lambda u, pw=kit.PW: kit.token(c.post('/api/login', json={'username': u, 'password': pw}))
    hh = lambda t: {**kit.bearer(t), 'X-Company': cid0}
    check('cashier cannot read the chart of accounts', c.get('/api/accounts', headers=hh(tk('cash2'))).status_code == 403)
    check('field salesperson cannot read the chart of accounts', c.get('/api/accounts', headers=hh(tk('field2'))).status_code == 403)
    a_cnt = c.get('/api/accounts', headers=hh(tk('count2'))).json(); a_bk = c.get('/api/accounts', headers=hh(tk('book2'))).json()
    check('counter sales gets account names but no balances', len(a_cnt) > 0 and all('balance' not in a for a in a_cnt))
    check('bookkeeper still sees balances', all('balance' in a for a in a_bk))
    # failed sign-in limit
    codes = [c.post('/api/login', json={'username': 'count2', 'password': f'guess-{i}'}).status_code for i in range(5)]
    r = c.post('/api/login', json={'username': 'count2', 'password': kit.PW})
    check('after 5 wrong passwords that login must wait, even with the right one', codes == [401] * 5 and r.status_code == 429 and 'second' in r.json()['detail'], (codes, r.text))
    check('other logins are not affected', c.post('/api/login', json={'username': 'book2', 'password': kit.PW}).status_code == 200)
    with tx() as cur: cur.execute("UPDATE login_attempt SET at = at - interval '31 seconds' WHERE username='count2'")
    check('the wait is over after 30 seconds', c.post('/api/login', json={'username': 'count2', 'password': kit.PW}).status_code == 200)
    for i in range(3): c.post('/api/login', json={'username': 'count2', 'password': f'again-{i}'})
    check('a successful sign-in resets the count (3 new misses do not lock)', c.post('/api/login', json={'username': 'count2', 'password': kit.PW}).status_code == 200)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    for i in range(30): c.post('/api/login', json={'username': f'nobody{i}', 'password': 'x'})
    check('30 misses from one address block that address for every login', c.post('/api/login', json={'username': 'book2', 'password': kit.PW}).status_code == 429)
    check('owner sign-in on the start screen is limited too', c.post('/api/start/create', json={'name': 'Z Co', 'owner_username': 'boss', 'owner_password': 'Str0ng-lorry-pass', 'owner_code': kit.code('boss')}).status_code == 429)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    # sessions end when a password changes
    t1, t2 = tk('book2'), tk('book2')
    r = c.put('/api/me/password', headers=hh(t1), json={'current': kit.PW, 'new': 'Book-newer-lorry'})
    check('changing my password keeps this session (new token)', r.status_code == 200 and c.get('/api/me', headers=hh(kit.token(r))).status_code == 200, r.text)
    check('...and ends my other session', c.get('/api/me', headers=hh(t2)).status_code == 401)
    check('...and the old token of this session too', c.get('/api/me', headers=hh(t1)).status_code == 401)
    tc = tk('cash2'); uid = next(u['id'] for u in c.get('/api/users', headers=H).json()['users'] if u['username'] == 'cash2')
    c.put(f'/api/users/{uid}', headers=H, json={'full_name': 'cash2', 'role': 'cashier', 'active': True, 'reset_password': True})
    check('owner resetting a password signs that person out', c.get('/api/me', headers=hh(tc)).status_code == 401)
    tc = tk('cash2', 'Reset-by-owner1')
    c.put(f'/api/users/{uid}', headers=H, json={'full_name': 'cash2', 'role': 'sales', 'active': True})
    check('changing someone\'s role signs them out', c.get('/api/me', headers=hh(tc)).status_code == 401)
    me_id = c.get('/api/me', headers=H).json()['user']['id']
    check("owner can't reset their own password from the logins list", c.put(f'/api/users/{me_id}', headers=H, json={'full_name': 'Hajah Boss', 'role': 'admin', 'active': True, 'reset_password': True}).status_code == 400)
    check('wrong current password is counted against the limit too', all(c.put('/api/me/password', headers=H, json={'current': f'no{i}', 'new': 'Whatever-lorry-123'}).status_code == 400 for i in range(5))
          and c.put('/api/me/password', headers=H, json={'current': 'Str0ng-lorry-pass', 'new': 'Whatever-lorry-123'}).status_code == 429)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    # headers
    for path in ('/admin', '/api/setup/status'):
        hd = c.get(path).headers
        check(f'protection headers on {path}', "frame-ancestors 'none'" in hd.get('content-security-policy', '') and hd.get('x-frame-options') == 'DENY'
              and hd.get('x-content-type-options') == 'nosniff' and hd.get('referrer-policy'), dict(hd))
    check('API answers are never cached', c.get('/api/setup/status').headers.get('cache-control') == 'no-store')
    page = c.get('/admin'); built = re.findall(r'/assets/[^"]+', page.text); cc = lambda r: r.headers.get('cache-control', '')
    check('the page itself is never cached, so it always names the current scripts', 'no-store' in cc(page) and len(built) >= 2, cc(page))
    rs = [c.get(u) for u in built]
    check('scripts and styles may be kept by browsers and by Vercel', all(r.status_code == 200 and {'public', 'immutable', 's-maxage=31536000', 'max-age=31536000'} <= set(cc(r).split(', ')) for r in rs), [cc(r) for r in rs])
    check('...they set no cookie, which would stop that', not any('set-cookie' in r.headers for r in rs))
    check('...they have a fingerprint in their name', all(re.search(r'-[\w-]{8}\.(js|css)$', u) for u in built), built)
    r = c.get(built[0], headers={'If-None-Match': rs[0].headers['etag']}); check('...an unchanged one is not sent again', r.status_code == 304 and 'immutable' in cc(r), (r.status_code, cc(r)))
    r = c.get('/assets/index-GONE1234.js'); check('...a missing one is not remembered as missing', r.status_code == 404 and cc(r) == 'no-store', (r.status_code, cc(r)))
    passed = sum(1 for _, ok, _ in R if ok)
    for n, ok, d in R: print(f"  {'PASS' if ok else 'FAIL'}  {n}" + (f"\n        -> {d}" if not ok else ''))
    print(f'\n{passed}/{len(R)} passed, {len(R) - passed} failed')
finally:
    import db; db  # noqa
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
