"""Reports. Every function takes a list of company ids (one company, or all for the combined view).
In the combined view, sales between the group companies are eliminated."""
import datetime
from decimal import Decimal
from db import one, all_, D, r2, Rule

SALES_DOCS = ('IV', 'CS', 'DN')


def _d(v, default):
    if isinstance(v, datetime.date): return v
    return datetime.date.fromisoformat(v) if v else default


def _intercompany_customers(cur, scope):
    """Customer ids (in scope) that are actually another group company."""
    if len(scope) < 2: return []
    names = [r['name'].split()[0] for r in all_(cur, "SELECT name FROM company WHERE id = ANY(%s)", scope)]
    rows = all_(cur, """SELECT cu.id FROM customer cu JOIN company co ON co.id=cu.company_id
                        WHERE cu.company_id = ANY(%s) AND EXISTS (SELECT 1 FROM unnest(%s::text[]) n
                        WHERE cu.name ILIKE '%%' || n || '%%' AND co.name NOT ILIKE n || '%%')""", scope, names)
    return [r['id'] for r in rows]


def open_items(cur, cid, party, party_id):
    col, types = ('customer_id', ('IV', 'DN')) if party == 'customer' else ('supplier_id', ('PI',))
    rows = all_(cur, f"""SELECT d.id, d.doc_type, d.doc_no, d.doc_date, d.total,
                d.total - (SELECT coalesce(sum(amount),0) FROM allocation a WHERE a.to_doc_id=d.id) outstanding,
                current_date - d.doc_date days
                FROM document d WHERE d.company_id=%s AND d.{col}=%s AND d.doc_type = ANY(%s) AND d.status='posted'
                ORDER BY d.doc_date, d.id""", cid, party_id, list(types))
    return [r for r in rows if r['outstanding'] > 0]


def _series(cur, scope, months=12):
    start = (datetime.date.today().replace(day=1) - datetime.timedelta(days=31 * (months - 1))).replace(day=1)
    ic = _intercompany_customers(cur, scope)
    return all_(cur, """WITH s AS (SELECT to_char(d.doc_date,'YYYY-MM') AS m, d.company_id, sum(d.total) sales FROM document d
                    WHERE d.company_id = ANY(%s) AND d.doc_type = ANY(%s) AND d.status='posted' AND d.doc_date >= %s
                    AND NOT (coalesce(d.customer_id,0) = ANY(%s)) GROUP BY 1,2),
                c AS (SELECT to_char(g.entry_date,'YYYY-MM') AS m, g.company_id, sum(g.debit-g.credit) cogs FROM gl_entry g
                    JOIN account a ON a.id=g.account_id JOIN document d ON d.id=g.document_id WHERE a.special='COGS' AND g.company_id = ANY(%s)
                    AND g.entry_date >= %s AND NOT (coalesce(d.customer_id,0) = ANY(%s)) GROUP BY 1,2)
                SELECT s.m AS month, co.code company, s.sales, coalesce(c.cogs,0) cogs FROM s JOIN company co ON co.id=s.company_id
                LEFT JOIN c ON c.m=s.m AND c.company_id=s.company_id ORDER BY 1,2""", scope, list(SALES_DOCS), start, ic, scope, start, ic)


def dashboard(cur, scope, **_):
    today = datetime.date.today(); m0 = today.replace(day=1)
    ic = _intercompany_customers(cur, scope)
    sales_m = one(cur, """SELECT coalesce(sum(total),0) s, count(*) n FROM document WHERE company_id = ANY(%s) AND doc_type = ANY(%s)
                          AND status='posted' AND doc_date >= %s AND NOT (coalesce(customer_id,0) = ANY(%s))""", scope, list(SALES_DOCS), m0, ic)
    cn_m = one(cur, "SELECT coalesce(sum(total),0) s FROM document WHERE company_id = ANY(%s) AND doc_type='CN' AND status='posted' AND doc_date >= %s", scope, m0)['s']
    cogs_m = one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id
                         JOIN document d ON d.id=g.document_id WHERE g.company_id = ANY(%s) AND a.special='COGS' AND g.entry_date >= %s
                         AND NOT (coalesce(d.customer_id,0) = ANY(%s))""", scope, m0, ic)['s']
    bal = lambda special: one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id
                                      WHERE g.company_id = ANY(%s) AND a.special = ANY(%s)""", scope, special)['s']
    net_sales = D(sales_m['s']) - D(cn_m)
    pending = one(cur, "SELECT count(*) n, coalesce(sum(total),0) s FROM order_request WHERE company_id = ANY(%s) AND status='submitted'", scope)
    open_so = one(cur, "SELECT count(*) n, coalesce(sum(total),0) s FROM document WHERE company_id = ANY(%s) AND doc_type='SO' AND status='posted' AND NOT closed", scope)
    low = all_(cur, """SELECT i.id, i.code, i.description, i.qty_on_hand, i.reorder_level, i.base_uom, co.code company FROM item i
                       JOIN company co ON co.id=i.company_id WHERE i.company_id = ANY(%s) AND i.stock_control AND i.reorder_level > 0
                       AND i.qty_on_hand <= i.reorder_level ORDER BY i.qty_on_hand / nullif(i.reorder_level,0) LIMIT 8""", scope)
    low_n = one(cur, "SELECT count(*) n FROM item WHERE company_id = ANY(%s) AND stock_control AND reorder_level > 0 AND qty_on_hand <= reorder_level", scope)['n']
    top = all_(cur, f"""SELECT cu.name, co.code company, sum(g.debit-g.credit) balance FROM customer cu JOIN gl_entry g ON g.account_id=cu.account_id
                       JOIN company co ON co.id=cu.company_id WHERE cu.company_id = ANY(%s) GROUP BY cu.id, cu.name, co.code
                       HAVING sum(g.debit-g.credit) > 0 ORDER BY 3 DESC LIMIT 6""", scope)
    recent = all_(cur, """SELECT d.id, d.doc_type, d.doc_no, d.doc_date, d.total, coalesce(cu.name, s.name) party, co.code company
                          FROM document d JOIN company co ON co.id=d.company_id LEFT JOIN customer cu ON cu.id=d.customer_id
                          LEFT JOIN supplier s ON s.id=d.supplier_id WHERE d.company_id = ANY(%s) AND d.status='posted' AND d.doc_type <> 'OB'
                          ORDER BY d.posted_at DESC NULLS LAST, d.id DESC LIMIT 8""", scope)
    return {
        'month': m0.isoformat(), 'sales_month': r2(net_sales), 'invoices_month': sales_m['n'],
        'gross_profit': r2(net_sales - D(cogs_m)), 'cash_bank': r2(bal(['CASH', 'BANK'])),
        'receivable': r2(bal(['CUSTOMER'])), 'payable': r2(-bal(['SUPPLIER'])), 'stock_value': r2(bal(['STOCK'])),
        'pending_requests': pending, 'open_sales_orders': open_so, 'low_stock': low, 'low_stock_count': low_n,
        'top_debtors': top, 'recent': recent, 'series': _series(cur, scope), 'eliminated_intercompany': len(ic) > 0,
    }


def trial_balance(cur, scope, as_at=None, **_):
    as_at = _d(as_at, datetime.date.today())
    rows = all_(cur, """SELECT co.code company, a.id, a.code, a.name, a.type, a.special,
                sum(g.debit) debit, sum(g.credit) credit FROM gl_entry g JOIN account a ON a.id=g.account_id JOIN company co ON co.id=g.company_id
                WHERE g.company_id = ANY(%s) AND g.entry_date <= %s GROUP BY co.code, a.id ORDER BY co.code, a.code""", scope, as_at)
    out = []
    for r in rows:
        n = D(r['debit']) - D(r['credit'])
        if n: out.append({**r, 'debit': r2(n) if n > 0 else 0, 'credit': r2(-n) if n < 0 else 0})
    return {'as_at': as_at, 'rows': out, 'total_debit': sum(r['debit'] for r in out), 'total_credit': sum(r['credit'] for r in out)}


def profit_loss(cur, scope, date_from=None, date_to=None, **_):
    today = datetime.date.today()
    f, t = _d(date_from, today.replace(month=1, day=1)), _d(date_to, today)
    rows = all_(cur, """SELECT a.type, a.code, a.name, co.code company, sum(g.credit-g.debit) amount
                FROM gl_entry g JOIN account a ON a.id=g.account_id JOIN company co ON co.id=g.company_id JOIN document d ON d.id=g.document_id
                WHERE g.company_id = ANY(%s) AND a.type IN ('income','cogs','expense') AND g.entry_date BETWEEN %s AND %s AND d.doc_type <> 'OB'
                GROUP BY a.type, a.code, a.name, co.code HAVING sum(g.credit-g.debit) <> 0 ORDER BY a.type DESC, a.code""", scope, f, t)
    ic = _intercompany_customers(cur, scope)
    elim = D(one(cur, """SELECT coalesce(sum(total),0) s FROM document WHERE company_id = ANY(%s) AND doc_type = ANY(%s) AND status='posted'
                         AND doc_date BETWEEN %s AND %s AND customer_id = ANY(%s)""", scope, list(SALES_DOCS), f, t, ic)['s']) if ic else Decimal(0)
    # the seller's cost of those goods is eliminated too: the goods are still inside the group (in the buyer's stock)
    elim_cost = D(one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id
                              JOIN document d ON d.id=g.document_id WHERE a.special='COGS' AND d.company_id = ANY(%s)
                              AND d.doc_type = ANY(%s) AND d.status='posted' AND d.doc_date BETWEEN %s AND %s AND d.customer_id = ANY(%s)""",
                      scope, list(SALES_DOCS), f, t, ic)['s']) if ic else Decimal(0)
    sec = lambda ty: [r for r in rows if r['type'] == ty]
    income = sum((D(r['amount']) for r in sec('income')), Decimal(0)) - elim
    cogs = -sum((D(r['amount']) for r in sec('cogs')), Decimal(0)) - elim_cost
    expense = -sum((D(r['amount']) for r in sec('expense')), Decimal(0))
    return {'from': f, 'to': t, 'income': sec('income'), 'cogs': sec('cogs'), 'expense': sec('expense'),
            'eliminated': r2(elim), 'eliminated_cost': r2(elim_cost), 'total_income': r2(income), 'total_cogs': r2(cogs), 'gross_profit': r2(income - cogs),
            'total_expense': r2(expense), 'net_profit': r2(income - cogs - expense)}


def balance_sheet(cur, scope, as_at=None, **_):
    as_at = _d(as_at, datetime.date.today())
    rows = all_(cur, """SELECT a.type, CASE WHEN a.special='CUSTOMER' THEN 'Trade debtors (customers)'
                                         WHEN a.special='SUPPLIER' THEN 'Trade creditors (suppliers)' ELSE a.name END AS name,
                CASE WHEN a.special IN ('CUSTOMER','SUPPLIER') THEN a.special ELSE a.code END AS code, co.code company,
                sum(g.debit-g.credit) amount FROM gl_entry g JOIN account a ON a.id=g.account_id JOIN company co ON co.id=g.company_id
                WHERE g.company_id = ANY(%s) AND g.entry_date <= %s GROUP BY 1,2,3,4 HAVING sum(g.debit-g.credit) <> 0 ORDER BY 1,3""", scope, as_at)
    profit = -sum((D(r['amount']) for r in rows if r['type'] in ('income', 'cogs', 'expense')), Decimal(0))
    assets = [r for r in rows if r['type'] == 'asset']
    liab = [{**r, 'amount': -D(r['amount'])} for r in rows if r['type'] == 'liability']
    eq = [{**r, 'amount': -D(r['amount'])} for r in rows if r['type'] == 'equity']
    eq.append({'code': '', 'name': 'Current year profit', 'amount': r2(profit), 'company': ''})
    ta = sum((D(r['amount']) for r in assets), Decimal(0)); tl = sum((D(r['amount']) for r in liab), Decimal(0)); te = sum((D(r['amount']) for r in eq), Decimal(0))
    return {'as_at': as_at, 'assets': assets, 'liabilities': liab, 'equity': eq, 'total_assets': r2(ta),
            'total_liabilities': r2(tl), 'total_equity': r2(te), 'balanced': r2(ta) == r2(tl + te)}


def ageing(cur, scope, party='customer', **_):
    table = 'customer' if party == 'customer' else 'supplier'
    sign = 1 if party == 'customer' else -1
    out = []
    for p in all_(cur, f"""SELECT x.id, x.code, x.name, x.company_id, co.code company, x.credit_term_days,
                           (SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id=x.account_id) bal
                           FROM {table} x JOIN company co ON co.id=x.company_id WHERE x.company_id = ANY(%s)""", scope):
        balance = D(p['bal']) * sign
        if r2(balance) == 0: continue
        b = {'current': Decimal(0), 'd30': Decimal(0), 'd60': Decimal(0), 'd90': Decimal(0)}
        for d in open_items(cur, p['company_id'], party, p['id']):
            k = 'current' if d['days'] <= 30 else 'd30' if d['days'] <= 60 else 'd60' if d['days'] <= 90 else 'd90'
            b[k] += D(d['outstanding'])
        other = balance - sum(b.values())     # opening balance from the old system, less unmatched receipts
        out.append({'code': p['code'], 'name': p['name'], 'company': p['company'], **{k: r2(v) for k, v in b.items()},
                    'brought_forward': r2(other), 'balance': r2(balance)})
    out.sort(key=lambda r: -r['balance'])
    tot = {k: r2(sum((r[k] for r in out), Decimal(0))) for k in ('current', 'd30', 'd60', 'd90', 'brought_forward', 'balance')}
    return {'party': party, 'rows': out, 'totals': tot}


def sales_by_item(cur, scope, date_from=None, date_to=None, **_):
    today = datetime.date.today()
    f, t = _d(date_from, today.replace(month=1, day=1)), _d(date_to, today)
    ic = _intercompany_customers(cur, scope)
    return all_(cur, """SELECT co.code company, i.code, i.description, sum(l.qty*l.uom_rate) qty, i.base_uom, sum(l.amount) sales,
                sum(coalesce(l.unit_cost,0)*l.qty*l.uom_rate) cost, sum(l.amount) - sum(coalesce(l.unit_cost,0)*l.qty*l.uom_rate) profit
                FROM document_line l JOIN document d ON d.id=l.document_id JOIN item i ON i.id=l.item_id JOIN company co ON co.id=d.company_id
                WHERE d.company_id = ANY(%s) AND d.doc_type IN ('IV','CS') AND d.status='posted' AND d.doc_date BETWEEN %s AND %s
                AND NOT (coalesce(d.customer_id,0) = ANY(%s))
                GROUP BY co.code, i.id ORDER BY sales DESC LIMIT 200""", scope, f, t, ic)


def sales_by_customer(cur, scope, date_from=None, date_to=None, **_):
    today = datetime.date.today()
    f, t = _d(date_from, today.replace(month=1, day=1)), _d(date_to, today)
    return all_(cur, """SELECT co.code company, coalesce(cu.name,'Cash sales') customer, count(*) docs, sum(d.total) sales
                FROM document d JOIN company co ON co.id=d.company_id LEFT JOIN customer cu ON cu.id=d.customer_id
                WHERE d.company_id = ANY(%s) AND d.doc_type = ANY(%s) AND d.status='posted' AND d.doc_date BETWEEN %s AND %s
                GROUP BY co.code, cu.name ORDER BY sales DESC LIMIT 200""", scope, list(SALES_DOCS), f, t)


def stock_value(cur, scope, **_):
    rows = all_(cur, """SELECT co.code company, coalesce(nullif(i.item_group,''),'(none)') item_group, count(*) items,
                sum(i.stock_value) value FROM item i JOIN company co ON co.id=i.company_id
                WHERE i.company_id = ANY(%s) AND i.stock_value <> 0 GROUP BY 1,2 ORDER BY 4 DESC""", scope)
    ledger = one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id
                         WHERE g.company_id = ANY(%s) AND a.special='STOCK'""", scope)['s']
    return {'rows': rows, 'total': r2(sum((D(r['value']) for r in rows), Decimal(0))), 'ledger': r2(ledger)}


def stock_by_location(cur, scope, as_at=None, location_id=None, category=None, **_):
    """How much of every item is at each place at the end of a day. There is one average cost per item for the whole company,
    so a place's value is its quantity at that average; the places of an item always add up to the item's value to the cent."""
    as_at = as_at or datetime.date.today()
    raw = all_(cur, """SELECT i.company_id, co.code company, i.id, i.code, i.description, i.base_uom, coalesce(nullif(trim(i.item_group),''),'(none)') category,
                      m.location_id, sum(m.qty) qty, sum(m.value) value, (array_agg(m.avg_cost_after ORDER BY m.id DESC))[1] avg_cost, max(m.id) last
                      FROM stock_move m JOIN item i ON i.id=m.item_id JOIN company co ON co.id=i.company_id
                      WHERE m.company_id = ANY(%s) AND m.move_date <= %s GROUP BY i.id, co.code, m.location_id ORDER BY i.company_id, i.code, i.id""", scope, as_at)
    places = all_(cur, """SELECT l.id, l.name, l.active, l.company_id, co.code company FROM stock_location l JOIN company co ON co.id=l.company_id
                         WHERE l.company_id = ANY(%s) ORDER BY l.company_id, l.is_default DESC, upper(l.name)""", scope)
    if location_id and location_id not in {p['id'] for p in places}: raise Rule('That stock location belongs to another company.')
    items = {}
    for r in raw: items.setdefault(r['id'], []).append(r)
    rows, total = [], Decimal(0)
    for iid, parts in items.items():
        qty, value = sum(D(p['qty']) for p in parts), r2(sum(D(p['value']) for p in parts))
        total += value
        unit = value / qty if qty > 0 else D(max(parts, key=lambda p: p['last'])['avg_cost'])
        at = {p['location_id']: {'qty': D(p['qty']), 'value': r2(D(p['qty']) * unit)} for p in parts if D(p['qty'])}
        if at:                                                      # the odd cent goes where most of the goods are
            big = max(at.values(), key=lambda x: abs(x['qty'])); big['value'] += value - sum(x['value'] for x in at.values())
        elif not value: continue
        rows.append({**{k: parts[0][k] for k in ('id', 'code', 'description', 'base_uom', 'category', 'company', 'company_id')}, 'at': at, 'qty': qty, 'value': value})
    ledger = one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id
                         WHERE g.company_id = ANY(%s) AND a.special='STOCK' AND g.entry_date <= %s""", scope, as_at)['s']
    categories = sorted({r['category'] for r in rows}, key=str.upper)
    if category: rows = [r for r in rows if r['category'].upper() == category.strip().upper()]
    if location_id:
        rows = [{**r, 'qty': r['at'][location_id]['qty'], 'value': r['at'][location_id]['value']} for r in rows if location_id in r['at']]
    sums = {}
    for r in rows:
        for k, x in r['at'].items(): sums[k] = sums.get(k, Decimal(0)) + x['value']
    shown = [{**p, 'value': r2(sums.get(p['id'], 0))} for p in places if (p['id'] == location_id if location_id else p['active'] or p['id'] in sums)]
    return {'as_at': as_at, 'locations': shown, 'categories': categories, 'rows': rows, 'total': r2(sum((r['value'] for r in rows), Decimal(0))),
            'location_id': location_id, 'category': category, 'all_stock': r2(total), 'ledger': r2(ledger)}     # all_stock: whatever was chosen, to compare with the ledger


def stock_by_location_sheet(d):
    """The same report as rows and columns for packfiles.report_xlsx."""
    many = len({r['company'] for r in d['rows']}) > 1
    cols = [{'key': 'label', 'label': 'Item', 'kind': 'text'}, {'key': 'category', 'label': 'Category', 'kind': 'date'}, {'key': 'unit', 'label': 'Unit', 'kind': 'date'}] + \
           [{'key': f'l{p["id"]}', 'label': (f'{p["company"]}: ' if many else '') + p['name'], 'kind': 'qty'} for p in d['locations']] + \
           ([] if d['location_id'] else [{'key': 'qty', 'label': 'Total quantity', 'kind': 'qty'}]) + [{'key': 'value', 'label': 'Value', 'kind': 'money'}]
    rows = [{'kind': 'line', 'label': (f'{r["company"]}: ' if many else '') + f'{r["code"]}  {r["description"]}',
             'cells': {'category': r['category'], 'unit': r['base_uom'], 'qty': r['qty'], 'value': r['value'], **{f'l{k}': x['qty'] for k, x in r['at'].items()}}} for r in d['rows']]
    rows.append({'kind': 'grand', 'label': 'Value at each location', 'cells': {**{f'l{p["id"]}': p['value'] for p in d['locations']}, 'value': d['total']}, 'money': True})
    agree = d['all_stock'] == d['ledger']
    what = ', '.join(x for x in (f'as at {d["as_at"]:%d %B %Y}', d['category'] and f'category {d["category"]}', d['location_id'] and d['locations'][0]['name'] + ' only') if x)
    return {'title': 'Stock by location', 'subtitle': what, 'columns': cols, 'rows': rows,
            'note': f'All stock on this date is worth {d["all_stock"]:,.2f}; the stock account in the ledger is {d["ledger"]:,.2f}' + (' (they agree).' if agree else ' (they differ).')}


def low_stock(cur, scope, **_):
    return all_(cur, """SELECT co.code company, i.id, i.code, i.description, i.qty_on_hand, i.reorder_level, i.base_uom
                FROM item i JOIN company co ON co.id=i.company_id WHERE i.company_id = ANY(%s) AND i.stock_control
                AND i.reorder_level > 0 AND i.qty_on_hand <= i.reorder_level ORDER BY i.qty_on_hand / i.reorder_level""", scope)


DOC_LABEL = {'IV': 'Invoice', 'DN': 'Debit note', 'CN': 'Credit note', 'OR': 'Receipt', 'PI': 'Purchase invoice', 'PV': 'Payment',
             'JE': 'Journal', 'OB': 'Opening balance', 'CS': 'Cash sale'}


def _statement(cur, scope, party, party_id=None, date_from=None, date_to=None, **_):
    """Every movement on one customer's / supplier's account in date order, with the running balance,
    and for each invoice / payment the documents it was matched against."""
    if len(scope) != 1: return {'error': 'Choose one company for a statement.'}
    if not party_id: return {'rows': [], 'party': None}
    table = 'customer' if party == 'customer' else 'supplier'
    sign = 1 if party == 'customer' else -1
    p = one(cur, f"SELECT id, code, name, account_id, company_id, address, phone, {'city' if table == 'customer' else 'NULL AS city'} FROM {table} WHERE id=%s AND company_id=%s", int(party_id), scope[0])
    if not p: return {'rows': [], 'party': None}
    f, t = _d(date_from, datetime.date(1900, 1, 1)), _d(date_to, datetime.date.today())
    opening = D(one(cur, "SELECT coalesce(sum(debit-credit),0) s FROM gl_entry WHERE account_id=%s AND entry_date < %s", p['account_id'], f)['s']) * sign
    rows = all_(cur, """SELECT d.id, d.doc_type, d.doc_no, d.doc_date, d.reference, d.description, sum(g.debit) debit, sum(g.credit) credit,
                (SELECT string_agg(x.doc_no || ' (' || to_char(a.amount,'FM999,999,990.00') || ')', ', ' ORDER BY x.doc_date)
                   FROM allocation a JOIN document x ON x.id = CASE WHEN a.from_doc_id=d.id THEN a.to_doc_id ELSE a.from_doc_id END
                   WHERE a.from_doc_id=d.id OR a.to_doc_id=d.id) matched,
                d.total - (SELECT coalesce(sum(amount),0) FROM allocation a WHERE a.to_doc_id=d.id) outstanding
                FROM gl_entry g JOIN document d ON d.id=g.document_id
                WHERE g.account_id=%s AND g.entry_date BETWEEN %s AND %s
                GROUP BY d.id ORDER BY d.doc_date, d.id""", p['account_id'], f, t)
    run = opening; out = []
    for r in rows:
        amt = (D(r['debit']) - D(r['credit'])) * sign
        run += amt
        out.append({**r, 'label': DOC_LABEL.get(r['doc_type'], r['doc_type']), 'increase': r2(amt) if amt > 0 else 0,
                    'decrease': r2(-amt) if amt < 0 else 0, 'balance': r2(run),
                    'outstanding': r['outstanding'] if r['doc_type'] in ('IV', 'DN', 'PI') else None})
    return {'party': {k: p[k] for k in ('id', 'code', 'name', 'address', 'city', 'phone')}, 'kind': party, 'from': f, 'to': t,
            'opening': r2(opening), 'closing': r2(run), 'rows': out}


def customer_statement(cur, scope, **kw):
    kw.pop('party', None); return _statement(cur, scope, 'customer', **kw)


def supplier_statement(cur, scope, **kw):
    kw.pop('party', None); return _statement(cur, scope, 'supplier', **kw)
