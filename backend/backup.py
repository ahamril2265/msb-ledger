"""Backup, restore and reset (owner only, from Settings).

A backup is one JSON file holding every row that belongs to one owner: their companies, everything in them, and their logins.
It can be restored on this server or another one (e.g. local PostgreSQL <-> Neon). Restore and reset replace only that
owner's data, in one transaction: if anything fails, nothing changes, and other owners' companies are never touched."""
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


def _belongs(cur):
    """How each table's rows are tied to a company or a login: table -> f(company ids, login ids) giving (condition, values).
    Rows without a company column (document lines, payments, pack sizes, order lines) go with the row they are deleted with."""
    owned = {r['table_name'] for r in cur.execute("""SELECT table_name FROM information_schema.columns
                                                     WHERE table_schema='public' AND column_name='company_id'""").fetchall()}
    parent = {r['child']: (r['col'], r['parent']) for r in cur.execute("""SELECT c.conrelid::regclass::text child, a.attname col, c.confrelid::regclass::text parent
        FROM pg_constraint c JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=c.conkey[1]
        WHERE c.contype='f' AND c.confdeltype='c' AND c.connamespace='public'::regnamespace""").fetchall()}

    def where(t):
        if t == 'app_user': return lambda cids, uids: ('id = ANY(%s)', [uids])
        if t == 'company': return lambda cids, uids: ('id = ANY(%s)', [cids])
        if t == 'audit_log': return lambda cids, uids: ('(company_id = ANY(%s) OR user_id = ANY(%s))', [cids, uids])     # some entries are about a login, not a company
        if t in owned: return lambda cids, uids: ('company_id = ANY(%s)', [cids])
        if t not in parent: raise RuntimeError(f'Table {t} is not tied to a company or a login, so it cannot be backed up or deleted safely.')
        col, up = parent[t]
        def through(cids, uids):
            cond, vals = where(up)(cids, uids)
            return f'"{col}" IN (SELECT id FROM "{up}" WHERE {cond})', vals
        return through
    return {t: where(t) for t in tables(cur) if t not in NOT_KEPT | KEPT_HERE}


def _of_owner(cur, owner_id):
    return ([r['id'] for r in cur.execute('SELECT id FROM company WHERE owner_id=%s ORDER BY id', (owner_id,)).fetchall()],
            [r['id'] for r in cur.execute('SELECT id FROM app_user WHERE id=%s OR owner_id=%s ORDER BY id', (owner_id, owner_id)).fetchall()])


def dump(cur, owner_id=None):
    """One owner's companies and logins (or, for the scripts on the office PC, the whole database)."""
    out = {'format': FORMAT, 'version': VERSION, 'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'tables': {}}
    ids = _of_owner(cur, owner_id) if owner_id else None
    for t, where in _belongs(cur).items():
        cond, vals = where(*ids) if ids else ('true', [])
        out['tables'][t] = [{k: _json(v) for k, v in r.items()} for r in cur.execute(f'SELECT * FROM "{t}" WHERE {cond} ORDER BY 1', vals).fetchall()]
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


def _check(cur, data):
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('tables'), dict):
        raise ValueError('This is not an MSB Ledger backup file.')
    if data.get('version') != VERSION:
        raise ValueError(f"This backup is format version {data.get('version')}; this server reads version {VERSION}.")
    unknown = set(data['tables']) - set(tables(cur))
    if unknown: raise ValueError(f"The backup has tables this server doesn't know: {', '.join(sorted(unknown))}.")
    users, companies = data['tables'].get('app_user'), data['tables'].get('company') or []
    if not users: raise ValueError('The backup has no logins, so nobody could sign in after restoring it.')
    if any('owner_id' in r for r in users + companies):
        owners = {u['id'] for u in users if u.get('role') == 'admin'}
        if any((u.get('role') == 'admin') != (u.get('owner_id') is None) or u.get('owner_id') not in owners | {None} for u in users) or any(c.get('owner_id') not in owners for c in companies):
            raise ValueError("This backup is damaged or was changed: its companies and logins don't match their owner.")
        return
    # made before every company had its own owner: the first owner gets the companies and the staff (same rule as migrations.sql)
    owners = sorted((u for u in users if u.get('role') == 'admin'), key=lambda u: (not u.get('active', True), u['id']))
    if not owners: raise ValueError('The backup has no owner login, so nobody could manage its companies after restoring it.')
    for u in users:
        if u['role'] == 'admin' and u is not owners[0]: u['role'] = 'bookkeeper'
        u['owner_id'] = None if u['role'] == 'admin' else owners[0]['id']
    for c in companies: c['owner_id'] = owners[0]['id']


def load(cur, data):
    """Replace the whole database with a backup (an empty system, or the scripts on the office PC)."""
    _check(cur, data)
    wipe(cur)
    return _insert(cur, data)


def load_for(cur, data, owner_id):
    """Replace one owner's companies and logins with a backup, leaving other owners alone. Returns the counts, and any
    usernames that had to change because another owner's people already use them."""
    _check(cur, data)
    if sum(u['role'] == 'admin' for u in data['tables']['app_user']) != 1:
        raise ValueError('This backup holds the companies of several owners, so it can only be opened on an empty system.')
    _closed(cur, data)
    delete_owner(cur, owner_id)
    if not cur.execute('SELECT 1 FROM app_user LIMIT 1').fetchone(): return load(cur, data), {}
    _renumber(cur, data)
    renamed = _rename(cur, data)
    return _insert(cur, data), renamed


def _foreign_keys(cur):
    return [(r['t'], r['c'], r['up']) for r in cur.execute("""SELECT c.conrelid::regclass::text t, a.attname c, c.confrelid::regclass::text up FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=c.conkey[1] WHERE c.contype='f' AND c.connamespace='public'::regnamespace""").fetchall()]


def _closed(cur, data):
    """Every record in the file may only point at records in the same file. Otherwise an edited backup could attach documents,
    or a login, to another owner's company."""
    bad = ValueError('This backup is damaged or was changed: some of its records point at something that is not in the file.')
    rows = {t: data['tables'].get(t) or [] for t in _belongs(cur)}
    try:
        ids = {t: {r['id'] for r in rs if 'id' in r} for t, rs in rows.items()}
        if any(type(i) is not int or i < 1 for t in ids for i in ids[t]): raise bad
        for t, c, up in _foreign_keys(cur) + [('doc_sequence', 'company_id', 'company')]:
            if any(r.get(c) is not None and r[c] not in ids[up] for r in rows.get(t, [])): raise bad
        for r in rows['audit_log']:                    # may name a company deleted long ago; that number can mean something else here
            if r.get('company_id') not in ids['company']: r['company_id'] = None
    except (KeyError, TypeError, AttributeError):
        raise bad


def _renumber(cur, data):
    """A backup from another server may use record numbers that belong to someone else here: then move all of its numbers up
    by the same amount, past everything in use, so its records still point at each other and at nobody else's."""
    numbered = {t for t, c, _ in _serials(cur) if c == 'id'} - NOT_KEPT - KEPT_HERE
    clash = any(cur.execute(f'SELECT 1 FROM "{t}" WHERE id = ANY(%s) LIMIT 1', ([r['id'] for r in data['tables'].get(t) or []],)).fetchone() for t in numbered)
    if not clash: return
    up = max(cur.execute(f'SELECT coalesce(max(id), 0) m FROM "{t}"').fetchone()['m'] for t in numbered)
    links = {(t, 'id') for t in numbered} | {('audit_log', 'company_id'), ('audit_log', 'entity_id'), ('doc_sequence', 'company_id')}      # the last three are not foreign keys
    links |= {(t, c) for t, c, _ in _foreign_keys(cur)}
    for t, c in links:
        for r in data['tables'].get(t) or []:
            if r.get(c): r[c] += up


def _rename(cur, data):
    """Usernames and company codes are unique across the whole system: give the ones already taken a number at the end."""
    def free(table, col, rows):
        used = {r[col] for r in cur.execute(f'SELECT {col} FROM {table}').fetchall()}; mine = {r[col] for r in rows}; out = {}
        for r in rows:
            was, n = r[col], 2
            if was not in used: continue
            while f'{was[:27]}{n}' in used | mine: n += 1
            r[col] = out[was] = f'{was[:27]}{n}'; mine.add(r[col])
        return out
    free('company', 'code', data['tables'].get('company') or [])
    return free('app_user', 'username', data['tables']['app_user'])


def _insert(cur, data):
    order = tables(cur)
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
        if t not in KEPT_HERE: cur.execute(f'SELECT setval(%s, greatest(coalesce((SELECT max("{c}") FROM "{t}"), 0) + 1, (SELECT last_value FROM {seq})), false)', (seq,))
    engine.ensure_locations(cur)          # an older backup has no stock locations
    return counts


def _delete(cur, cids, uids):
    """Remove these companies with everything in them, and these logins."""
    order, belongs, counts = tables(cur), _belongs(cur), {}
    for t in order:                                   # rows pointing at other rows of the same table: unlink first
        if t in belongs:
            cond, vals = belongs[t](cids, uids)
            for c in _self_refs(cur, t): cur.execute(f'UPDATE "{t}" SET "{c}"=NULL WHERE {cond}', vals)
    for t in reversed(order):                         # children before parents
        if t in belongs:
            cond, vals = belongs[t](cids, uids)
            counts[t] = cur.execute(f'DELETE FROM "{t}" WHERE {cond}', vals).rowcount
    return counts


def delete_company(cur, company_id):
    """Remove one company and everything that belongs to it, leaving other companies and the logins untouched."""
    return _delete(cur, [company_id], [])


def delete_owner(cur, owner_id):
    """Remove an owner, their staff logins and their companies. With nobody left, the system is as new."""
    counts = _delete(cur, *_of_owner(cur, owner_id))
    if not cur.execute('SELECT 1 FROM app_user LIMIT 1').fetchone(): wipe(cur)
    return counts
