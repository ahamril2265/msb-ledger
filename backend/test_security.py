"""Security checks on a scratch database (created and dropped here): sessions, requests from other sites, roles.
Run:  python test_security.py"""
import os, subprocess, sys
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_security_check'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'host=localhost port=5434 user=msb dbname={DB}'
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:300]))


def sessions():
    """H3 + M2: sessions live in the database, travel in cookies scripts can't read, and really end."""
    r = c.post('/api/login', json={'username': 'books', 'password': kit.PW, 'portal': 'admin'})
    ck = r.headers['set-cookie']
    check('sign-in sets an HttpOnly, SameSite=Strict cookie', 'httponly' in ck.lower() and 'samesite=strict' in ck.lower(), ck.split('=')[0])
    check('the page itself never receives the session id', kit.token(r).split('=')[1] not in r.text and 'token' not in r.json())
    s = main.app and c.post('/api/login', json={'username': 'books', 'password': kit.PW}, headers={'X-Forwarded-Proto': 'https'}).headers['set-cookie']
    check('on https the cookie is Secure and locked to this host', s.startswith('__Host-msb_admin=') and 'secure' in s.lower() and 'domain' not in s.lower())
    a, b = kit.sign_in(c, 'books'), kit.sign_in(c, 'books')
    check('every sign-in gets a new session id', a['Cookie'] != b['Cookie'])
    with tx() as cur: stored = [x['id'] for x in all_(cur, "SELECT id FROM user_session")]
    check('the database holds only a hash of the id', stored and not any(a['Cookie'].split('=')[1] in x for x in stored))
    r = c.post('/api/logout', headers=a)
    check('signing out ends the session on the server', r.status_code == 200 and c.get('/api/me', headers=a).status_code == 401)
    check('...and only that one', c.get('/api/me', headers=b).status_code == 200)
    t = kit.sign_in(c, 'till1', portal='pos')
    check('till and office sign-ins are separate', t['X-Portal'] == 'pos' and c.get('/api/me', headers={**t, 'X-Portal': 'admin'}).status_code == 401)
    with tx() as cur: cur.execute("UPDATE user_session SET expires_at = now() - interval '1 second' WHERE id=%s", (main._sid(b['Cookie'].split('=')[1]),))
    check('an expired session is refused', c.get('/api/me', headers=b).status_code == 401)
    # switched off, then on again
    st = kit.sign_in(c, 'store'); uid = c.get('/api/me', headers=st).json()['user']['id']
    put = lambda active: c.put(f'/api/users/{uid}', headers=O, json={'full_name': 'Store', 'role': 'store', 'active': active}).status_code
    put(False); off = c.get('/api/me', headers=st).status_code; put(True)
    check('a switched-off login loses access at once', off == 401)
    check('...and the old session stays dead when it is switched back on', c.get('/api/me', headers=st).status_code == 401)
    st = kit.sign_in(c, 'store'); c.put(f'/api/users/{uid}', headers=O, json={'full_name': 'Store', 'role': 'cashier', 'active': True})
    check('a changed role ends open sessions', c.get('/api/me', headers=st).status_code == 401)
    c.put(f'/api/users/{uid}', headers=O, json={'full_name': 'Store', 'role': 'store', 'active': True})


def other_sites():
    h = kit.sign_in(c, 'books')
    j = {'confirm': 'x'}
    check('a change without our own header is refused', c.post('/api/logout', headers={**h, 'X-Client': ''}).status_code == 403)
    check('a change sent from another site is refused', c.post('/api/logout', headers={**h, 'Origin': 'https://evil.example'}).status_code == 403)
    check('...for signing in too', c.post('/api/login', json={'username': 'books', 'password': kit.PW}, headers={'Origin': 'https://evil.example'}).status_code == 403)
    check('the victim is still signed in', c.get('/api/me', headers=h).status_code == 200)
    check('our own pages work', c.post('/api/logout', headers={**h, 'Origin': 'http://testserver'}).status_code == 200)


PUBLIC = {('get', '/api/setup/status'), ('get', '/api/setup/options'), ('get', '/api/start/companies'), ('post', '/api/start/create'), ('post', '/api/login'),
          ('post', '/api/logout'), ('post', '/api/setup/unlock'), ('post', '/api/setup/first'), ('post', '/api/setup/restore'), ('post', '/api/setup/sample')}


def everything_needs_a_sign_in():
    import re
    routes = [(m, p) for p, ms in main.app.openapi()['paths'].items() if p.startswith('/api/') for m in ms]
    check('there are routes to check', len(routes) > 60, len(routes))
    open_ = {(m, p) for m, p in routes if (m, p) not in PUBLIC and
             c.request(m, re.sub(r'\{[^}]+\}', '1', p), json={} if m != 'get' else None).status_code != 401}
    check('every route outside the short public list refuses a visitor who is not signed in', not open_, open_)
    check('no sign-up route exists', not [p for _, p in routes if re.search('sign-?up|register', p)])


def company_money():
    """H4: the dashboard shows the bank balance, debts and profit of every company."""
    for u in ('till1', 'ali', 'store', 'counter'):
        h = kit.sign_in(c, u); cid = str(c.get('/api/me', headers=h).json()['companies'][0]['id'])
        rs = [c.get('/api/reports/dashboard' + q, headers={**h, 'X-Company': cid}).status_code for q in ('', '?company=ALL')]
        check(f'{u} cannot read the dashboard, for one company or all', rs == [403, 403], rs)
        rs = {n: c.get('/api/reports/' + n, headers={**h, 'X-Company': cid}).status_code for n in ('trial-balance', 'profit-loss', 'balance-sheet', 'ageing', 'something-new')}
        check(f'{u} cannot read the accounts either, nor any report added later without a rule', set(rs.values()) == {403}, rs)
    for u in ('owner', 'books'):
        d = c.get('/api/reports/dashboard?company=ALL', headers=O if u == 'owner' else kit.sign_in(c, u))
        check(f'{u} still gets the full dashboard', d.status_code == 200 and {'cash_bank', 'gross_profit', 'stock_value'} <= set(d.json()), d.text[:200])


def each_role_sees_its_own():
    """M5 + M8: records other roles have no business reading, and no public API documentation."""
    hd = {u: kit.sign_in(c, u) for u in ('till1', 'ali', 'siti', 'store', 'counter', 'books')}
    with tx() as cur:
        co = one(cur, "SELECT id FROM company ORDER BY id LIMIT 1")['id']; cust = one(cur, "SELECT id FROM customer WHERE company_id=%s LIMIT 1", co)['id']
        supp = one(cur, "SELECT id FROM supplier WHERE company_id=%s LIMIT 1", co)['id']; it = one(cur, "SELECT id FROM item WHERE company_id=%s LIMIT 1", co)['id']
    get = lambda u, p: c.get(p, headers={**hd[u], 'X-Company': str(co)})
    r = c.post('/api/requests', headers={**hd['ali'], 'X-Company': str(co)}, json={'customer_id': cust, 'lines': [{'item_id': it, 'qty': 1, 'unit_price': 1}]})
    rid = r.json()['id']
    table = {f'/api/customers/{cust}': {'counter', 'books'}, f'/api/open-items?party=customer&party_id={cust}': {'counter', 'books'},
             f'/api/open-items?party=supplier&party_id={supp}': {'books'}, f'/api/requests/{rid}': {'ali', 'counter', 'books'}}
    for path, allowed in table.items():
        rs = {u: get(u, path).status_code for u in hd}
        check(f"{path.split('?')[0].rsplit('/', 1)[0] if path[-1].isdigit() and '?' not in path else path.split('&')[0]}: only {', '.join(sorted(allowed))}", {u for u, s in rs.items() if s == 200} == allowed and set(rs.values()) <= {200, 403}, rs)
    s, b = get('counter', '/api/reports/sales-by-item').json(), get('books', '/api/reports/sales-by-item').json()
    check('counter sales get sales by item without cost or profit; the bookkeeper sees both', s and not {'cost', 'profit'} & set(s[0]) and {'cost', 'profit'} <= set(b[0]))
    rs = [c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json', '/api/nothing-here')]
    check('no public API documentation, and unknown API addresses say 404', rs == [404] * 4, rs)


def two_step():
    """H5: codes from an authenticator app, recovery codes, and asking again before whole-system actions."""
    import mfa, time
    from concurrent.futures import ThreadPoolExecutor
    k = b'12345678901234567890'
    check('codes match the RFC 6238 test values', [mfa.code_at(k, t // 30, 8) for t in (59, 1111111109, 1234567890, 20000000000)] == ['94287082', '07081804', '89005924', '65353130'])
    con = lambda: c.post('/api/me/confirm', headers=O, json={'password': kit.PW, 'code': kit.code('owner')})
    con()
    r = c.post('/api/users', headers=O, json={'username': 'second', 'full_name': 'Second Owner', 'role': 'admin', 'password': kit.PW})
    check('a second owner login is made', r.status_code == 200, r.text)
    # an owner without it can do nothing but set it up
    r = c.post('/api/login', json={'username': 'second', 'password': kit.PW}); h = kit.bearer(kit.token(r))
    m = c.get('/api/me', headers=h).json()
    check('a new owner is told to set it up and sees no business data', m['mfa']['setup_needed'] and not m['companies'] and not m['permissions'], m)
    rs = {x: c.get(x, headers=h).status_code for x in ('/api/users', '/api/reports/dashboard', '/api/customers', '/api/admin/backup')}
    check('...and every other request is refused', set(rs.values()) == {403}, rs)
    r = c.post('/api/start/create', json={'name': 'No Code Co', 'owner_username': 'second', 'owner_password': kit.PW})
    check('...including creating a company from the start screen', r.status_code == 403, r.text)
    st = c.post('/api/me/mfa/start', headers=h, json={}); sec = st.json()
    import base64; key = base64.b32decode(sec['secret']); now = lambda: int(time.time() // 30)
    check('setup gives a key and a QR code', st.status_code == 200 and len(key) == 20 and sec['qr']['size'] > 20)
    wrong = lambda: next(x for x in ('000000', '111111', '222222', '333333') if x not in [mfa.code_at(key, now() + d) for d in (-2, -1, 0, 1, 2)])
    check('a wrong first code does not turn it on', c.post('/api/me/mfa/enable', headers=h, json={'code': wrong()}).status_code == 400 and c.get('/api/me', headers=h).json()['mfa']['setup_needed'])
    first = mfa.code_at(key, now())
    r = c.post('/api/me/mfa/enable', headers=h, json={'code': first}); rec = r.json().get('recovery_codes', [])
    h2 = kit.bearer(kit.token(r))
    check('the right code turns it on and gives 10 recovery codes', r.status_code == 200 and len(set(rec)) == 10, r.text[:80])
    check('the old session ended and the new one works', c.get('/api/me', headers=h).status_code == 401 and c.get('/api/users', headers=h2).status_code == 200)
    with tx() as cur: row = str(one(cur, "SELECT * FROM app_user WHERE username='second'"))
    check('neither the key nor the recovery codes are stored', sec['secret'] not in row and key.hex() not in row and not any(x in row or x.replace('-', '') in row for x in rec))
    # signing in
    L = lambda **k_: c.post('/api/login', json={'username': 'second', 'password': kit.PW, **k_})
    r = L(); check('the password alone does not sign in', r.json() == {'mfa_required': True} and not kit.token(r), r.text)
    check('...nor does a wrong password say anything about codes', c.post('/api/login', json={'username': 'second', 'password': 'nope'}).json()['detail'] == 'Wrong username or password.')
    check('the code used for setup cannot be used again', L(code=first).status_code == 401)
    good = kit.code('second'); r = L(code=good)
    check('password and code sign in', r.status_code == 200 and kit.token(r))
    check('the same code does not work twice', L(code=good).status_code == 401)
    good = kit.code('second')
    with ThreadPoolExecutor(6) as ex: rs = sorted(ex.map(lambda _: kit.client(main.app).post('/api/login', json={'username': 'second', 'password': kit.PW, 'code': good}).status_code, range(6)))
    check('...not even six times at the same moment', rs.count(200) == 1, rs)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    check('a recovery code signs in', kit.token(L(code=rec[0].lower())))
    check('...once', L(code=rec[0]).status_code == 401)
    # guessing codes
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    rs = []
    for _ in range(7): L(); rs.append(L(code=wrong()).status_code)
    check('code guesses are limited, and giving the right password in between does not reset the count', rs == [401] * 5 + [429] * 2, rs)
    check('...the right code is refused too while locked', L(code=kit.code('second')).status_code == 429)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    with ThreadPoolExecutor(12) as ex: rs = list(ex.map(lambda _: kit.client(main.app).post('/api/login', json={'username': 'books', 'password': 'guess'}).status_code, range(24)))
    check('24 guesses at once get no more than 5 checked', rs.count(401) == 5 and rs.count(429) == 19, rs)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    # confirming again
    with tx() as cur: cur.execute("UPDATE user_session SET confirmed_until=NULL")
    uid = {u['username']: u['id'] for u in c.get('/api/users', headers=O).json()['users']}
    acts = {'backup': ('get', '/api/admin/backup', None), 'restore': ('post', '/api/admin/restore', {}), 'reset': ('post', '/api/admin/reset', {'confirm': 'RESET'}),
            'delete company': ('post', '/api/company/delete', {'confirm_name': 'x'}), 'reset two-step': ('post', f"/api/users/{uid['second']}/mfa-reset", None),
            'new owner': ('post', '/api/users', {'username': 'third', 'full_name': 'T', 'role': 'admin', 'password': kit.PW}),
            'promote to owner': ('put', f"/api/users/{uid['store']}", {'full_name': 'S', 'role': 'admin', 'active': True}),
            "another owner's password": ('put', f"/api/users/{uid['second']}", {'full_name': 'S', 'role': 'admin', 'active': True, 'password': 'Other-pass-1'}),
            'demote an owner': ('put', f"/api/users/{uid['second']}", {'full_name': 'S', 'role': 'sales', 'active': True})}
    cid = str(c.get('/api/me', headers=O).json()['companies'][0]['id'])
    go = lambda n: c.request(acts[n][0], acts[n][1], headers={**O, 'X-Company': cid}, json=acts[n][2]).status_code
    rs = {n: go(n) for n in acts}
    check('whole-system actions ask to confirm again', set(rs.values()) == {428}, rs)
    check('confirming needs the code', c.post('/api/me/confirm', headers=O, json={'password': kit.PW}).status_code == 400 and go('backup') == 428)
    check('confirming needs the password', c.post('/api/me/confirm', headers=O, json={'password': 'nope', 'code': kit.code('owner')}).status_code == 400 and go('backup') == 428)
    check('after confirming, the action works', con().status_code == 200 and go('backup') == 200)
    b = kit.sign_in(c, 'books'); check('other roles stay refused', c.get('/api/admin/backup', headers=b).status_code == 403)
    with tx() as cur: cur.execute("UPDATE user_session SET confirmed_until=now() - interval '1 second'")
    check('the confirmation runs out', go('backup') == 428); con()
    # optional for others, reset by the owner
    j = {'password': kit.PW}
    check('staff need their password to turn it on', c.post('/api/me/mfa/start', headers=b, json={'password': 'nope'}).status_code == 400)
    key = base64.b32decode(c.post('/api/me/mfa/start', headers=b, json=j).json()['secret'])
    r = c.post('/api/me/mfa/enable', headers=b, json={'code': mfa.code_at(key, now())}); b = kit.bearer(kit.token(r))
    check('staff can turn it on', r.status_code == 200 and c.get('/api/me', headers=b).json()['mfa']['on'])
    check('only the owner can reset it for someone', c.post(f"/api/users/{uid['second']}/mfa-reset", headers=b).status_code == 403)
    check('turning it off needs a code', c.post('/api/me/mfa/disable', headers=b, json=j).status_code == 400)
    check('the owner cannot turn it off', c.post('/api/me/mfa/disable', headers=O, json={**j, 'code': kit.code('owner')}).status_code == 400)
    r = c.post(f"/api/users/{uid['books']}/mfa-reset", headers=O)
    check('the owner resets it: signed out everywhere, password alone works again', r.status_code == 200 and c.get('/api/me', headers=b).status_code == 401 and kit.token(c.post('/api/login', json={'username': 'books', **j})))
    check('an owner cannot reset their own', c.post(f"/api/users/{uid['owner']}/mfa-reset", headers=O).status_code == 400)
    b = kit.sign_in(c, 'books'); key = base64.b32decode(c.post('/api/me/mfa/start', headers=b, json=j).json()['secret'])
    b = kit.bearer(kit.token(c.post('/api/me/mfa/enable', headers=b, json={'code': mfa.code_at(key, now())})))
    r = c.post('/api/me/mfa/disable', headers=b, json={**j, 'code': kit.code('books')})
    check('staff can turn it off again with password and code', r.status_code == 200 and kit.token(c.post('/api/login', json={'username': 'books', **j})), r.text)
    with tx() as cur:
        log = {x['action'] for x in all_(cur, "SELECT DISTINCT action FROM audit_log WHERE action LIKE 'mfa%%'")}
        txt = str(all_(cur, "SELECT * FROM audit_log WHERE entity='user'"))
    check('turning on, off, reset and recovery-code use are logged', {'mfa_on', 'mfa_off', 'mfa_reset', 'mfa_recovery_used'} <= log, log)
    check('...without keys or codes', sec['secret'] not in txt and not any(x in txt for x in rec) and kit.PW not in txt)
    # a different MSB_SECRET
    with tx() as cur: cur.execute("UPDATE app_user SET mfa_key='elsewhere' WHERE username='second'")
    r = L(code='123456'); check('codes set up under another MSB_SECRET are refused with instructions', r.status_code == 403 and '--reset-mfa' in r.json()['detail'], r.text)
    r = subprocess.run([sys.executable, 'set_password.py', '--reset-mfa', 'second'], capture_output=True, text=True)
    check('the office command turns it off', r.returncode == 0 and c.get('/api/me', headers=kit.bearer(kit.token(L()))).json()['mfa']['setup_needed'], r.stdout + r.stderr)


def old_sessions():
    """Runs last: replaces the whole system."""
    global O
    bk = c.get('/api/admin/backup', headers=O).json()
    check('a backup holds no sessions', 'user_session' not in bk['tables'])
    old_owner, old_books = O, kit.sign_in(c, 'books')
    check('restore works', c.post('/api/admin/restore', headers=O, json=bk).status_code == 200)
    check('a restore ends every session', c.get('/api/me', headers=old_owner).status_code == 401 and c.get('/api/me', headers=old_books).status_code == 401)
    kit.set_passwords(); O = kit.sign_in(c, 'owner'); old_owner = O
    check('two-step sign-in survives a restore on the same server', c.post('/api/login', json={'username': 'owner', 'password': kit.PW}).json() == {'mfa_required': True})
    bk['tables']['app_user'] = [{**u, 'mfa_key': 'elsewhere'} if u['username'] == 'owner' else u for u in bk['tables']['app_user']]
    c.post('/api/admin/restore', headers=O, json=bk); kit.set_passwords()
    h = kit.bearer(kit.token(c.post('/api/login', json={'username': 'owner', 'password': kit.PW})))
    check('a backup from another server makes the owner set it up again', c.get('/api/me', headers=h).json()['mfa']['setup_needed'])
    kit.enrol('owner'); O = kit.sign_in(c, 'owner'); old_owner = O
    check('reset works', c.post('/api/admin/reset', headers=O, json={'confirm': 'RESET'}).status_code == 200)
    r = c.post('/api/setup/first', json={'name': 'New Owner Co', 'owner_username': 'newboss', 'owner_password': 'Different-pass-9'})
    check('a new owner sets the system up', r.status_code == 200, r.text)
    check("the previous owner's session does not work on the new system", c.get('/api/me', headers=old_owner).status_code == 401)


try:
    from db import tx, one, all_
    with tx() as cur: cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    import testkit as kit, main
    c = kit.client(main.app); kit.load_sample(c)
    O = kit.sign_in(c, 'owner')
    for t in (sessions, other_sites, everything_needs_a_sign_in, company_money, each_role_sees_its_own, two_step, old_sessions): t()
finally:
    for n, ok, d in R: print(('  ok   ' if ok else '  FAIL ') + n + (f'\n         -> {d}' if d else ''))
    print(f'{sum(o for _, o, _ in R)}/{len(R)} passed, {sum(not o for _, o, _ in R)} failed')
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
