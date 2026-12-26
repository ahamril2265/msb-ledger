"""Whole-system backup, restore and reset (owner only, from Settings).

A backup is one JSON file holding every row of every table, so it can be restored on this server or another one
(e.g. local PostgreSQL <-> Neon). Restore and reset replace everything in one transaction: if anything fails,
nothing changes."""
import datetime
from decimal import Decimal
from psycopg.types.json import Jsonb

FORMAT = 'msb-ledger-backup'
NOT_KEPT = {'user_session', 'known_device'}          # open sign-ins and remembered browsers are never written to a backup, nor read from one
# about this server rather than the books: neither wiped by a reset or restore, nor part of a backup
KEPT_HERE = {'login_attempt', 'system_log', 'rate_limit', 'schema_version'}
VERSION = 1


def tables(cur):
    """All app tables, ordered so every table comes after the tables it references."""
    names = [r['tablename'] for r in cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall()]
    deps = {n: set() for n in names}
    for r in cur.execute("""SELECT c.conrelid::regclass::text child, c.confrelid::regclass::text parent FROM pg_constraint c
                            JOIN pg_namespace n ON n.oid=c.connamespace WHERE c.contype='f' AND n.nspname='public'""").fetchall():
        if r['child'] in deps and r['parent'] in deps and r['child'] != r['parent']:
            deps[r['child']].add(r['parent'])
    order, done = [], set()
    while len(order) < len(names):
        ready = [n for n in names if n not in done and deps[n] <= done]
        if not ready: raise RuntimeError('Circular references between tables.')
        for n in ready: order.append(n); done.add(n)
    return order


def _self_refs(cur, table):
    """Columns that point back into the same table (e.g. account.parent_id): restored in a second pass."""
    return [r['attname'] for r in cur.execute("""SELECT a.attname FROM pg_constraint c JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum = ANY(c.conkey)
                                                 WHERE c.contype='f' AND c.conrelid=%s::regclass AND c.confrelid=c.conrelid""", (table,)).fetchall()]


def _json(v):
    if isinstance(v, Decimal): return str(v)
    if isinstance(v, (datetime.date, datetime.datetime, datetime.time)): return v.isoformat()
    if isinstance(v, datetime.timedelta): return str(v)
    return v


def dump(cur):
    out = {'format': FORMAT, 'version': VERSION, 'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'tables': {}}
    for t in tables(cur):
        if t in NOT_KEPT | KEPT_HERE: continue
        out['tables'][t] = [{k: _json(v) for k, v in r.items()} for r in cur.execute(f'SELECT * FROM "{t}" ORDER BY 1').fetchall()]
    out['summary'] = {
        'companies': [r['name'] for r in out['tables'].get('company', [])],
        'logins': len(out['tables'].get('app_user', [])),
        'documents': len(out['tables'].get('document', [])),
    }
    return out


def wipe(cur):
    names = [t for t in tables(cur) if t not in KEPT_HERE]
    cur.execute('TRUNCATE ' + ', '.join(f'"{t}"' for t in names) + ' CASCADE')
    for t, c, seq in _serials(cur):          # (RESTART IDENTITY would need the owner's database login)
        if t in names: cur.execute("SELECT setval(%s, 1, false)", (seq,))


def _serials(cur):
    """(table, column, sequence) of every numbered column, read in a way that also works for a login that doesn't own the tables."""
    return [(r['t'], r['c'], r['seq']) for r in cur.execute("""SELECT k.relname t, a.attname c, pg_get_serial_sequence(quote_ident(k.relname), a.attname) seq
        FROM pg_class k JOIN pg_attribute a ON a.attrelid=k.oid AND a.attnum > 0 AND NOT a.attisdropped
        WHERE k.relnamespace='public'::regnamespace AND k.relkind='r' AND pg_get_serial_sequence(quote_ident(k.relname), a.attname) IS NOT NULL""").fetchall()]


def load(cur, data):
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('tables'), dict):
        raise ValueError('This is not an MSB Ledger backup file.')
    if data.get('version') != VERSION:
        raise ValueError(f"This backup is format version {data.get('version')}; this server reads version {VERSION}.")
    order = tables(cur)
    unknown = set(data['tables']) - set(order)
    if unknown: raise ValueError(f"The backup has tables this server doesn't know: {', '.join(sorted(unknown))}.")
    if not data['tables'].get('app_user'): raise ValueError('The backup has no logins, so nobody could sign in after restoring it.')
    wipe(cur)
    counts = {}
    for t in order:
        rows = data['tables'].get(t) or []
        if not rows or t in NOT_KEPT | KEPT_HERE: continue
        cols_db = {r['column_name']: r['data_type'] for r in cur.execute(
            "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (t,)).fetchall()}
        cols = [c for c in rows[0] if c in cols_db]          # a backup from an older version may lack newer columns (they get defaults)
        later = [c for c in _self_refs(cur, t) if c in cols]
        sql = f'INSERT INTO "{t}" ({", ".join(chr(34) + c + chr(34) for c in cols)}) VALUES ({", ".join(["%s"] * len(cols))})'
        vals = []
        for r in rows:
            vals.append([None if c in later else (Jsonb(r.get(c)) if cols_db[c] in ('json', 'jsonb') and r.get(c) is not None else r.get(c)) for c in cols])
        cur.executemany(sql, vals)
        for c in later:
            pk = cols[0]
            cur.executemany(f'UPDATE "{t}" SET "{c}"=%s WHERE "{pk}"=%s', [(r[c], r[pk]) for r in rows if r.get(c) is not None])
        counts[t] = len(rows)
    import engine
    # serial ids continue after the restored rows
    for t, c, seq in _serials(cur):
        if t not in KEPT_HERE: cur.execute(f'SELECT setval(%s, coalesce((SELECT max("{c}") FROM "{t}"), 0) + 1, false)', (seq,))
    engine.ensure_locations(cur)          # an older backup has no stock locations
    return counts


def delete_company(cur, company_id):
    """Remove one company and everything that belongs to it, leaving other companies and the logins untouched.
    Child rows without a company column (document lines, payments, pack sizes, order lines) go with their parent."""
    order = tables(cur)
    owned = {r['table_name'] for r in cur.execute("""SELECT table_name FROM information_schema.columns
                                                     WHERE table_schema='public' AND column_name='company_id'""").fetchall()}
    for t in order:                                   # rows pointing at other rows of the same table: unlink first
        if t in owned:
            for c in _self_refs(cur, t):
                cur.execute(f'UPDATE "{t}" SET "{c}"=NULL WHERE company_id=%s', (company_id,))
    counts = {}
    for t in reversed(order):                         # children before parents
        if t in owned:
            counts[t] = cur.execute(f'DELETE FROM "{t}" WHERE company_id=%s', (company_id,)).rowcount
    counts['company'] = cur.execute('DELETE FROM company WHERE id=%s', (company_id,)).rowcount
    return counts
