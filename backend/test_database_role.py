"""M6 + M7: the app running on the limited database login, TLS to a remote database, and the record that survives a reset.
Uses a scratch database and a scratch login, created and dropped here.   Run:  python test_database_role.py"""
import os, subprocess, sys
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB, ROLE = 'msb_role_check', 'msb_app_check'
pg = lambda tool, *a: subprocess.run([os.path.join(PG, tool), '-h', 'localhost', '-p', '5434', '-U', 'msb', *a], check=True, capture_output=True)
pg('dropdb.exe', '--if-exists', '--force', DB); pg('createdb.exe', DB)
OWNER, APP = (f'host=localhost port=5434 user={u} dbname={DB}' for u in ('msb', ROLE))
os.environ.pop('DATABASE_URL', None); os.environ.update(MSB_DSN=OWNER, MSB_APP_ROLE=ROLE)
import psycopg
import testkit as kit
import db, main, migrate
from db import tx, one, all_
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:300]))


def denied(q):
    try:
        with tx() as cur: cur.execute(q)
        return False
    except psycopg.errors.InsufficientPrivilege: return True


def run():
    with tx() as cur:
        cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'schema.sql')).read())
        migrate.apply(cur); migrate.make_role(cur, 'only-for-this-scratch-database')
    db.DSN = APP                                    # from here on the app is the limited login
    c = kit.client(main.app)
    with tx() as cur: me = one(cur, "SELECT current_user u, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user")
    check('the app is not an owner or superuser', me['u'] == ROLE and not (me['rolsuper'] or me['rolcreatedb'] or me['rolcreaterole']), me)
    r = c.post('/api/setup/sample'); check('it can load the sample company', r.status_code == 200, r.text)
    kit.set_passwords(); kit.enrol('owner'); O = kit.sign_in(c, 'owner'); cos = c.get('/api/me', headers=O).json()['companies']
    P = {**O, 'X-Company': str(cos[0]['id'])}
    with tx() as cur:
        cu = one(cur, "SELECT id FROM customer WHERE company_id=%s LIMIT 1", cos[0]['id'])['id']; it = one(cur, "SELECT id FROM item WHERE company_id=%s AND qty_on_hand > 5 LIMIT 1", cos[0]['id'])['id']
    r = c.post('/api/documents', headers=P, json={'doc_type': 'IV', 'doc_date': '2026-12-20', 'customer_id': cu, 'post': True, 'lines': [{'item_id': it, 'qty': 1, 'unit_price': 5}]})
    check('it can sell', r.status_code == 200, r.text)
    r = c.post('/api/users', headers=O, json={'username': 'extra', 'full_name': 'E', 'role': 'sales'}); check('it can create a login', r.status_code == 200, r.text)
    r = c.post('/api/users', headers=O, json={'username': 'mistake', 'full_name': 'M', 'role': 'sales'}); r = c.delete(f"/api/users/{r.json()['id']}", headers=O); check('...and delete an unused one', r.status_code == 200, r.text)
    b = c.get('/api/admin/backup', headers=O); check('it can make a backup', b.status_code == 200, b.text[:200])
    data = b.json(); check('sign-in records and system records stay out of backups', not {'login_attempt', 'system_log', 'rate_limit', 'schema_version', 'user_session', 'known_device'} & set(data['tables']))
    check('it can delete a company', c.post('/api/company/delete', headers={**O, 'X-Company': str(cos[1]['id'])}, json={'confirm_name': cos[1]['name']}).status_code == 200)
    r = c.post('/api/admin/restore', headers=O, json=data); check('it can restore', r.status_code == 200, r.text)
    kit.enrol('owner'); O = kit.sign_in(c, 'owner'); check('...with every company back', len(c.get('/api/me', headers=O).json()['companies']) == len(cos))
    r = c.post('/api/users', headers=O, json={'username': 'extra2', 'full_name': 'E', 'role': 'sales'}); check('...and new rows continue after the restored ones', r.status_code == 200, r.text)
    # what it can't do
    for what, q in {'add a table': 'CREATE TABLE x (a int)', 'change a table': 'ALTER TABLE app_user ADD COLUMN x int', 'drop a table': 'DROP TABLE audit_log', 'create a login': 'CREATE ROLE evil_check',
                    'rewrite the system record': "UPDATE system_log SET username='nobody'", 'erase the system record': 'DELETE FROM system_log', 'empty the system record': 'TRUNCATE system_log', 'pretend a migration ran': "INSERT INTO schema_version(hash) VALUES ('x')"}.items():
        check(f"it can't {what}", denied(q))
    # a newer version of the app before migrate.py was run
    real = migrate._script; migrate._script = lambda: ('', 'newer'); main._SCHEMA_OK = False
    r = c.get('/api/setup/status'); check('an app newer than the database says what to run', r.status_code == 503 and 'migrate.py' in r.text, r.text)
    migrate._script = real; check('...and works once that is done', c.get('/api/setup/status').status_code == 200)
    # reset
    r = c.post('/api/admin/reset', headers=O, json={'confirm': 'RESET'}); check('it can reset everything', r.status_code == 200 and c.get('/api/setup/status').json()['first_run'], r.text)
    with tx() as cur:
        log = all_(cur, "SELECT username, action, detail FROM system_log ORDER BY id"); n = one(cur, "SELECT count(*) n FROM login_attempt WHERE username='owner'")['n']
        left = {t: one(cur, f'SELECT count(*) n FROM {t}')['n'] for t in ('app_user', 'company', 'document', 'audit_log', 'user_session', 'known_device')}
    check('...and nothing of the business is left', not any(left.values()), left)
    check('backup, restore and reset stay on record, with who did it', [(x['username'], x['action']) for x in log] == [(None, 'load_sample'), ('owner', 'backup'), ('owner', 'restore'), ('owner', 'reset')], log)
    check('...with what was there', len(log[-1]['detail']['companies']) == len(cos) and log[-1]['detail']['documents'] > 0, log[-1])
    check('sign-in records survive too', n >= 2, n)
    r = c.post('/api/start/create', json={'name': 'Fresh Co', 'industry': 'retail', 'owner_username': 'boss', 'owner_password': 'violet kettle marching 9'})
    check('a new company can be set up afterwards, numbered from 1', r.status_code == 200 and r.json()['id'] == 1, r.text)
    # TLS
    v = db.tls('postgresql://u:p@db.example.com/x?sslmode=disable')
    check('a remote database must prove its identity, whatever the connection string says', v['sslmode'] == 'verify-full' and os.path.isfile(v['sslrootcert']), v)
    check('...the one on this PC need not', db.tls(OWNER) == {} and db.tls('postgresql://u@127.0.0.1/x') == {})
    try: psycopg.connect(OWNER, connect_timeout=5, **v).close(); e = ''
    except psycopg.OperationalError as x: e = str(x)
    check('...and a server that can\'t is refused', 'SSL' in e, e)
    db_ = migrate.DSN; migrate.DSN = 'postgresql://o:p@ep-a-1.ap-southeast-1.aws.neon.tech/neondb?sslmode=require'
    check('the limited connection string points at the pooled address', migrate.app_url('a/b').startswith(f'postgresql://{ROLE}:a%2Fb@ep-a-1-pooler.ap-southeast-1.aws.neon.tech/neondb?'), migrate.app_url('a/b')); migrate.DSN = db_


try: run()
finally:
    pg('dropdb.exe', '--if-exists', '--force', DB); pg('psql.exe', '-d', 'postgres', '-qc', f'DROP ROLE IF EXISTS {ROLE}')
    for n, ok, d in R:
        if not ok: print('  FAIL', n, '\n        ->', d)
print(f'{sum(ok for _, ok, _ in R)}/{len(R)} passed, {sum(not ok for _, ok, _ in R)} failed')
sys.exit(any(not ok for _, ok, _ in R))
