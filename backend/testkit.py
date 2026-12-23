"""Shared helpers for the test suites. Only ever used against scratch databases on this PC."""
import bcrypt

PW = 'Test-only-pass-7'                               # given to every seeded login inside a scratch database
_HASH = bcrypt.hashpw(PW.encode(), bcrypt.gensalt(4)).decode()


def hash_of(pw):
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(4)).decode()


def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app)


def set_passwords(*usernames):
    """Give seeded logins (all, or the named ones) the known test password."""
    from db import tx, DSN
    assert 'localhost' in DSN, 'tests only run against a local database'
    with tx() as cur:
        if usernames: cur.execute("UPDATE app_user SET password_hash=%s WHERE username = ANY(%s)", (_HASH, list(usernames)))
        else: cur.execute("UPDATE app_user SET password_hash=%s", (_HASH,))


def load_sample(c):
    r = c.post('/api/setup/sample')
    assert r.status_code == 200, r.text
    set_passwords()
    return r
