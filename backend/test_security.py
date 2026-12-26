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


def passwords_and_guessing():
    """M1, M3, M4 (and L1): temporary passwords, password rules, waits that grow, and equal time for every refusal."""
    import passwords, statistics, time
    L = lambda u, p, **h: c.post('/api/login', json={'username': u, 'password': p}, headers=h or None)
    good = 'violet kettle marching 9'
    r = c.post('/api/users', headers=O, json={'username': 'newbie', 'full_name': 'Zainab Omar', 'role': 'bookkeeper'}); tmp = r.json()['login']['password']; uid = r.json()['id']
    r2 = c.post('/api/users', headers=O, json={'username': 'newbie2', 'full_name': 'N', 'role': 'sales'})
    check('a new login gets a random temporary password, different each time', len(tmp) == 14 and tmp != r2.json()['login']['password'], r.text[:80])
    h = kit.bearer(kit.token(L('newbie', tmp)))
    m = c.get('/api/me', headers=h).json()
    check('signing in with it only asks for a new password', m['password_change'] and not m['companies'] and not m['permissions'], m)
    routes = [(k, p) for p, ms in main.app.openapi()['paths'].items() if p.startswith('/api/') for k in ms]
    import re
    free = {(k, p) for k, p in routes if (k, p) not in PUBLIC | {('get', '/api/me'), ('put', '/api/me/password')} and
            c.request(k, re.sub(r'\\{[^}]+\\}', '1', p), headers=h, json={} if k != 'get' else None).status_code != 403}
    check('...every other request is refused until then', not free, free)
    put = lambda new, cur=tmp, hh=h: c.put('/api/me/password', headers=hh, json={'current': cur, 'new': new})
    bad = {'short': 'Ab3$xyz', 'common': 'password1234', 'keyboard': 'qwertyuiop12', 'repeated': 'aaaaaaaaaaaaaa', 'has the username': 'my-Newbie-kettle-77', 'own name': 'zainabomar123', 'company name': 'mustawa12345', 'the same': tmp}
    rs = {n: put(p).status_code for n, p in bad.items()}
    check('weak passwords are refused', set(rs.values()) == {400}, rs)
    r = put(good); h2 = kit.bearer(kit.token(r))
    check('after choosing one, everything their role allows works', r.status_code == 200 and c.get('/api/me', headers=h2).json()['companies'] and not c.get('/api/me', headers=h2).json()['password_change'], r.text)
    check('...and the temporary password is dead', L('newbie', tmp).status_code == 401)
    long_ = 'a long passphrase with many words in it, ' * 3 + 'end one'
    r = put(long_, good, h2); h2 = kit.bearer(kit.token(r))
    check('a 130-character passphrase works', r.status_code == 200 and L('newbie', long_).status_code == 200, r.text)
    check('...to its very last character', L('newbie', long_[:-1] + 'X').status_code == 401)
    r = c.put(f'/api/users/{uid}', headers=O, json={'full_name': 'Zainab Omar', 'role': 'bookkeeper', 'active': True, 'reset_password': True}); tmp = r.json()['login']['password']
    check('the owner resetting it signs them out and gives a new temporary one', c.get('/api/me', headers=h2).status_code == 401 and L('newbie', long_).status_code == 401)
    with tx() as cur:
        left = one(cur, "SELECT extract(epoch FROM password_expires - now()) / 3600 h FROM app_user WHERE id=%s", uid)['h']
        cur.execute("UPDATE app_user SET password_expires = now() - interval '1 second' WHERE id=%s", (uid,))
    r = L('newbie', tmp)
    check('a temporary password expires after 24 hours', 23.9 < left <= 24 and r.status_code == 403 and 'expired' in r.json()['detail'] and not kit.token(r), (left, r.text))
    with tx() as cur: cur.execute("UPDATE app_user SET password_hash=%s, must_change=false, password_expires=NULL WHERE id=%s", (kit.hash_of('password1'), uid))
    h = kit.bearer(kit.token(L('newbie', 'password1')))
    check('someone still on an old weak password must choose a better one at sign-in', c.get('/api/me', headers=h).json()['password_change'] and c.get('/api/customers', headers=h).status_code == 403)
    with tx() as cur: cur.execute("DELETE FROM login_attempt"); cur.execute("DELETE FROM app_user WHERE username='newbie2'")
    # equal work and equal words for every refusal
    n = []; real = passwords.bcrypt.checkpw
    passwords.bcrypt.checkpw = lambda *a: (n.append(1), real(*a))[1]
    with tx() as cur: cur.execute("UPDATE app_user SET active=false WHERE username='store'")
    say = {}
    for u in ('books', 'store', 'nobody-here'): n.clear(); r = L(u, 'wrong'); say[u] = (len(n), r.status_code, r.text)
    passwords.bcrypt.checkpw = real
    check('wrong password, switched-off login and unknown login: same check, same answer', len(set(say.values())) == 1 and say['books'][0] == 1, say)
    with tx() as cur: cur.execute("UPDATE app_user SET active=true, password_hash=%s WHERE username IN ('store','books')", (passwords.hash_password(kit.PW),))
    t = {u: [] for u in ('books', 'nobody-here')}
    for _ in range(4):
        for u in t:
            with tx() as cur: cur.execute("DELETE FROM login_attempt")
            a = time.perf_counter(); L(u, 'wrong'); t[u].append(time.perf_counter() - a)
    a, b = (statistics.median(t[u]) for u in t)
    check('...and about the same time', 0.6 < a / b < 1.6, f'{a:.3f}s vs {b:.3f}s')
    # growing waits
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    seen = []
    for i in range(12):
        r = L('books', 'wrong'); seen.append(r.status_code)
        if r.status_code == 429:
            with tx() as cur: seen[-1] = r.json()['detail'].split('Wait ')[1].split(' and')[0]; cur.execute("UPDATE login_attempt SET at = at - interval '15 minutes 1 second'")
    check('waits grow with each further miss', seen[:7] == [401] * 5 + ['30 seconds', 401] and [x for x in seen if x != 401] == ['30 seconds', '1 minute', '2 minutes', '4 minutes'], seen)
    with tx() as cur:
        cur.execute("DELETE FROM login_attempt"); cur.execute("INSERT INTO login_attempt(username, ip, ok) SELECT 'books', 'x', false FROM generate_series(1, 40)")
    r = L('books', kit.PW); check('...to 15 minutes at most', r.status_code == 429 and '15 minutes' in r.text, r.text)
    # the real user's own browser is not held up by someone else's guesses
    with tx() as cur: cur.execute("DELETE FROM login_attempt")
    ck = next(x.split(';')[0] for x in L('books', kit.PW).headers.get_list('set-cookie') if x.startswith('msb_device='))
    for _ in range(6): r = L('books', 'wrong')
    check('while a stranger is made to wait, the browser they normally use still signs in', r.status_code == 429 and L('books', kit.PW, Cookie=ck).status_code == 200)
    check('...which does not reset the stranger', L('books', 'wrong').status_code == 429)
    check("...nor does that browser get around the limit for anyone else's login", [L('counter', 'wrong', Cookie=ck).status_code for _ in range(6)][-1] == 429 and L('counter', kit.PW, Cookie=ck).status_code == 429)
    check('...and it is limited itself', [L('books', 'wrong', Cookie=ck).status_code for _ in range(6)] == [401] * 5 + [429])
    check('odd input is a plain refusal, not a crash', [L('a\0b' * 50, 'x').status_code, L('nobody', 'x' * 5000).status_code, L('nobody', 'a\0b').status_code] == [401] * 3)
    with tx() as cur: cur.execute("DELETE FROM login_attempt")


def trail_and_limits():
    """M7 + M9: every sensitive change leaves a record, and costly requests are limited."""
    import json
    P = {**O, 'X-Company': str(c.get('/api/me', headers=O).json()['companies'][0]['id'])}; co = int(P['X-Company'])
    def newest():
        with tx() as cur: return one(cur, "SELECT entity, action, detail, user_id FROM audit_log ORDER BY id DESC LIMIT 1")
    c.put('/api/company/settings', headers=P, json={'currency_symbol': 'X$'}); r = newest()
    check('changing the currency is recorded, old and new', r['action'] == 'currency' and r['detail']['to'] == 'X$' and r['detail']['from'], r)
    c.put('/api/company/settings', headers=P, json={'currency_symbol': r['detail']['from']})
    with tx() as cur:
        g = one(cur, "SELECT id FROM gl_entry WHERE company_id=%s LIMIT 1", co)['id']; a = one(cur, "SELECT * FROM allocation WHERE company_id=%s LIMIT 1", co)
    c.post('/api/bank/clear', headers=P, json={'entry_ids': [g], 'cleared_on': '2026-12-01'}); r = newest()
    check('ticking a bank entry as cleared is recorded', (r['entity'], r['action'], r['detail']['entries']) == ('bank', 'clear', [g]), r)
    c.post('/api/bank/clear', headers=P, json={'entry_ids': [g], 'cleared_on': None}); check('...and unticking it', newest()['action'] == 'unclear')
    x = c.delete(f"/api/allocations/{a['id']}", headers=P); r = newest()
    check('removing a payment match is recorded with its amount', x.status_code == 200 and r['action'] == 'unmatch' and float(r['detail']['amount']) == float(a['amount']), r)
    check('...and an unknown match says 404', c.delete('/api/allocations/99999999', headers=P).status_code == 404)
    b = kit.sign_in(c, 'books'); c.put('/api/me/password', headers=b, json={'current': kit.PW, 'new': 'violet kettle marching 9'}); r = newest()
    check('changing your own password is recorded, without the password', r['action'] == 'password_change' and r['user_id'] and 'violet' not in json.dumps(r['detail']), r)
    kit.set_passwords('books')
    uid = next(u['id'] for u in c.get('/api/users', headers=O).json()['users'] if u['username'] == 'siti')
    c.put(f'/api/users/{uid}', headers=O, json={'full_name': 'Siti', 'role': 'sales', 'active': True, 'reset_password': True}); r = newest()['detail']
    check('a role change and password reset are recorded: whose, from what, to what', (r['username'], r['role_was'], r['role'], r['password_reset']) == ('siti', 'field_sales', 'sales', True), r)
    with tx() as cur:
        cur.execute("INSERT INTO login_attempt(username, ip, ok, at) VALUES ('books','x',true,now() - interval '300 days'), ('books','x',true,now() - interval '400 days')")
    c.post('/api/login', json={'username': 'counter', 'password': kit.PW})
    with tx() as cur: n = one(cur, "SELECT count(*) n FROM login_attempt WHERE ip='x'")['n']
    check('sign-in records are kept for a year', n == 1, n)
    # limits
    main.LIMITS = True
    with tx() as cur: cur.execute("DELETE FROM rate_limit")
    from concurrent.futures import ThreadPoolExecutor
    def many(f, n):
        with ThreadPoolExecutor(8) as ex: return sorted(ex.map(lambda _: f(), range(n)))
    s = many(lambda: c.get('/api/setup/status', headers={'X-Real-IP': '9.9.9.9'}).status_code, 125)
    check('public pages: 120 a minute per address, exact even for simultaneous requests', s.count(200) == 120 and s.count(429) == 5, (s.count(200), s.count(429)))
    check('...other addresses are not affected', c.get('/api/setup/status', headers={'X-Real-IP': '9.9.9.8'}).status_code == 200)
    pk = c.post('/api/audit-packs', headers=P, json={'date_from': '2026-10-01', 'date_to': '2026-12-31'}).json()['id']
    with tx() as cur: cur.execute("INSERT INTO rate_limit(key, started, n) SELECT k || ':' || id, now(), m FROM app_user, (VALUES ('file', 19), ('report', 119), ('backup', 9), ('restore', 10)) v(k, m) WHERE username='owner'")
    two = lambda f: [f().status_code for _ in range(2)]
    O2 = kit.sign_in(c, 'owner'); P2 = {**O2, 'X-Company': P['X-Company']}
    got = {'file': two(lambda: c.get(f'/api/audit-packs/{pk}/file/pdf', headers=P2)), 'report': two(lambda: c.get('/api/reports/trial-balance', headers=P2)), 'backup': two(lambda: c.get('/api/admin/backup', headers=O2))}
    check('PDF and Excel files, reports and backups have a limit per person', all(v == [200, 429] for v in got.values()), got)
    r = c.post('/api/admin/restore', headers=O2, json={}); check('...restores too, before the upload is read', r.status_code == 429 and 'minute' in r.json()['detail'], r.text)
    with tx() as cur: cur.execute("UPDATE rate_limit SET started = now() - interval '61 minutes'")
    check('...and it works again when the window is over', c.get('/api/reports/trial-balance', headers=P2).status_code == 200)
    main.LIMITS = False
    import asyncio
    class Big:
        async def stream(self):
            for _ in range(5): yield b'x' * 1000
    try: asyncio.run(main._upload(Big(), most=3000)); e = None
    except main.HTTPException as x: e = x.status_code
    check('an upload that is too big is dropped while it arrives', e == 413)


def odd_input_and_settings():
    """L3 to L6 and L8."""
    import json, re, threading
    from concurrent.futures import ThreadPoolExecutor
    me = c.get('/api/me', headers=O).json(); co = str(me['companies'][0]['id']); P = {**O, 'X-Company': co}
    rs = {v: c.get('/api/customers', headers={**O, 'X-Company': v}).status_code for v in ('abc', '1.5', '-1', '9' * 30, "1' OR 1=1", '\u0663'.encode())}
    check('a nonsense company is refused, not a crash', set(rs.values()) == {400}, rs)
    with tx() as cur:
        cu = one(cur, "SELECT id FROM customer WHERE company_id=%s LIMIT 1", int(co))['id']; it = one(cur, "SELECT id FROM item WHERE company_id=%s LIMIT 1", int(co))['id']
        before = one(cur, "SELECT count(*) n FROM document")['n']
    raw = lambda path, body, m='post': c.request(m, path, headers={**P, 'Content-Type': 'application/json'}, content=body).status_code
    inv = lambda q, p='5': '{"doc_type":"IV","doc_date":"2026-12-20","customer_id":%d,"post":true,"lines":[{"item_id":%d,"qty":%s,"unit_price":%s}]}' % (cu, it, q, p)
    rs = {f'{q}, {p}': raw('/api/documents', inv(q, p)) for q, p in (('NaN', '5'), ('"NaN"', '5'), ('Infinity', '5'), ('-Infinity', '5'), ('1', 'NaN'), ('1e400', '5'))}
    rs['order'] = c.post('/api/requests', headers={**kit.sign_in(c, 'ali', portal='sales'), 'X-Company': co, 'Content-Type': 'application/json'},
                         content='{"customer_id":%d,"lines":[{"item_id":%d,"qty":NaN,"unit_price":1}]}' % (cu, it)).status_code
    rs['match'] = raw('/api/documents', '{"doc_type":"OR","doc_date":"2026-12-20","customer_id":%d,"total":5,"allocations":[{"to_doc_id":1,"amount":NaN}]}' % cu)
    rs['pack size'] = raw('/api/items', '{"code":"ZZ1","description":"Z","uoms":[{"uom":"BOX","rate":12,"price":"NaN"}]}')
    rs['float'] = raw('/api/pos/shift/open', '{"opening_float":NaN}'); rs['limit'] = raw('/api/customers', '{"name":"Z","credit_limit":Infinity}')
    with tx() as cur: after = one(cur, "SELECT count(*) n FROM document")['n']
    r = c.post('/api/login', json={'username': ['x'], 'password': {'typed': 'Secret-Value-1'}})
    check('a refused request never repeats what was typed', r.status_code == 422 and 'Secret-Value-1' not in r.text, r.text)
    check('NaN and Infinity are refused in every amount and quantity', set(rs.values()) <= {400, 422} and before == after, rs)
    rs = {p: c.get(p, headers=P).status_code for p in (f'/api/customers/{10**20}', f'/api/documents/{10**20}', '/api/customers?q=%00', f'/api/requests/{10**20}')}
    check('numbers too big for the database are refused, not a crash', set(rs.values()) <= {400, 404, 422}, rs)
    # L5
    rs = {q: c.get('/api/reports/' + q, headers=P).status_code for q in ('profit-loss?date_from=yesterday', 'trial-balance?as_at=2026-02-31', 'ageing?party=x', 'customer-statement?party_id=x')}
    check('bad report choices are refused, not a crash', set(rs.values()) == {400}, rs)
    rs = {n: c.get('/api/reports/' + n, headers=P).status_code for n in ('one', 'all-', 'D', '-d', '--class--', 'open-items', '-statement', 'datetime')}
    check('only real reports can be asked for by name', set(rs.values()) == {404}, rs)
    rs = {n: c.get(f'/api/reports/{n}?cur=x&scope=1&party_id={cu}', headers=P).status_code for n in main.REPORTS}
    check('...every real one still works, and stray choices are ignored', len(rs) == 12 and set(rs.values()) == {200}, rs)
    # L4: two owners remove each other at the same moment
    kit.add_login(c, O, 'owner2', 'admin'); kit.enrol('owner2'); bad = []
    for i in range(6):
        with tx() as cur: cur.execute("UPDATE app_user SET role='admin', active=true WHERE username IN ('owner','owner2')"); cur.execute("DELETE FROM login_attempt")
        h = {u: kit.sign_in(c, u) for u in ('owner', 'owner2')}; ids = {u: c.get('/api/me', headers=h[u]).json()['user']['id'] for u in h}
        gate = threading.Barrier(2)
        def drop(a, b): gate.wait(); return c.__class__(main.app, headers=dict(c.headers)).put(f'/api/users/{ids[b]}', headers=h[a], json={'full_name': b, 'role': 'sales' if i % 2 else 'admin', 'active': bool(i % 2)}).status_code
        with ThreadPoolExecutor(2) as ex: s = sorted(ex.map(drop, ('owner', 'owner2'), ('owner2', 'owner')))
        with tx() as cur: n = one(cur, "SELECT count(*) n FROM app_user WHERE role='admin' AND active")['n']
        if n != 1 or s[0] != 200 or s[1] not in (400, 401, 403): bad.append((n, s))
    check('two owners removing each other at once: one wins, one owner is left', not bad, bad)
    with tx() as cur:
        cur.execute("UPDATE app_user SET role='admin', active=true, full_name='Business Owner' WHERE username='owner'"); cur.execute("DELETE FROM login_attempt")
        cur.execute("UPDATE app_user SET role='store', active=false WHERE username='owner2'")
    O.update(kit.sign_in(c, 'owner'))
    # L6
    ok = 'k3Jd8Qm2Zx7Pf5Rt9Wb4Vn6Hc1Lg0Sy_'
    f = lambda s, v=True, d='x': len(main.settings_problems(s, v, d))
    check('the site refuses to start with a missing, short, repeated or published secret', [f(''), f(ok[:31]), f('ab' * 30), f('msb-ledger-local-development-signing-key-change-me'), f(ok)] == [1, 1, 1, 1, 0])
    check('...or without a database', f(ok, d=None) == 1 and f(ok, False, None) == 0)
    check('...and never shows the value', 'ab' * 30 not in str(main.settings_problems('ab' * 30, True, None)))
    path = os.path.join(os.path.dirname(os.path.abspath(main.__file__)), '..', 'data', 'local_secret.key')
    a, b = main._pc_secret(), main._pc_secret()
    check('a PC without the setting gets its own random secret, and keeps it', a == b and f(a) == 0 and os.path.isfile(path))
    # L8
    root = os.path.join(os.path.dirname(os.path.abspath(main.__file__)), '..')
    lines = [l.strip() for l in open(os.path.join(root, 'requirements.txt')) if l.strip() and not l.startswith('#')]
    import tomllib
    listed = tomllib.load(open(os.path.join(root, 'pyproject.toml'), 'rb'))['project']['dependencies']
    check('every package is pinned to one version, the same in both files', lines == listed and all(re.match(r'[\w-]+==[\d.]', l) for l in lines), set(lines) ^ set(listed))


def two_step():
    """H5: codes from an authenticator app, recovery codes, and asking again before whole-system actions."""
    import mfa, time
    from concurrent.futures import ThreadPoolExecutor
    k = b'12345678901234567890'
    check('codes match the RFC 6238 test values', [mfa.code_at(k, t // 30, 8) for t in (59, 1111111109, 1234567890, 20000000000)] == ['94287082', '07081804', '89005924', '65353130'])
    con = lambda: c.post('/api/me/confirm', headers=O, json={'password': kit.PW, 'code': kit.code('owner')})
    con()
    r = kit.add_login(c, O, 'second', 'admin', 'Second Owner')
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
            'new owner': ('post', '/api/users', {'username': 'third', 'full_name': 'T', 'role': 'admin'}),
            'promote to owner': ('put', f"/api/users/{uid['store']}", {'full_name': 'S', 'role': 'admin', 'active': True}),
            "another owner's password": ('put', f"/api/users/{uid['second']}", {'full_name': 'S', 'role': 'admin', 'active': True, 'reset_password': True}),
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
    r = c.post(f"/api/users/{uid['books']}/mfa-reset", headers=O)
    check('the owner resets it: signed out everywhere, password alone works again', r.status_code == 200 and c.get('/api/me', headers=b).status_code == 401 and kit.token(c.post('/api/login', json={'username': 'books', **j})))
    check('an owner cannot reset their own', c.post(f"/api/users/{uid['owner']}/mfa-reset", headers=O).status_code == 400)
    b = kit.sign_in(c, 'books'); key = base64.b32decode(c.post('/api/me/mfa/start', headers=b, json=j).json()['secret'])
    b = kit.bearer(kit.token(c.post('/api/me/mfa/enable', headers=b, json={'code': mfa.code_at(key, now())})))
    r = c.post('/api/me/mfa/disable', headers=b, json={**j, 'code': kit.code('books')})
    check('staff can turn it off again with password and code', r.status_code == 200 and kit.token(c.post('/api/login', json={'username': 'books', **j})), r.text)
    # an owner may turn it off (Settings, Security)
    s = kit.bearer(kit.token(L(code=kit.code('second')))); off = lambda **k_: c.post('/api/me/mfa/disable', headers=s, json=k_).status_code
    check('an owner needs both the password and a code to turn it off', [off(password=kit.PW), off(password='nope', code=kit.code('second')), off(password=kit.PW, code=wrong())] == [400] * 3
          and c.get('/api/me', headers=s).json()['mfa']['on'])
    good = kit.code('second'); r = off(password=kit.PW, code=good); m = c.get('/api/me', headers=s).json()
    check('an owner can turn it off, and is not told to set it up again', r == 200 and not m['mfa']['on'] and not m['mfa']['setup_needed'] and m['companies'], (r, m['mfa']))
    r = L(); s = kit.bearer(kit.token(r)); check('...then signs in with the password alone and can work', r.json().get('user') and c.get('/api/users', headers=s).status_code == 200, r.text)
    check('the list of logins shows who chose to go without', {u['username']: (u['mfa_on'], u['mfa_waived']) for u in c.get('/api/users', headers=O).json()['users']}['second'] == (False, True))
    check('...only for that login', c.post('/api/login', json={'username': 'owner', **j}).json() == {'mfa_required': True})
    bkp = lambda: c.get('/api/admin/backup', headers=s)
    r = bkp(); check('whole-system actions still ask again, for the password', r.status_code == 428 and 'code' not in r.json()['detail'], r.text[:200])
    check('...a wrong one is refused', c.post('/api/me/confirm', headers=s, json={'password': 'nope'}).status_code == 400 and bkp().status_code == 428)
    check('...the right one is enough', c.post('/api/me/confirm', headers=s, json=j).status_code == 200 and bkp().status_code == 200)
    name = c.get('/api/me', headers=O).json()['companies'][0]['name']
    r = c.post('/api/start/create', json={'name': name, 'owner_username': 'second', 'owner_password': kit.PW})
    check('creating a company from the start screen needs no code then (stopped here only by the duplicate name)', r.status_code == 400 and 'code' not in r.json()['detail'].lower().replace('company code', ''), r.text)
    check('turning it on again needs the password', c.post('/api/me/mfa/start', headers=s, json={}).status_code == 400)
    key = base64.b32decode(c.post('/api/me/mfa/start', headers=s, json=j).json()['secret'])
    r = c.post('/api/me/mfa/enable', headers=s, json={'code': mfa.code_at(key, now())})
    check('...and then every sign-in asks for a code again', r.status_code == 200 and L().json() == {'mfa_required': True})
    s = kit.bearer(kit.token(L(code=kit.code('second')))); off(password=kit.PW, code=kit.code('second')); con()
    role = lambda n, x: c.put(f'/api/users/{uid[n]}', headers=O, json={'full_name': n, 'role': x, 'active': True}).status_code
    needs = lambda n: c.get('/api/me', headers=kit.bearer(kit.token(c.post('/api/login', json={'username': n, **j})))).json()['mfa']['setup_needed']
    check('someone who becomes an owner starts with it on, whatever they had before', [role('books', 'admin'), role('second', 'sales'), role('second', 'admin')] == [200] * 3 and needs('books') and needs('second'))
    # "Not now" on the owner's setup screen
    skip = lambda h_: c.post('/api/me/mfa/skip', headers=h_).status_code
    t = kit.bearer(kit.token(L())); check('the owner being asked sees nothing until they set it up or skip', c.get('/api/users', headers=t).status_code == 403)
    check('an owner can choose "Not now" and carry on', skip(t) == 200 and c.get('/api/users', headers=t).status_code == 200 and not c.get('/api/me', headers=t).json()['mfa']['setup_needed'])
    check('...it is remembered at the next sign-in, and backup still asks for the password', not needs('second') and c.get('/api/admin/backup', headers=t).status_code == 428)
    check('...it cannot be used to turn 2FA off, or by staff or strangers', [skip(O), skip(kit.sign_in(c, 'store')), skip({})] == [400, 400, 401]
          and c.post('/api/login', json={'username': 'owner', **j}).json() == {'mfa_required': True})
    r = c.post('/api/users', headers=O, json={'username': 'fresh', 'full_name': 'Fresh Owner', 'role': 'admin'})
    uid['fresh'] = r.json()['id']; t = kit.bearer(kit.token(c.post('/api/login', json={'username': 'fresh', 'password': r.json()['login']['password']})))
    check('...nor before a temporary password is changed', skip(t) == 403)
    role('books', 'bookkeeper'); role('fresh', 'sales'); kit.enrol('second')
    with tx() as cur:
        log = {x['action'] for x in all_(cur, "SELECT DISTINCT action FROM audit_log WHERE action LIKE 'mfa%%'")}
        txt = str(all_(cur, "SELECT * FROM audit_log WHERE entity='user'"))
    check('turning on, off, reset and recovery-code use are logged', {'mfa_on', 'mfa_off', 'mfa_skipped', 'mfa_reset', 'mfa_recovery_used'} <= log, log)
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
    r = c.post('/api/setup/first', json={'name': 'New Owner Co', 'owner_username': 'newboss', 'owner_password': 'Different-lorry-9'})
    check('a new owner sets the system up', r.status_code == 200, r.text)
    check("the previous owner's session does not work on the new system", c.get('/api/me', headers=old_owner).status_code == 401)


try:
    from db import tx, one, all_
    with tx() as cur: cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    import testkit as kit, main
    c = kit.client(main.app); kit.load_sample(c)
    O = kit.sign_in(c, 'owner')
    for t in (sessions, other_sites, everything_needs_a_sign_in, company_money, each_role_sees_its_own, passwords_and_guessing, trail_and_limits, odd_input_and_settings, two_step, old_sessions): t()
finally:
    for n, ok, d in R: print(('  ok   ' if ok else '  FAIL ') + n + (f'\n         -> {d}' if d else ''))
    print(f'{sum(o for _, o, _ in R)}/{len(R)} passed, {sum(not o for _, o, _ in R)} failed')
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
