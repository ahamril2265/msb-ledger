"""Security checks on a scratch database (created and dropped here): sessions, requests from other sites, roles.
Run:  python test_security.py"""
import os, subprocess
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


def old_sessions():
    """Runs last: replaces the whole system."""
    global O
    bk = c.get('/api/admin/backup', headers=O).json()
    check('a backup holds no sessions', 'user_session' not in bk['tables'])
    old_owner, old_books = O, kit.sign_in(c, 'books')
    check('restore works', c.post('/api/admin/restore', headers=O, json=bk).status_code == 200)
    check('a restore ends every session', c.get('/api/me', headers=old_owner).status_code == 401 and c.get('/api/me', headers=old_books).status_code == 401)
    kit.set_passwords(); O = kit.sign_in(c, 'owner'); old_owner = O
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
    for t in (sessions, other_sites, old_sessions): t()
finally:
    for n, ok, d in R: print(('  ok   ' if ok else '  FAIL ') + n + (f'\n         -> {d}' if d else ''))
    print(f'{sum(o for _, o, _ in R)}/{len(R)} passed, {sum(not o for _, o, _ in R)} failed')
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
