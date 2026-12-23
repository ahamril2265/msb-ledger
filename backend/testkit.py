"""Shared helpers for the test suites. Only ever used against scratch databases on this PC."""
import os
import bcrypt

SETUP_CODE = 'test-setup-code-0123456789'
os.environ['MSB_SETUP_CODE'] = SETUP_CODE             # read by main.py, so import this module first

PW = 'Test-only-pass-7'                               # given to every seeded login inside a scratch database
_HASH = bcrypt.hashpw(PW.encode(), bcrypt.gensalt(4)).decode()


def hash_of(pw):
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(4)).decode()


def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app, headers={'X-Setup-Code': SETUP_CODE})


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
