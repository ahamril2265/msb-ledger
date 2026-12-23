"""Shared helpers for the test suites. Only ever used against scratch databases on this PC."""
import os
import bcrypt

SETUP_CODE = 'test-setup-code-0123456789'
os.environ['MSB_SECRET'] = 'only-for-the-test-suites-0123456789-abcdef'
os.environ['MSB_SETUP_CODE'] = SETUP_CODE             # read by main.py, so import this module first

PW = 'Test-only-pass-7'                               # given to every seeded login inside a scratch database
_HASH = bcrypt.hashpw(PW.encode(), bcrypt.gensalt(4)).decode()


def hash_of(pw):
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(4)).decode()


def client(app):
    from fastapi.testclient import TestClient
    import main
    main.LIMITS = False                   # the suites send hundreds of requests a minute; test_security.py turns it on to test it

    class Client(TestClient):
        """Keeps no cookies of its own: each request is exactly who its headers say, so many people can be signed in at once."""
        def request(self, *a, **k):
            self.cookies.clear()
            return super().request(*a, **k)
    return Client(app, headers={'X-Setup-Code': SETUP_CODE, 'X-Client': 'test'})


def token(r):
    """The session cookie a response set, as 'name=value' (None if it set none)."""
    c = r.headers.get('set-cookie', '')
    return c.split(';')[0] if c.startswith(('msb_', '__Host-msb_')) and not c.split(';')[0].endswith(('=', '=""')) else None


def bearer(t):
    """Headers that act as that session."""
    return {'Cookie': t or 'none=1', 'X-Portal': (t or 'msb_admin=').split('=')[0].split('msb_')[1]}


def sign_in(c, username, password=PW, portal=None):
    return bearer(token(login(c, username, password, portal)))


def set_passwords(*usernames):
    """Give seeded logins (all, or the named ones) the known test password."""
    from db import tx, DSN
    assert 'localhost' in DSN, 'tests only run against a local database'
    with tx() as cur:
        if usernames: cur.execute("UPDATE app_user SET password_hash=%s, must_change=false, password_expires=NULL WHERE username = ANY(%s)", (_HASH, list(usernames)))
        else: cur.execute("UPDATE app_user SET password_hash=%s, must_change=false, password_expires=NULL", (_HASH,))


def add_login(c, headers, username, role, full_name=None):
    """The owner creates a login; the person then has the known test password (choosing it is tested in test_security.py)."""
    r = c.post('/api/users', headers=headers, json={'username': username, 'full_name': full_name or username, 'role': role})
    if r.status_code == 200: set_passwords(username.lower())
    return r


def enrol(*usernames):
    """Turn two-step sign-in on in the database (test_security.py goes through the real screens' endpoints instead)."""
    import main, mfa
    from db import tx
    with tx() as cur:
        for u in usernames:
            cur.execute("UPDATE app_user SET mfa_on=true, mfa_nonce=%s, mfa_key=%s WHERE username=%s", (mfa.new_nonce(), mfa.key_id(main.SECRET), u))


def code(username):
    """The authenticator code right now. Forgets the last used one, so tests don't wait 30 seconds between sign-ins."""
    import main, mfa, time
    from db import tx, one
    with tx() as cur:
        n = one(cur, "UPDATE app_user SET mfa_last_step=0 WHERE username=%s RETURNING mfa_nonce", username.lower())['mfa_nonce']
    return mfa.code_at(mfa.secret(main.SECRET, n), int(time.time() // 30))


def login(c, username, password=PW, portal=None):
    j = {'username': username, 'password': password, 'portal': portal}
    r = c.post('/api/login', json=j)
    return c.post('/api/login', json={**j, 'code': code(username)}) if r.status_code == 200 and r.json().get('mfa_required') else r


def load_sample(c):
    r = c.post('/api/setup/sample')
    assert r.status_code == 200, r.text
    set_passwords(); enrol('owner')
    return r
