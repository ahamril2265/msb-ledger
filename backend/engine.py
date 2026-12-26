"""Accounting engine. SQL Account's logic (document -> ledger, customer/supplier sub-accounts, knock-off)
plus perpetual weighted-average costing: cost of goods posts with every sale.

Posting rules (Dr / Cr):
  IV  customer / sales per line              + COGS / stock (unless converted from a delivery order)
  CS  cash-bank / sales                      + COGS / stock
  DO  COGS / stock (goods leave; invoice later posts only the sale)
  CN  sales returns / customer               + stock / COGS (goods back at current average cost)
  DN  customer / sales (extra charge)
  GR  stock / goods-received-not-invoiced    (stock in at purchase price, updates average cost)
  PI  stock or expense / supplier            (from a GR: GRNI / supplier, no second stock-in)
  OR  bank / customer      PV supplier / bank      TR destination / source
  JE  as entered           AJ stock / stock adjustment (or reverse)      OB as entered, stock lines set opening stock
  TI  stock / due to sister company        (stock copied in from the other group company, at its cost)
  ST  nothing in the ledger: goods move from one stock location to another at the same cost
  QT SO PO post nothing (commercial documents only)
"""
from decimal import Decimal
from db import one, all_, D, r2, Rule

NON_POSTING = {'QT', 'SO', 'PO'}
STOCK_DOCS = {'DO', 'IV', 'CS', 'CN', 'GR', 'PI', 'AJ', 'OB', 'TI', 'ST'}      # may move goods, so they have a stock location
PREFIX = {'QT': 'QT', 'SO': 'SO', 'DO': 'DO', 'IV': 'IV', 'CS': 'CS', 'CN': 'CN', 'DN': 'DN', 'PO': 'PO', 'GR': 'GR',
          'PI': 'PI', 'OR': 'OR', 'PV': 'PV', 'JE': 'JV', 'TR': 'TR', 'AJ': 'AJ', 'OB': 'OB', 'TI': 'TI', 'ST': 'ST'}


def next_no(cur, company_id, doc_type):
    row = one(cur, """INSERT INTO doc_sequence VALUES (%s,%s,2) ON CONFLICT (company_id, doc_type)
                      DO UPDATE SET next_no = doc_sequence.next_no + 1 RETURNING next_no - 1 AS n""", company_id, doc_type)
    return f"{PREFIX.get(doc_type, doc_type)}-{row['n']:05d}"


def acct(cur, company_id, special):
    row = one(cur, "SELECT id FROM account WHERE company_id=%s AND special=%s ORDER BY id LIMIT 1", company_id, special)
    if not row:
        raise Rule(f"Company is missing a '{special}' account. Set one up in the chart of accounts.")
    return row['id']


def check_period(cur, company_id, doc_date):
    c = one(cur, "SELECT locked_until FROM company WHERE id=%s", company_id)
    if c['locked_until'] and doc_date <= c['locked_until']:
        raise Rule(f"The period up to {c['locked_until']} is locked. Choose a later date or unlock the period.")


# ---------------- stock ----------------
def default_location(cur, company_id):
    """Where goods go when nobody chooses a place. Every company has one; it is made the first time it is needed."""
    find = lambda: one(cur, "SELECT id FROM stock_location WHERE company_id=%s AND is_default", company_id)
    row = find()
    if not row:
        cur.execute("INSERT INTO stock_location(company_id,name,is_default) VALUES (%s,'Main',true) ON CONFLICT DO NOTHING", (company_id,))
        row = find()
    return row['id']


def ensure_locations(cur):
    """After restoring a backup from before there were locations: goods without a place belong to their company's default one."""
    for c in all_(cur, "SELECT DISTINCT company_id AS id FROM stock_move WHERE location_id IS NULL"):
        loc = default_location(cur, c['id'])
        cur.execute("UPDATE stock_move SET location_id=%s WHERE company_id=%s AND location_id IS NULL", (loc, c['id']))
    cur.execute("UPDATE document d SET location_id = m.location_id FROM stock_move m WHERE d.location_id IS NULL AND m.document_id = d.id")


def _use_location(cur, doc, key='location_id'):
    """The document's stock location (the default when none was chosen). A place that was switched off can't be used."""
    if not doc[key]:
        doc[key] = default_location(cur, doc['company_id'])
        cur.execute("UPDATE document SET location_id=%s WHERE id=%s", (doc[key], doc['id']))
    l = one(cur, "SELECT name, active FROM stock_location WHERE id=%s AND company_id=%s", doc[key], doc['company_id'])
    if not l: raise Rule('That stock location belongs to another company.')
    if not l['active']: raise Rule(f"The stock location {l['name']} is switched off. Choose another, or switch it back on.")
    return l['name']


def _add_move(cur, doc, item_id, loc, qty, unit_cost, value, qty_after, avg_after):
    cur.execute("""INSERT INTO stock_move(company_id,item_id,document_id,move_date,qty,unit_cost,value,qty_after,avg_cost_after,location_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (doc['company_id'], item_id, doc['id'], doc['doc_date'], qty, unit_cost, value, qty_after, avg_after, loc))


def stock_shift(cur, doc, item_id, qty, from_loc, to_loc):
    """Move goods between two places of the same company. Quantity, average cost and value of the item stay as they are."""
    it = one(cur, "SELECT code, qty_on_hand q, avg_cost a, stock_control FROM item WHERE id=%s FOR UPDATE", item_id)
    if not it['stock_control']: raise Rule(f"{it['code']} is not a stock item, so it can't be moved.")
    qty = D(qty)
    # enough there today, and on the transfer's own date (it may be dated in the past)
    here = one(cur, """SELECT coalesce(sum(qty),0) now, coalesce(sum(qty) FILTER (WHERE move_date <= %s),0) then_
                          FROM stock_move WHERE item_id=%s AND location_id=%s""", doc['doc_date'], item_id, from_loc)
    free = min(D(here['now']), D(here['then_']))
    if qty > free:
        name = one(cur, "SELECT name FROM stock_location WHERE id=%s", from_loc)['name']
        when = '' if D(here['now']) <= D(here['then_']) else f" on {doc['doc_date']:%d %b %Y}"
        raise Rule(f"{name} has only {max(free, Decimal(0)).normalize():f} of {it['code']}{when}, so {qty.normalize():f} can't be moved.")
    value = r2(qty * D(it['a']))
    _add_move(cur, doc, item_id, from_loc, -qty, it['a'], -value, it['q'], it['a'])
    _add_move(cur, doc, item_id, to_loc, qty, it['a'], value, it['q'], it['a'])


def stock_in(cur, doc, item_id, qty, unit_cost, loc=None):
    """Receive stock. The item's running value grows by exactly this inflow; average = value / quantity."""
    it = one(cur, "SELECT qty_on_hand q, avg_cost a, stock_value v, stock_control FROM item WHERE id=%s FOR UPDATE", item_id)
    if not it['stock_control']:
        return Decimal(0)
    q, a, v, qty, unit_cost = D(it['q']), D(it['a']), D(it['v']), D(qty), D(unit_cost)
    value = r2(qty * unit_cost)
    new_q, new_v = q + qty, v + value
    new_a = (new_v / new_q) if new_q > 0 else (unit_cost or a)
    cur.execute("UPDATE item SET qty_on_hand=%s, avg_cost=%s, stock_value=%s WHERE id=%s", (new_q, new_a, new_v, item_id))
    _add_move(cur, doc, item_id, loc or doc['location_id'], qty, unit_cost, value, new_q, new_a)
    return value


def stock_out(cur, doc, item_id, qty, loc=None):
    """Issue stock at the current weighted-average cost. Returns (cost value, unit cost)."""
    it = one(cur, "SELECT qty_on_hand q, avg_cost a, stock_value v, stock_control FROM item WHERE id=%s FOR UPDATE", item_id)
    if not it['stock_control']:
        return Decimal(0), Decimal(0)
    q, a, v, qty = D(it['q']), D(it['a']), D(it['v']), D(qty)
    value = v if qty == q else r2(qty * a)     # issuing everything takes the exact remaining value
    new_q, new_v = q - qty, v - value
    cur.execute("UPDATE item SET qty_on_hand=%s, stock_value=%s WHERE id=%s", (new_q, new_v, item_id))
    _add_move(cur, doc, item_id, loc or doc['location_id'], -qty, a, -value, new_q, a)
    return value, a


# ---------------- posting ----------------
class Journal:
    def __init__(self, doc):
        self.doc, self.rows = doc, []

    def dr(self, account_id, amount, desc=None):
        amount = r2(amount)
        if amount < 0: return self.cr(account_id, -amount, desc)
        if amount: self.rows.append((account_id, amount, Decimal(0), desc))

    def cr(self, account_id, amount, desc=None):
        amount = r2(amount)
        if amount < 0: return self.dr(account_id, -amount, desc)
        if amount: self.rows.append((account_id, Decimal(0), amount, desc))

    def write(self, cur):
        dr = sum(r[1] for r in self.rows); cr = sum(r[2] for r in self.rows)
        if dr != cr:
            raise Rule(f"Document does not balance: debits {dr} vs credits {cr}.")
        d = self.doc
        for a, debit, credit, desc in self.rows:
            cur.execute("""INSERT INTO gl_entry(company_id,document_id,entry_date,account_id,debit,credit,description)
                           VALUES (%s,%s,%s,%s,%s,%s,%s)""", (d['company_id'], d['id'], d['doc_date'], a, debit, credit, desc or d['description']))


def _party_account(cur, table, pid):
    if not pid:
        raise Rule("Choose a customer or supplier first.")
    return one(cur, f"SELECT account_id FROM {table} WHERE id=%s", pid)['account_id']


def _source_type(cur, doc):
    if not doc['source_doc_id']: return None
    return one(cur, "SELECT doc_type FROM document WHERE id=%s", doc['source_doc_id'])['doc_type']


def post(cur, doc_id, user_id=None, allow_locked=False):
    """allow_locked: only for beginning balances, which are dated before the first open period on purpose."""
    doc = one(cur, "SELECT * FROM document WHERE id=%s FOR UPDATE", doc_id)
    if doc['status'] == 'posted':
        raise Rule("This document is already posted.")
    if doc['status'] == 'cancelled':
        raise Rule("A cancelled document can't be posted.")
    cid, t = doc['company_id'], doc['doc_type']
    lines = all_(cur, "SELECT * FROM document_line WHERE document_id=%s ORDER BY seq", doc_id)
    total = r2(sum(D(l['amount']) for l in lines)) if t not in ('OR', 'PV', 'TR', 'JE', 'OB') else r2(doc['total'])
    if t not in NON_POSTING and not allow_locked:
        check_period(cur, cid, doc['doc_date'])
    if t in ('IV', 'CS', 'CN', 'DN', 'PI', 'GR', 'DO', 'QT', 'SO', 'PO', 'ST') and not lines:
        raise Rule("Add at least one line.")

    j = Journal(doc)
    A = lambda s: acct(cur, cid, s)
    src = _source_type(cur, doc)
    if t in STOCK_DOCS and any(l['item_id'] for l in lines) and src not in ('DO', 'GR'): _use_location(cur, doc)   # (after DO/GR the goods have already moved)

    def cost_of_sales(line_filter=lambda l: True):
        for l in lines:
            if l['item_id'] and line_filter(l):
                base = D(l['qty']) * D(l['uom_rate'])
                value, unit = stock_out(cur, doc, l['item_id'], base)
                cur.execute("UPDATE document_line SET unit_cost=%s WHERE id=%s", (unit, l['id']))
                if value:
                    j.dr(A('COGS'), value, 'Cost of goods sold'); j.cr(A('STOCK'), value, 'Stock issued')

    def sales_lines(sign=1):
        for l in lines:
            (j.cr if sign > 0 else j.dr)(l['account_id'] or A('SALES' if sign > 0 else 'SALES_RETURN'), l['amount'], l['description'])

    if t in NON_POSTING:
        pass
    elif t == 'IV':
        j.dr(_party_account(cur, 'customer', doc['customer_id']), total, 'Sales')
        sales_lines()
        if src != 'DO': cost_of_sales()
    elif t == 'CS':
        pays = all_(cur, """SELECT p.amount, t.account_id, t.name FROM document_payment p JOIN pos_paytype t ON t.id=p.paytype_id
                             WHERE p.document_id=%s""", doc_id)
        if pays:   # split payment at the till: each payment type posts to its own account
            if r2(sum(D(p['amount']) for p in pays)) != total: raise Rule('Payments do not add up to the sale total.')
            for p in pays: j.dr(p['account_id'], p['amount'], f"Cash sale ({p['name']})")
        else:
            j.dr(doc['bank_account_id'] or A('CASH'), total, 'Cash sale')
        sales_lines(); cost_of_sales()
    elif t == 'DO':
        cost_of_sales()
    elif t == 'DN':
        j.dr(_party_account(cur, 'customer', doc['customer_id']), total, 'Debit note'); sales_lines()
    elif t == 'CN':
        j.cr(_party_account(cur, 'customer', doc['customer_id']), total, 'Credit note')
        sales_lines(-1)
        for l in lines:
            if l['item_id']:
                a = D(one(cur, "SELECT avg_cost FROM item WHERE id=%s", l['item_id'])['avg_cost'])
                value = stock_in(cur, doc, l['item_id'], D(l['qty']) * D(l['uom_rate']), a)
                if value: j.dr(A('STOCK'), value, 'Goods returned'); j.cr(A('COGS'), value, 'Cost reversed')
    elif t == 'GR':
        for l in lines:
            if l['item_id']:
                base = D(l['qty']) * D(l['uom_rate'])
                stock_in(cur, doc, l['item_id'], base, D(l['amount']) / base if base else 0)
            j.dr(A('STOCK') if l['item_id'] else (l['account_id'] or A('STOCK')), l['amount'], l['description'])
        j.cr(A('GRNI'), total, 'Goods received not invoiced')
    elif t == 'PI':
        j.cr(_party_account(cur, 'supplier', doc['supplier_id']), total, 'Purchase')
        if src == 'GR':
            j.dr(A('GRNI'), total, 'Invoice for goods received')
        else:
            for l in lines:
                if l['item_id']:
                    base = D(l['qty']) * D(l['uom_rate'])
                    stock_in(cur, doc, l['item_id'], base, D(l['amount']) / base if base else 0)
                    j.dr(A('STOCK'), l['amount'], l['description'])
                else:
                    j.dr(l['account_id'] or A('PURCHASES'), l['amount'], l['description'])
    elif t == 'OR':
        j.dr(doc['bank_account_id'] or A('CASH'), total, 'Receipt'); j.cr(_party_account(cur, 'customer', doc['customer_id']), total, 'Receipt')
    elif t == 'PV':
        j.dr(_party_account(cur, 'supplier', doc['supplier_id']), total, 'Payment'); j.cr(doc['bank_account_id'] or A('BANK'), total, 'Payment')
    elif t == 'TR':
        if not (doc['bank_account_id'] and doc['to_account_id']): raise Rule("Choose both bank accounts.")
        j.dr(doc['to_account_id'], total, 'Transfer in'); j.cr(doc['bank_account_id'], total, 'Transfer out')
    elif t in ('JE', 'OB'):
        for l in lines:
            if t == 'OB' and l['item_id']:
                value = stock_in(cur, doc, l['item_id'], D(l['qty']) * D(l['uom_rate']), D(l['unit_cost']))
                j.dr(A('STOCK'), value, 'Opening stock')
                continue
            if l['debit']: j.dr(l['account_id'], l['debit'], l['description'])
            if l['credit']: j.cr(l['account_id'], l['credit'], l['description'])
        if t == 'OB':  # anything that doesn't balance goes to the clearly-labelled suspense account
            diff = sum(r[1] for r in j.rows) - sum(r[2] for r in j.rows)
            if diff: j.cr(A('OB_SUSPENSE'), diff, 'Opening balance difference')
        if t == 'JE' and not j.rows: raise Rule("Enter at least one debit and one credit.")
        total = sum(r[1] for r in j.rows)
    elif t == 'TI':
        for l in lines:
            if l['item_id']:
                v = stock_in(cur, doc, l['item_id'], D(l['qty']) * D(l['uom_rate']), D(l['unit_cost']))
                if v: j.dr(A('STOCK'), v, 'Stock transferred in'); j.cr(A('DUE_SISTER'), v, 'Due to sister company')
        total = sum(r[1] for r in j.rows)
    elif t == 'AJ':
        for l in lines:
            qty = D(l['qty']) * D(l['uom_rate'])
            if qty > 0:
                cost = D(l['unit_price']) or D(one(cur, "SELECT avg_cost FROM item WHERE id=%s", l['item_id'])['avg_cost'])
                v = stock_in(cur, doc, l['item_id'], qty, cost); j.dr(A('STOCK'), v, 'Stock adjustment in'); j.cr(A('STOCK_ADJ'), v)
            elif qty < 0:
                v, _ = stock_out(cur, doc, l['item_id'], -qty); j.dr(A('STOCK_ADJ'), v, 'Stock adjustment out'); j.cr(A('STOCK'), v)
        total = sum(r[1] for r in j.rows)
    elif t == 'ST':
        if not doc['to_location_id']: raise Rule('Choose where the goods are moved to.')
        _use_location(cur, doc, 'to_location_id')
        if doc['location_id'] == doc['to_location_id']: raise Rule('Choose two different locations.')
        for l in lines:
            if not l['item_id'] or D(l['qty']) <= 0: raise Rule('Choose an item and a quantity on every line.')
            stock_shift(cur, doc, l['item_id'], D(l['qty']) * D(l['uom_rate']), doc['location_id'], doc['to_location_id'])
    else:
        raise Rule(f"Unknown document type {t}")

    j.write(cur)
    cur.execute("UPDATE document SET status='posted', total=%s, posted_at=now() WHERE id=%s", (total, doc_id))
    if doc['source_doc_id']:
        cur.execute("UPDATE document SET closed=true WHERE id=%s", (doc['source_doc_id'],))
    audit(cur, cid, user_id, 'document', doc_id, 'post', {'doc_no': doc['doc_no'], 'type': t, 'total': str(total)})
    return total


def cancel(cur, doc_id, user_id=None, allow_locked=False):
    """Cancel a posted document: reverse its ledger and stock effects (stock back at the cost it moved at)."""
    doc = one(cur, "SELECT * FROM document WHERE id=%s FOR UPDATE", doc_id)
    if doc['status'] == 'cancelled': raise Rule("Already cancelled.")
    if doc['status'] == 'posted' and doc['doc_type'] not in NON_POSTING:
        if not allow_locked: check_period(cur, doc['company_id'], doc['doc_date'])
        if one(cur, "SELECT 1 FROM allocation WHERE from_doc_id=%s OR to_doc_id=%s LIMIT 1", doc_id, doc_id):
            raise Rule("Remove the payment matching for this document first.")
        if one(cur, "SELECT 1 FROM document WHERE source_doc_id=%s AND status='posted' LIMIT 1", doc_id):
            raise Rule("A later document was created from this one. Cancel that first.")
        for m in all_(cur, "SELECT * FROM stock_move WHERE document_id=%s ORDER BY id DESC", doc_id):
            if doc['doc_type'] == 'ST':        # the goods go back, if they are still where they were moved to
                if D(m['qty']) > 0: stock_shift(cur, doc, m['item_id'], D(m['qty']), doc['to_location_id'], doc['location_id'])
            elif D(m['qty']) > 0: stock_out(cur, doc, m['item_id'], D(m['qty']), m['location_id'])
            else: stock_in(cur, doc, m['item_id'], -D(m['qty']), D(m['unit_cost']), m['location_id'])
        cur.execute("DELETE FROM gl_entry WHERE document_id=%s", (doc_id,))
    cur.execute("UPDATE document SET status='cancelled' WHERE id=%s", (doc_id,))
    if doc['source_doc_id']:
        cur.execute("UPDATE document SET closed=false WHERE id=%s", (doc['source_doc_id'],))
    audit(cur, doc['company_id'], user_id, 'document', doc_id, 'cancel', {'doc_no': doc['doc_no']})


# ---------------- knock-off ----------------
def outstanding(cur, doc_id):
    d = one(cur, "SELECT total, doc_type FROM document WHERE id=%s", doc_id)
    paid = one(cur, "SELECT coalesce(sum(amount),0) s FROM allocation WHERE to_doc_id=%s", doc_id)['s']
    return r2(D(d['total']) - D(paid))


def unapplied(cur, doc_id):
    d = one(cur, "SELECT total FROM document WHERE id=%s", doc_id)
    used = one(cur, "SELECT coalesce(sum(amount),0) s FROM allocation WHERE from_doc_id=%s", doc_id)['s']
    return r2(D(d['total']) - D(used))


def allocate(cur, from_id, to_id, amount, user_id=None):
    amount = r2(amount)
    f = one(cur, "SELECT * FROM document WHERE id=%s", from_id); t = one(cur, "SELECT * FROM document WHERE id=%s", to_id)
    pairs = {('OR', 'IV'), ('OR', 'DN'), ('CN', 'IV'), ('CN', 'DN'), ('PV', 'PI')}
    if (f['doc_type'], t['doc_type']) not in pairs: raise Rule("These documents can't be matched.")
    if f['status'] != 'posted' or t['status'] != 'posted': raise Rule("Both documents must be posted.")
    if (f['customer_id'], f['supplier_id']) != (t['customer_id'], t['supplier_id']): raise Rule("Documents belong to different parties.")
    if amount <= 0 or amount > unapplied(cur, from_id) or amount > outstanding(cur, to_id):
        raise Rule("Amount is more than what is left to match.")
    cur.execute("INSERT INTO allocation(company_id,from_doc_id,to_doc_id,amount) VALUES (%s,%s,%s,%s)", (f['company_id'], from_id, to_id, amount))
    audit(cur, f['company_id'], user_id, 'allocation', from_id, 'match', {'to': t['doc_no'], 'amount': str(amount)})


def auto_allocate(cur, from_id, user_id=None):
    """Match a receipt / credit note / payment against the oldest open invoices of the same party."""
    f = one(cur, "SELECT * FROM document WHERE id=%s", from_id)
    targets = ('IV', 'DN') if f['doc_type'] in ('OR', 'CN') else ('PI',)
    left = unapplied(cur, from_id)
    for inv in all_(cur, """SELECT id FROM document WHERE company_id=%s AND doc_type = ANY(%s) AND status='posted'
                            AND customer_id IS NOT DISTINCT FROM %s AND supplier_id IS NOT DISTINCT FROM %s
                            ORDER BY doc_date, id""", f['company_id'], list(targets), f['customer_id'], f['supplier_id']):
        if left <= 0: break
        o = outstanding(cur, inv['id'])
        if o > 0:
            amt = min(o, left); allocate(cur, from_id, inv['id'], amt, user_id); left -= amt


def audit(cur, company_id, user_id, entity, entity_id, action, detail=None):
    import json
    cur.execute("INSERT INTO audit_log(company_id,user_id,entity,entity_id,action,detail) VALUES (%s,%s,%s,%s,%s,%s)",
                (company_id, user_id, entity, entity_id, action, json.dumps(detail or {}, default=str)))
