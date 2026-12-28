"""Bring the database up to date, and create the limited login the live site should use.
usage:  python migrate.py              apply migrations.sql (safe to repeat)
        python migrate.py --app-role   also create the login "msb_app" (or give it a new password) and put its connection
                                       string on the clipboard, ready to paste into Vercel as DATABASE_URL
Run it on the office PC with DATABASE_URL set to the owner's DIRECT Neon connection string.

With the owner's connection string the app applies migrations by itself. With the limited login it can read and write
rows but not change, add or drop tables, so after an update that changes the database, run this first."""
import hashlib, os, secrets, sys
from urllib.parse import quote
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from db import DSN, one, tx

APP_ROLE = os.environ.get('MSB_APP_ROLE', 'msb_app')
_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'migrations.sql')


class OutOfDate(Exception):
    pass


def _script():
    text = open(_FILE, encoding='utf-8').read().replace('\r\n', '\n')
    return text, hashlib.sha256(text.encode()).hexdigest()


def grant(cur):
    """What the limited login may do: rows, not tables. The record of resets and restores it can only add to."""
    if not one(cur, "SELECT 1 FROM pg_roles WHERE rolname=%s", APP_ROLE): return
    r = sql.Identifier(APP_ROLE)
    for q in ("REVOKE CREATE ON SCHEMA public FROM PUBLIC", "GRANT USAGE ON SCHEMA public TO {}",
              "GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public TO {}", "GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {}",
              "REVOKE UPDATE, DELETE, TRUNCATE ON system_log FROM {}", "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON schema_version FROM {}"):
        cur.execute(sql.SQL(q).format(r))


def apply(cur):
    text, version = _script()
    cur.execute("SELECT pg_advisory_xact_lock(724001)")          # two cold starts must not upgrade at the same moment
    cur.execute(text)
    cur.execute("DELETE FROM schema_version"); cur.execute("INSERT INTO schema_version(hash) VALUES (%s)", (version,))
    grant(cur)


def one_owner(cur):
    """For the scripts that fill a database directly: companies and staff without an owner go to the first owner login."""
    cur.execute("""WITH o AS (SELECT id FROM app_user WHERE role='admin' ORDER BY active DESC, id LIMIT 1), c AS (UPDATE company SET owner_id=o.id FROM o WHERE owner_id IS NULL)
                   UPDATE app_user u SET owner_id=o.id FROM o WHERE u.owner_id IS NULL AND u.role<>'admin'""")


def ensure(cur):
    """At startup: nothing to do if this version was applied; otherwise apply it, if this login owns the tables."""
    if one(cur, "SELECT to_regclass('schema_version') t")['t'] and one(cur, "SELECT 1 FROM schema_version WHERE hash=%s", _script()[1]): return
    if not one(cur, "SELECT pg_has_role(current_user, relowner, 'USAGE') ok FROM pg_class WHERE oid = to_regclass('app_user')")['ok']: raise OutOfDate()
    apply(cur)


def app_url(password):
    d = conninfo_to_dict(DSN); host = d.get('host', 'localhost'); first, _, rest = host.partition('.')
    if host.endswith('.neon.tech') and not first.endswith('-pooler'): host = f'{first}-pooler.{rest}'
    port = f":{d['port']}" if d.get('port') and d['port'] != '5432' else ''
    return f"postgresql://{APP_ROLE}:{quote(password, safe='')}@{host}{port}/{d.get('dbname', '')}" + ('' if host in ('localhost', '127.0.0.1') else '?sslmode=verify-full')


def make_role(cur, password):
    known = one(cur, "SELECT 1 FROM pg_roles WHERE rolname=%s", APP_ROLE)
    cur.execute(sql.SQL(('ALTER' if known else 'CREATE') + " ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(APP_ROLE), sql.Literal(password)))
    grant(cur)


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--app-role']): sys.exit(__doc__)
    pw = secrets.token_urlsafe(32)
    with tx() as cur:
        apply(cur)
        if sys.argv[1:]: make_role(cur, pw)
    print('The database is up to date.')
    if sys.argv[1:]:
        import subprocess
        try:
            subprocess.run(['clip.exe'], input=app_url(pw).encode(), check=True)
            print(f'The connection string of the limited login "{APP_ROLE}" is on your clipboard (not shown here).\n'
                  'In Vercel: Settings > Environment Variables > DATABASE_URL: paste, save, redeploy. Then copy something else.')
        except Exception:
            sys.exit('Could not reach the clipboard. Run this on the Windows office PC.')
