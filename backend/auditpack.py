"""Audit pack: the period's financial reports in one bundle, which the owner can annotate and adjust before issuing it.

Every report is built in the same shape, so one editor, one PDF writer and one Excel writer handle them all:
  {key, title, subtitle, editable, columns: [{key, label, kind: 'text'|'money'|'qty'|'date'}],
   rows: [{key, kind: 'heading'|'line'|'total'|'grand'|'note', label, cells: {col: value}, edited: {col: original}}], warnings: [...]}

Edits (owner only, stored on the pack as JSON):
  titles  {report: text}             notes   {report: text}
  labels  {"report|row": text}       hidden  ["report|row", ...]        (only lines that are all zero)
  values  {"report|row|col": {"value": "123.45", "reason": "...", "by": "...", "at": "..."}}
Figures can be changed on line rows of the statements; totals are always recomputed from the lines shown, so an edited pack
still adds up, and every changed figure is marked and listed with its original value in the Schedule of edits."""
import datetime
from decimal import Decimal
from db import one, all_, D, r2
import reports

ZERO = Decimal(0)
REPORTS = [  # key, title, editable figures?
    ('pl', 'Profit and loss statement', True),
    ('bs', 'Balance sheet', True),
    ('tb', 'Trial balance', True),
    ('debtors', 'Debtors ageing (who owes us)', True),
    ('creditors', 'Creditors ageing (what we owe)', True),
    ('stock', 'Stock valuation', True),
    ('gl', 'General ledger', False),
    ('journals', 'Journal entries in the period', False),
    ('trail', 'Audit trail (changes in the period)', False),
]
TITLE = {k: t for k, t, _ in REPORTS}
EDITABLE = {k for k, _, e in REPORTS if e}


def fmt_date(d):
    return d.strftime('%d %b %Y') if isinstance(d, (datetime.date, datetime.datetime)) else str(d)


def prior(d_from, d_to):
    """The same period one year earlier (for the comparison column)."""
    def back(d):
        try: return d.replace(year=d.year - 1)
        except ValueError: return d.replace(year=d.year - 1, day=28)
    return back(d_from), back(d_to)


# ---------------------------------------------------------------- report builders (figures straight from the ledger)
def _line(key, label, **cells): return {'key': key, 'kind': 'line', 'label': label, 'cells': cells}
def _head(key, label): return {'key': key, 'kind': 'heading', 'label': label, 'cells': {}}
def _total(key, label, kind='total', sum_of=None, formula=None):
    r = {'key': key, 'kind': kind, 'label': label, 'cells': {}}
    if sum_of: r['sum_of'] = sum_of           # sum of the line rows whose key starts with this
    if formula: r['formula'] = formula        # e.g. 't-income - t-cogs'
    return r


def build_pl(cur, cid, f, t, compare):
    cur_pl = reports.profit_loss(cur, [cid], date_from=f, date_to=t)
    pf, pt = prior(f, t)
    prev_pl = reports.profit_loss(cur, [cid], date_from=pf, date_to=pt) if compare else None
    cols = [{'key': 'label', 'label': 'Account', 'kind': 'text'}, {'key': 'cur', 'label': f'{fmt_date(f)} to {fmt_date(t)}', 'kind': 'money'}]
    if compare: cols.append({'key': 'prev', 'label': f'{fmt_date(pf)} to {fmt_date(pt)}', 'kind': 'money'})
    rows = []
    for sec, title, sign in (('income', 'Income', 1), ('cogs', 'Cost of sales', -1), ('expense', 'Expenses', -1)):
        rows.append(_head(f'h-{sec}', title))
        accs = {}
        for r in cur_pl[sec]: accs.setdefault(r['code'], {'name': r['name'], 'cur': ZERO, 'prev': ZERO})['cur'] += D(r['amount']) * sign
        for r in (prev_pl[sec] if prev_pl else []): accs.setdefault(r['code'], {'name': r['name'], 'cur': ZERO, 'prev': ZERO})['prev'] += D(r['amount']) * sign
        for code in sorted(accs):
            a = accs[code]; cells = {'cur': r2(a['cur'])}
            if compare: cells['prev'] = r2(a['prev'])
            rows.append(_line(f'{sec}-{code}', f'{code}  {a["name"]}', **cells))
        rows.append(_total(f't-{sec}', f'Total {title.lower()}', sum_of=f'{sec}-'))
        if sec == 'cogs': rows.append(_total('gross', 'Gross profit', 'grand', formula='t-income - t-cogs'))
    rows.append(_total('net', 'Net profit', 'grand', formula='gross - t-expense'))
    return cols, rows


def build_bs(cur, cid, t, compare):
    now = reports.balance_sheet(cur, [cid], as_at=t)
    _, pt = prior(t, t)
    before = reports.balance_sheet(cur, [cid], as_at=pt) if compare else None
    cols = [{'key': 'label', 'label': 'Account', 'kind': 'text'}, {'key': 'cur', 'label': f'As at {fmt_date(t)}', 'kind': 'money'}]
    if compare: cols.append({'key': 'prev', 'label': f'As at {fmt_date(pt)}', 'kind': 'money'})
    rows = []
    for sec, title in (('assets', 'Assets'), ('liabilities', 'Liabilities'), ('equity', 'Equity')):
        rows.append(_head(f'h-{sec}', title))
        accs = {}
        for r in now[sec]: accs.setdefault(r['code'] or r['name'], {'name': r['name'], 'cur': ZERO, 'prev': ZERO})['cur'] += D(r['amount'])
        for r in (before[sec] if before else []): accs.setdefault(r['code'] or r['name'], {'name': r['name'], 'cur': ZERO, 'prev': ZERO})['prev'] += D(r['amount'])
        for code in sorted(accs, key=lambda c: (c == 'Current year profit', c)):
            a = accs[code]; cells = {'cur': r2(a['cur'])}
            if compare: cells['prev'] = r2(a['prev'])
            label = a['name'] if code in ('CUSTOMER', 'SUPPLIER') or not code[:1].isdigit() else f'{code}  {a["name"]}'
            rows.append(_line(f'{sec}-{code}', label, **cells))
        rows.append(_total(f't-{sec}', f'Total {title.lower()}', sum_of=f'{sec}-'))
    rows.append(_total('l-e', 'Liabilities + equity', 'grand', formula='t-liabilities + t-equity'))
    return cols, rows


def build_tb(cur, cid, t):
    tb = reports.trial_balance(cur, [cid], as_at=t)
    cols = [{'key': 'label', 'label': 'Account', 'kind': 'text'}, {'key': 'dr', 'label': 'Debit', 'kind': 'money'}, {'key': 'cr', 'label': 'Credit', 'kind': 'money'}]
    rows = [_line(f'a-{r["code"]}', f'{r["code"]}  {r["name"]}', dr=r2(D(r['debit'])), cr=r2(D(r['credit']))) for r in tb['rows']]
    rows.append(_total('total', 'Total', 'grand', sum_of='a-'))
    return cols, rows


def build_ageing(cur, cid, t, party):
    """Ageing as at the period end: invoices dated up to then, less payments dated up to then; days counted from the period end."""
    table, docs, sign = ('customer', ('IV', 'DN'), 1) if party == 'customer' else ('supplier', ('PI',), -1)
    col = f'{table}_id'
    cols = [{'key': 'label', 'label': 'Customer' if party == 'customer' else 'Supplier', 'kind': 'text'}] + \
           [{'key': k, 'label': l, 'kind': 'money'} for k, l in (('current', '0-30 days'), ('d30', '31-60'), ('d60', '61-90'), ('d90', 'Over 90'), ('bf', 'Brought forward / on account'), ('balance', 'Balance'))]
    rows = []
    for p in all_(cur, f"""SELECT x.id, x.code, x.name, (SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id=x.account_id AND g.entry_date <= %s) bal
                           FROM {table} x WHERE x.company_id=%s ORDER BY x.code""", t, cid):
        balance = r2(D(p['bal']) * sign)
        if balance == 0: continue
        b = {'current': ZERO, 'd30': ZERO, 'd60': ZERO, 'd90': ZERO}
        for d in all_(cur, f"""SELECT d.total - coalesce((SELECT sum(a.amount) FROM allocation a JOIN document r ON r.id=a.from_doc_id
                                   WHERE a.to_doc_id=d.id AND r.status='posted' AND r.doc_date <= %s), 0) outstanding, %s::date - d.doc_date days
                               FROM document d WHERE d.company_id=%s AND d.{col}=%s AND d.doc_type = ANY(%s) AND d.status='posted' AND d.doc_date <= %s""",
                       t, t, cid, p['id'], list(docs), t):
            if D(d['outstanding']) <= 0: continue
            k = 'current' if d['days'] <= 30 else 'd30' if d['days'] <= 60 else 'd60' if d['days'] <= 90 else 'd90'
            b[k] += D(d['outstanding'])
        rows.append(_line(f'p-{p["code"]}', f'{p["code"]}  {p["name"]}', **{k: r2(v) for k, v in b.items()}, bf=r2(balance - sum(b.values()))))
    for r in rows: r['formula_balance'] = True
    rows.append(_total('total', 'Total', 'grand', sum_of='p-'))
    return cols, rows


def build_stock(cur, cid, t):
    cols = [{'key': 'label', 'label': 'Item', 'kind': 'text'}, {'key': 'qty', 'label': 'Quantity', 'kind': 'qty'},
            {'key': 'unit', 'label': 'Unit', 'kind': 'text'}, {'key': 'value', 'label': 'Value', 'kind': 'money'}]
    rows = []
    for r in all_(cur, """SELECT i.code, i.description, i.base_uom, sum(m.qty) qty, sum(m.value) value FROM stock_move m JOIN item i ON i.id=m.item_id
                          WHERE m.company_id=%s AND m.move_date <= %s GROUP BY i.id ORDER BY i.code""", cid, t):
        if r2(D(r['value'])) == 0 and D(r['qty']) == 0: continue
        rows.append(_line(f'i-{r["code"]}', f'{r["code"]}  {r["description"]}', qty=D(r['qty']).quantize(Decimal('0.0001')), unit=r['base_uom'], value=r2(D(r['value']))))
    rows.append(_total('total', 'Total stock value', 'grand', sum_of='i-'))
    ledger = r2(D(one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id
                              WHERE g.company_id=%s AND a.special='STOCK' AND g.entry_date <= %s""", cid, t)['s']))
    return cols, rows, ledger


def build_gl(cur, cid, f, t):
    cols = [{'key': 'date', 'label': 'Date', 'kind': 'date'}, {'key': 'doc', 'label': 'Document', 'kind': 'text'}, {'key': 'label', 'label': 'Description', 'kind': 'text'},
            {'key': 'dr', 'label': 'Debit', 'kind': 'money'}, {'key': 'cr', 'label': 'Credit', 'kind': 'money'}, {'key': 'bal', 'label': 'Balance', 'kind': 'money'}]
    rows = []
    accounts = all_(cur, """SELECT a.id, a.code, a.name,
                              (SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id=a.id AND g.entry_date < %s) opening
                            FROM account a WHERE a.company_id=%s AND (EXISTS (SELECT 1 FROM gl_entry g WHERE g.account_id=a.id AND g.entry_date BETWEEN %s AND %s)
                              OR (SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id=a.id AND g.entry_date < %s) <> 0)
                            ORDER BY a.code""", f, cid, f, t, f)
    for a in accounts:
        bal = D(a['opening'])
        rows.append(_head(f'h-{a["code"]}', f'{a["code"]}  {a["name"]}'))
        rows.append({'key': f'o-{a["code"]}', 'kind': 'line', 'label': 'Opening balance', 'cells': {'date': fmt_date(f), 'doc': '', 'dr': None, 'cr': None, 'bal': r2(bal)}})
        for e in all_(cur, """SELECT g.id, g.entry_date, d.doc_no, coalesce(g.description, d.description, '') description, g.debit, g.credit
                              FROM gl_entry g JOIN document d ON d.id=g.document_id WHERE g.account_id=%s AND g.entry_date BETWEEN %s AND %s
                              ORDER BY g.entry_date, g.id""", a['id'], f, t):
            bal += D(e['debit']) - D(e['credit'])
            rows.append({'key': f'e-{e["id"]}', 'kind': 'line', 'label': e['description'],
                         'cells': {'date': fmt_date(e['entry_date']), 'doc': e['doc_no'], 'dr': r2(D(e['debit'])) or None, 'cr': r2(D(e['credit'])) or None, 'bal': r2(bal)}})
        rows.append({'key': f'c-{a["code"]}', 'kind': 'total', 'label': 'Closing balance', 'cells': {'date': fmt_date(t), 'doc': '', 'bal': r2(bal)}})
    return cols, rows


def build_journals(cur, cid, f, t):
    cols = [{'key': 'date', 'label': 'Date', 'kind': 'date'}, {'key': 'doc', 'label': 'Journal', 'kind': 'text'}, {'key': 'label', 'label': 'Account / description', 'kind': 'text'},
            {'key': 'dr', 'label': 'Debit', 'kind': 'money'}, {'key': 'cr', 'label': 'Credit', 'kind': 'money'}]
    rows = []
    for d in all_(cur, """SELECT d.id, d.doc_no, d.doc_date, d.doc_type, coalesce(d.description,'') description, u.full_name FROM document d
                          LEFT JOIN app_user u ON u.id=d.created_by WHERE d.company_id=%s AND d.doc_type IN ('JE','OB') AND d.status='posted'
                          AND d.doc_date BETWEEN %s AND %s ORDER BY d.doc_date, d.id""", cid, f, t):
        rows.append(_head(f'h-{d["id"]}', f'{d["doc_no"]}  {d["description"]}  (entered by {d["full_name"] or "import"})'))
        for e in all_(cur, """SELECT g.id, a.code, a.name, g.debit, g.credit FROM gl_entry g JOIN account a ON a.id=g.account_id
                              WHERE g.document_id=%s ORDER BY g.id""", d['id']):
            rows.append({'key': f'e-{e["id"]}', 'kind': 'line', 'label': f'{e["code"]}  {e["name"]}',
                         'cells': {'date': fmt_date(d['doc_date']), 'doc': d['doc_no'], 'dr': r2(D(e['debit'])) or None, 'cr': r2(D(e['credit'])) or None}})
    if not rows: rows.append({'key': 'none', 'kind': 'note', 'label': 'No journal entries in this period.', 'cells': {}})
    return cols, rows


def build_trail(cur, cid, f, t):
    cols = [{'key': 'date', 'label': 'When', 'kind': 'text'}, {'key': 'who', 'label': 'Who', 'kind': 'text'}, {'key': 'label', 'label': 'What', 'kind': 'text'}]
    rows = []
    for l in all_(cur, """SELECT l.id, l.at, l.entity, l.entity_id, l.action, u.full_name, d.doc_no FROM audit_log l
                          LEFT JOIN app_user u ON u.id=l.user_id LEFT JOIN document d ON l.entity='document' AND d.id=l.entity_id AND d.company_id=l.company_id
                          WHERE l.company_id=%s AND l.at::date BETWEEN %s AND %s ORDER BY l.at, l.id LIMIT 5000""", cid, f, t):
        what = f'{l["action"]} {l["doc_no"]}' if l['doc_no'] else f'{l["action"]} {l["entity"]}'
        rows.append({'key': f'l-{l["id"]}', 'kind': 'line', 'label': what, 'cells': {'date': l['at'].strftime('%d %b %Y %H:%M'), 'who': l['full_name'] or ''}})
    if not rows: rows.append({'key': 'none', 'kind': 'note', 'label': 'No recorded changes in this period.', 'cells': {}})
    return cols, rows


# ---------------------------------------------------------------- edits and totals
def _num(v):
    return D(v) if v not in (None, '') else None


def apply(report, edits, key):
    """Apply the owner's edits to one report, then recompute totals from the lines shown."""
    labels, hidden, values = edits.get('labels', {}), set(edits.get('hidden', [])), edits.get('values', {})
    money_cols = [c['key'] for c in report['columns'] if c['kind'] in ('money', 'qty')]
    for r in report['rows']:
        rk = f'{key}|{r["key"]}'
        if rk in labels and labels[rk].strip(): r['label_original'] = r['label']; r['label'] = labels[rk].strip()
        if r['kind'] == 'line' and key in EDITABLE:
            for c in money_cols:
                ov = values.get(f'{rk}|{c}')
                if ov is not None and ov.get('value') not in (None, ''):
                    r.setdefault('edited', {})[c] = r['cells'].get(c)
                    r['cells'][c] = r2(D(ov['value'])) if c != 'qty' else D(ov['value'])
        if rk in hidden and r['kind'] == 'line' and all(not _num(r['cells'].get(c)) for c in money_cols): r['hidden'] = True
    # ageing: the balance column follows the buckets
    if key in ('debtors', 'creditors'):
        for r in report['rows']:
            if r['kind'] == 'line':
                was = r['cells'].get('balance')
                r['cells']['balance'] = r2(sum((D(r['cells'].get(k) or 0) for k in ('current', 'd30', 'd60', 'd90', 'bf')), ZERO))
                if r.get('edited') and was is not None and r['cells']['balance'] != was and 'balance' not in r['edited']: r['balance_follows_edit'] = True
    # totals
    by_key = {r['key']: r for r in report['rows']}
    for r in report['rows']:
        if r['kind'] in ('total', 'grand') and r.get('sum_of'):
            pre = r.pop('sum_of')
            for c in money_cols:
                vals = [_num(x['cells'].get(c)) for x in report['rows'] if x['kind'] == 'line' and x['key'].startswith(pre)]
                r['cells'][c] = r2(sum((v for v in vals if v is not None), ZERO))
        elif r.get('formula'):
            a, op, b = r.pop('formula').split()
            for c in money_cols:
                x, y = _num(by_key[a]['cells'].get(c)) or ZERO, _num(by_key[b]['cells'].get(c)) or ZERO
                r['cells'][c] = r2(x - y if op == '-' else x + y)
    if key == 'stock':
        for r in report['rows']:
            if r['kind'] == 'grand': r['cells'].pop('qty', None)
    return report


def build(cur, pack):
    """All reports of a pack, with its edits applied (a finalised pack is served from its snapshot instead)."""
    cid, f, t, compare = pack['company_id'], pack['date_from'], pack['date_to'], pack['compare']
    edits = pack.get('edits') or {}
    out = []
    for key, title, editable in REPORTS:
        warnings = []
        if key == 'pl': cols, rows = build_pl(cur, cid, f, t, compare); sub = f'For the period {fmt_date(f)} to {fmt_date(t)}'
        elif key == 'bs': cols, rows = build_bs(cur, cid, t, compare); sub = f'As at {fmt_date(t)}'
        elif key == 'tb': cols, rows = build_tb(cur, cid, t); sub = f'As at {fmt_date(t)}'
        elif key == 'debtors': cols, rows = build_ageing(cur, cid, t, 'customer'); sub = f'As at {fmt_date(t)}, by invoice age'
        elif key == 'creditors': cols, rows = build_ageing(cur, cid, t, 'supplier'); sub = f'As at {fmt_date(t)}, by invoice age'
        elif key == 'stock': cols, rows, ledger = build_stock(cur, cid, t); sub = f'As at {fmt_date(t)}, weighted average cost'
        elif key == 'gl': cols, rows = build_gl(cur, cid, f, t); sub = f'Every ledger entry, {fmt_date(f)} to {fmt_date(t)}'
        elif key == 'journals': cols, rows = build_journals(cur, cid, f, t); sub = f'Manual journals and opening balances, {fmt_date(f)} to {fmt_date(t)}'
        else: cols, rows = build_trail(cur, cid, f, t); sub = f'Who created, posted, edited or cancelled what, {fmt_date(f)} to {fmt_date(t)}'
        rep = {'key': key, 'title': (edits.get('titles') or {}).get(key) or title, 'default_title': title, 'subtitle': sub, 'editable': editable,
               'columns': cols, 'rows': rows, 'note': (edits.get('notes') or {}).get(key, ''), 'warnings': warnings}
        apply(rep, edits, key)
        # checks shown on the report (so an edit that breaks the books is visible, never silent)
        g = {r['key']: r for r in rows}
        if key == 'bs':
            for c in ('cur', 'prev'):
                if c in g['t-assets']['cells'] and r2(D(g['t-assets']['cells'][c])) != r2(D(g['l-e']['cells'][c])):
                    warnings.append(f'Out of balance by {r2(D(g["t-assets"]["cells"][c]) - D(g["l-e"]["cells"][c])):,.2f} ({c == "cur" and "this period" or "comparison"}): assets do not equal liabilities + equity.')
        if key == 'tb' and r2(D(g['total']['cells']['dr'])) != r2(D(g['total']['cells']['cr'])):
            warnings.append(f'Debits and credits differ by {r2(D(g["total"]["cells"]["dr"]) - D(g["total"]["cells"]["cr"])):,.2f}.')
        if key == 'stock' and r2(D(g['total']['cells']['value'])) != ledger:
            warnings.append(f'Stock value {D(g["total"]["cells"]["value"]):,.2f} differs from the stock account in the ledger ({ledger:,.2f}).')
        out.append(rep)
    # cross-check: the profit on the P&L should be the profit carried into the balance sheet (an edit to one shows here)
    pl = next(r for r in out if r['key'] == 'pl'); bs = next(r for r in out if r['key'] == 'bs')
    net = D(next(r for r in pl['rows'] if r['key'] == 'net')['cells'].get('cur') or 0)
    pl_profit_bs = next((r for r in bs['rows'] if r['kind'] == 'line' and r['label'] == 'Current year profit'), None)
    period_from_start = not one(cur, "SELECT 1 FROM gl_entry g JOIN document d ON d.id=g.document_id JOIN account a ON a.id=g.account_id WHERE g.company_id=%s AND g.entry_date < %s AND a.type IN ('income','cogs','expense') AND d.doc_type<>'OB' LIMIT 1", cid, f)
    if pl_profit_bs and period_from_start and r2(D(pl_profit_bs['cells'].get('cur') or 0)) != r2(net):
        msg = f'Net profit on the profit and loss ({net:,.2f}) differs from the current year profit on the balance sheet ({D(pl_profit_bs["cells"]["cur"]):,.2f}) by {r2(net - D(pl_profit_bs["cells"]["cur"])):,.2f}, because figures were changed on one statement only.'
        pl['warnings'].append(msg); bs['warnings'].append(msg)
    out.append(schedule_of_edits(out, edits))
    return out


def schedule_of_edits(reps, edits):
    cols = [{'key': 'label', 'label': 'Report and line', 'kind': 'text'}, {'key': 'col', 'label': 'Column', 'kind': 'text'},
            {'key': 'orig', 'label': 'Ledger figure', 'kind': 'money'}, {'key': 'new', 'label': 'Reported figure', 'kind': 'money'},
            {'key': 'diff', 'label': 'Difference', 'kind': 'money'}, {'key': 'reason', 'label': 'Reason', 'kind': 'text'}, {'key': 'who', 'label': 'Changed by', 'kind': 'text'}]
    rows = []
    for rep in reps:
        colname = {c['key']: c['label'] for c in rep['columns']}
        for r in rep['rows']:
            for c, orig in (r.get('edited') or {}).items():
                ov = (edits.get('values') or {}).get(f'{rep["key"]}|{r["key"]}|{c}', {})
                new = r['cells'].get(c); o = D(orig or 0)
                rows.append({'key': f'{rep["key"]}|{r["key"]}|{c}', 'kind': 'line', 'label': f'{rep["title"]}: {r["label"]}',
                             'cells': {'col': colname.get(c, c), 'orig': r2(o), 'new': new, 'diff': r2(D(new or 0) - o),
                                       'reason': ov.get('reason', ''), 'who': f'{ov.get("by", "")} {ov.get("at", "")}'.strip()}})
    for rep in reps:
        for r in rep['rows']:
            if r.get('label_original'):
                rows.append({'key': f'{rep["key"]}|{r["key"]}|label', 'kind': 'line', 'label': f'{rep["title"]}: {r["label"]}',
                             'cells': {'col': 'Wording', 'reason': f'Was "{r["label_original"]}"'}})
    if not rows: rows.append({'key': 'none', 'kind': 'note', 'label': 'No figures or wording were changed: every figure is exactly as recorded in the ledger.', 'cells': {}})
    return {'key': 'edits', 'title': 'Schedule of edits', 'default_title': 'Schedule of edits', 'editable': False, 'columns': cols, 'rows': rows, 'note': '',
            'subtitle': 'Every figure in this pack that differs from the ledger, and every reworded line', 'warnings': []}


def to_json(v):
    """Snapshot-safe values (Decimal -> string), so a finalised pack downloads the same forever."""
    if isinstance(v, dict): return {k: to_json(x) for k, x in v.items()}
    if isinstance(v, list): return [to_json(x) for x in v]
    if isinstance(v, Decimal): return str(v)
    if isinstance(v, (datetime.date, datetime.datetime)): return v.isoformat()
    return v
