"""First-run checks on a scratch, completely empty database (created and dropped by this script).
Run:  python test_first_run.py"""
import os, subprocess, sys
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_first_run_check'
BASE = 'host=localhost port=5434 user=msb'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'{BASE} dbname={DB}'
try:
    from db import tx
    with tx() as cur: cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app)
    R = []
    def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:300]))
    body = {'name': 'Kedai Contoh Sdn Bhd', 'chart_method': 'industry', 'industry': 'retail', 'owner_username': 'Boss', 'owner_full_name': 'Hajah Boss',
            'owner_password': 'Str0ng-pass', 'staff_logins': True, 'first_period': '2026-12-01'}
    check('empty system reports first run', c.get('/api/setup/status').json() == {'first_run': True})
    check('setup options open without signing in on a first run', c.get('/api/setup/options').status_code == 200)
    check('nobody can sign in yet', c.post('/api/login', json={'username': 'owner', 'password': 'demo123'}).status_code == 401)
    for patch, why in [({'owner_username': 'a b'}, 'username with a space'), ({'owner_username': 'ab'}, 'username too short'),
                       ({'owner_password': 'short'}, 'password under 8'), ({'owner_password': 'boss'.ljust(8, 'x'), 'owner_username': 'bossxxxx'}, 'password = username'),
                       ({'owner_username': 'till1'}, 'username taken by a sample staff login'), ({'name': ''}, 'no company name'),
                       ({'accounting_method': 'cash'}, 'cash accounting')]:
        r = c.post('/api/setup/first', json={**body, **patch})
        check(f'refused: {why}', r.status_code == 400, r.text)
    check('nothing created by refused attempts', c.get('/api/setup/status').json()['first_run'])
    r = c.post('/api/setup/first', json=body)
    check('first run creates the company and the owner', r.status_code == 200 and r.json()['token'] and r.json()['user']['role'] == 'admin', r.text)
    check('username stored in lower case', r.json()['user']['username'] == 'boss')
    H = {'Authorization': 'Bearer ' + r.json()['token']}
    me = c.get('/api/me', headers=H).json()
    check('the returned token signs the owner straight in', me['user']['full_name'] == 'Hajah Boss' and [x['name'] for x in me['companies']] == ['Kedai Contoh Sdn Bhd'])
    check('till sells for the new company', me['pos_company_id'] == me['companies'][0]['id'])
    check('no longer a first run', c.get('/api/setup/status').json() == {'first_run': False})
    check('second first-run attempt refused', c.post('/api/setup/first', json={**body, 'name': 'Takeover Sdn Bhd', 'owner_username': 'intruder'}).status_code == 409)
    check('setup options now need a sign-in', c.get('/api/setup/options').status_code == 401)
    check('owner signs in with the chosen password', c.post('/api/login', json={'username': 'BOSS', 'password': 'Str0ng-pass', 'portal': 'admin'}).status_code == 200)
    check('wrong password refused', c.post('/api/login', json={'username': 'boss', 'password': 'demo123'}).status_code == 401)
    check('sample staff logins work on their pages', all(c.post('/api/login', json={'username': u, 'password': 'demo123', 'portal': p}).status_code == 200
                                                       for u, p in [('books', 'admin'), ('ali', 'sales'), ('till1', 'pos')]))
    check('owner can set up a second company', c.post('/api/companies', headers=H, json={'name': 'Second Co', 'chart_method': 'copy', 'copy_from': me['companies'][0]['id']}).status_code == 200)
    # without sample staff
    with tx() as cur: cur.execute("TRUNCATE app_user, company, account, audit_log RESTART IDENTITY CASCADE")
    r = c.post('/api/setup/first', json={**body, 'staff_logins': False})
    check('without sample staff only the owner login exists', r.status_code == 200 and c.post('/api/login', json={'username': 'books', 'password': 'demo123'}).status_code == 401, r.text)
    passed = sum(1 for _, ok, _ in R if ok)
    for n, ok, d in R: print(f"  {'PASS' if ok else 'FAIL'}  {n}" + (f"\n        -> {d}" if not ok else ''))
    print(f'\n{passed}/{len(R)} passed, {len(R) - passed} failed')
finally:
    import db; db  # noqa
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
