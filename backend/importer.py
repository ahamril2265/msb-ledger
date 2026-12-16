"""Re-import master data and opening balances from the old systems.

Rockwin  <- SQL Account (Firebird)   Mustawa <- Peachtree 2005 (.ptb)
Re-running updates customers/suppliers/items/accounts by code and replaces the opening-balance document.
Documents entered in MSB Ledger are kept.  Income/expense balances roll into retained earnings at the cut-off.
"""
import collections, datetime, os, shutil, sys, tempfile, zipfile
from decimal import Decimal
import envfile  # noqa: F401
from db import one, all_, D, r2, Rule
import engine

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, 'sources'))

SOURCES = {
    'ROCKWIN': {'system': 'SQL Account', 'file': os.environ.get('ROCKWIN_FDB', r'E:\MSB\_work\sqlacc_rockwin\ROCKWIN.FDB')},
    'MUSTAWA': {'system': 'Peachtree 2005', 'file': os.environ.get('MUSTAWA_PTB', r'E:\MSB\MUSTAWA SDN BHD _ 2024-060625.ptb')},
}

# the accounts MSB Ledger's posting engine needs, created when the source has no equivalent
REQUIRED = [
    ('AR_CONTROL', 'MSB-1100', 'Trade Debtors (control)', 'asset'),
    ('AP_CONTROL', 'MSB-2100', 'Trade Creditors (control)', 'liability'),
    ('CASH', 'MSB-1000', 'Cash in Hand', 'asset'),
    ('BANK', 'MSB-1010', 'Bank', 'asset'),
    ('STOCK', 'MSB-1200', 'Stock', 'asset'),
    ('GRNI', 'MSB-2150', 'Goods Received Not Invoiced', 'liability'),
    ('SALES', 'MSB-4000', 'Sales', 'income'),
    ('SALES_RETURN', 'MSB-4010', 'Sales Returns', 'income'),
    ('COGS', 'MSB-5000', 'Cost of Goods Sold', 'cogs'),
    ('PURCHASES', 'MSB-5010', 'Purchases (non-stock)', 'cogs'),
    ('STOCK_ADJ', 'MSB-5020', 'Stock Adjustments', 'cogs'),
    ('RETAINED', 'MSB-3100', 'Retained Earnings', 'equity'),
    ('OB_SUSPENSE', 'MSB-3900', 'Opening Balance Suspense (from old system)', 'equity'),
]


class Importer:
    def __init__(self, cur, company_code):
        self.cur, self.code = cur, company_code
        c = one(cur, "SELECT id FROM company WHERE code=%s", company_code)
        if not c: raise Rule(f"Unknown company {company_code}")
        self.cid = c['id']; self.acc = {}; self.log = collections.Counter()

    # ---- upserts ----
    def account(self, code, name, type_, special=None, parent=None):
        row = one(self.cur, """INSERT INTO account(company_id,code,name,type,special,parent_id) VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (company_id,code) DO UPDATE SET name=EXCLUDED.name, type=EXCLUDED.type,
                special=coalesce(EXCLUDED.special, account.special), parent_id=coalesce(EXCLUDED.parent_id, account.parent_id)
                RETURNING id""", self.cid, code, name, type_, special, parent)
        self.acc[code] = row['id']; self.log['accounts'] += 1
        return row['id']

    def ensure_required(self):
        for special, code, name, type_ in REQUIRED:
            if not one(self.cur, "SELECT 1 FROM account WHERE company_id=%s AND special=%s", self.cid, special):
                self.account(code, name, type_, special)

    def customer(self, code, name, account_code, **kw):
        ar = engine.acct(self.cur, self.cid, 'AR_CONTROL')
        aid = self.acc.get(account_code) or self.account(account_code, name, 'asset', 'CUSTOMER', ar)
        self.cur.execute("UPDATE account SET special='CUSTOMER', parent_id=%s WHERE id=%s", (ar, aid))
        self.cur.execute("""INSERT INTO customer(company_id,code,name,account_id,address,city,phone,area,agent,credit_limit,credit_term_days)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (company_id,code) DO UPDATE SET name=EXCLUDED.name,
            account_id=EXCLUDED.account_id, address=EXCLUDED.address, city=EXCLUDED.city, phone=EXCLUDED.phone, area=EXCLUDED.area,
            agent=EXCLUDED.agent, credit_limit=EXCLUDED.credit_limit, credit_term_days=EXCLUDED.credit_term_days""",
            (self.cid, code, name, aid, kw.get('address'), kw.get('city'), kw.get('phone'), kw.get('area'), kw.get('agent'),
             kw.get('credit_limit') or 0, kw.get('terms') or 30))
        self.log['customers'] += 1

    def supplier(self, code, name, account_code, **kw):
        ap = engine.acct(self.cur, self.cid, 'AP_CONTROL')
        aid = self.acc.get(account_code) or self.account(account_code, name, 'liability', 'SUPPLIER', ap)
        self.cur.execute("UPDATE account SET special='SUPPLIER', parent_id=%s WHERE id=%s", (ap, aid))
        self.cur.execute("""INSERT INTO supplier(company_id,code,name,account_id,address,phone) VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (company_id,code) DO UPDATE SET name=EXCLUDED.name, account_id=EXCLUDED.account_id,
            address=EXCLUDED.address, phone=EXCLUDED.phone""", (self.cid, code, name, aid, kw.get('address'), kw.get('phone')))
        self.log['suppliers'] += 1

    def item(self, code, desc, group, uoms, barcode=None, reorder=0):
        """uoms: list of (uom, rate, price, barcode); the rate-1 unit is the base unit."""
        base = next((u for u in uoms if D(u[1]) == 1), uoms[0] if uoms else ('UNIT', 1, 0, None))
        row = one(self.cur, """INSERT INTO item(company_id,code,description,item_group,base_uom,sell_price,barcode,reorder_level)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (company_id,code) DO UPDATE SET description=EXCLUDED.description,
            item_group=EXCLUDED.item_group, base_uom=EXCLUDED.base_uom, sell_price=EXCLUDED.sell_price,
            barcode=coalesce(EXCLUDED.barcode,item.barcode) RETURNING id""",
            self.cid, code, desc or code, group, base[0], D(base[2]), barcode or base[3] or code, reorder)
        for u, rate, price, bc in uoms:
            self.cur.execute("""INSERT INTO item_uom VALUES (%s,%s,%s,%s,%s) ON CONFLICT (item_id,uom)
                DO UPDATE SET rate=EXCLUDED.rate, price=EXCLUDED.price, barcode=coalesce(EXCLUDED.barcode,item_uom.barcode)""",
                (row['id'], u, D(rate), D(price), bc))
        self.log['items'] += 1
        return row['id']

    # ---- opening balance ----
    def opening(self, as_at, balances, stock):
        """balances: {account_code: net debit}; stock: {item_code: (qty, unit_cost)}"""
        cur, cid = self.cur, self.cid
        for d in all_(cur, "SELECT id FROM document WHERE company_id=%s AND doc_type='OB'", cid):
            # take the old opening stock back out of each item before replacing it (later movements stay)
            for m in all_(cur, "SELECT item_id, qty, value FROM stock_move WHERE document_id=%s", d['id']):
                cur.execute("""UPDATE item SET qty_on_hand = qty_on_hand - %s, stock_value = stock_value - %s,
                               avg_cost = CASE WHEN qty_on_hand - %s > 0 THEN (stock_value - %s) / (qty_on_hand - %s) ELSE avg_cost END
                               WHERE id=%s""", (m['qty'], m['value'], m['qty'], m['value'], m['qty'], m['item_id']))
            cur.execute("DELETE FROM gl_entry WHERE document_id=%s", (d['id'],))
            cur.execute("DELETE FROM stock_move WHERE document_id=%s", (d['id'],))
            cur.execute("DELETE FROM document_line WHERE document_id=%s", (d['id'],))
            cur.execute("DELETE FROM document WHERE id=%s", (d['id'],))
        doc = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,description)
                          VALUES (%s,'OB','OB-00001',%s,%s) RETURNING id""", cid, as_at, f'Opening balances imported from {SOURCES[self.code]["system"]}')
        types = {r['id']: r['type'] for r in all_(cur, "SELECT id, type FROM account WHERE company_id=%s", cid)}
        retained = engine.acct(cur, cid, 'RETAINED'); stock_acc = engine.acct(cur, cid, 'STOCK')
        net = collections.Counter()
        for code, amt in balances.items():
            aid = self.acc.get(code)
            if aid is None or not r2(amt): continue
            if types[aid] in ('income', 'cogs', 'expense'): aid = retained   # close last year's P&L
            if aid == stock_acc and stock: continue                           # stock value comes from item lines
            net[aid] += D(amt)
        seq = 0
        for aid, amt in net.items():
            if r2(amt) == 0: continue
            seq += 1
            cur.execute("INSERT INTO document_line(document_id,seq,account_id,debit,credit,description) VALUES (%s,%s,%s,%s,%s,'Opening balance')",
                        (doc['id'], seq, aid, r2(amt) if amt > 0 else 0, r2(-amt) if amt < 0 else 0))
        items = {r['code']: r['id'] for r in all_(cur, "SELECT id, code FROM item WHERE company_id=%s", cid)}
        for code, (qty, cost) in stock.items():
            if code in items and D(qty) > 0:
                seq += 1
                cur.execute("INSERT INTO document_line(document_id,seq,item_id,qty,uom_rate,unit_cost,description) VALUES (%s,%s,%s,%s,1,%s,'Opening stock')",
                            (doc['id'], seq, items[code], D(qty), D(cost)))
        # Stock enters at item value. The old ledgers didn't carry it (SQL Account values stock only at period end;
        # Peachtree's costs were zero), so the difference is last year's closing-stock adjustment -> retained earnings.
        stock_value = sum(r2(D(q) * D(c)) for k, (q, c) in stock.items() if k in items and D(q) > 0)
        gl_stock = sum((D(a) for code, a in balances.items() if self.acc.get(code) == stock_acc), Decimal(0))
        if stock_value - gl_stock:
            seq += 1
            diff = r2(stock_value - gl_stock)
            cur.execute("INSERT INTO document_line(document_id,seq,account_id,debit,credit,description) VALUES (%s,%s,%s,%s,%s,%s)",
                        (doc['id'], seq, retained, -diff if diff < 0 else 0, diff if diff > 0 else 0, 'Closing stock valuation adjustment'))
        engine.post(cur, doc['id'])
        s = one(cur, "SELECT coalesce(sum(credit-debit),0) s FROM gl_entry WHERE document_id=%s AND account_id=%s", doc['id'], engine.acct(cur, cid, 'OB_SUSPENSE'))['s']
        self.log['opening_suspense'] = str(s)
        cur.execute("UPDATE company SET source_system=%s, source_file=%s, imported_at=now() WHERE id=%s",
                    (SOURCES[self.code]['system'], SOURCES[self.code]['file'], cid))


# ---------------- SQL Account (Rockwin) ----------------
SA_TYPE = {'CA': 'asset', 'FA': 'asset', 'OA': 'asset', 'IV': 'asset', 'CL': 'liability', 'LT': 'liability', 'OL': 'liability',
           'CP': 'equity', 'RE': 'equity', 'RV': 'equity', 'SL': 'income', 'OI': 'income', 'EO': 'income', 'SA': 'income',
           'CO': 'cogs', 'EP': 'expense', 'TX': 'expense', 'AP': 'expense'}
SA_SPECIAL = {'DC': 'AR_CONTROL', 'CC': 'AP_CONTROL', 'BA': 'BANK', 'CH': 'CASH', 'BS': 'STOCK'}


def import_sqlacc(cur, path):
    from fb import db as fbdb
    im = Importer(cur, 'ROCKWIN')
    con = fbdb(path); c = con.cursor()

    def q(sql):
        c.execute(sql); cols = [d[0].lower() for d in c.description]
        return [dict(zip(cols, r)) for r in c.fetchall()]

    accs = q("SELECT CODE, DESCRIPTION, ACCTYPE, SPECIALACCTYPE FROM GL_ACC ORDER BY CODE")
    seen = set()
    for a in accs:
        sp = SA_SPECIAL.get((a['specialacctype'] or '').strip())
        if sp in seen and sp in ('STOCK', 'AR_CONTROL', 'AP_CONTROL'): sp = None
        if (a['specialacctype'] or '').strip() in ('DR', 'CR'): continue      # created with their customer/supplier
        if a['acctype'] == 'SL' and 'SALES' not in seen: sp = 'SALES'
        if a['acctype'] == 'RE' and 'RETAINED' not in seen: sp = 'RETAINED'
        if sp: seen.add(sp)
        im.account(a['code'], a['description'], SA_TYPE.get(a['acctype'], 'expense'), sp)
    im.ensure_required()

    for r in q("""SELECT c.CODE, c.COMPANYNAME, c.AREA, c.AGENT, c.CREDITLIMIT, c.CREDITTERM, b.ADDRESS1, b.ADDRESS2, b.CITY, b.PHONE1
                  FROM AR_CUSTOMER c LEFT JOIN AR_CUSTOMERBRANCH b ON b.CODE=c.CODE AND b.BRANCHTYPE='B'"""):
        terms = ''.join(ch for ch in (r['creditterm'] or '') if ch.isdigit())
        im.customer(r['code'], r['companyname'], r['code'], address=' '.join(x for x in (r['address1'], r['address2']) if x),
                    city=r['city'], phone=r['phone1'], area=r['area'], agent=r['agent'], credit_limit=r['creditlimit'], terms=int(terms or 30))
    for r in q("SELECT CODE, COMPANYNAME FROM AP_SUPPLIER"):
        im.supplier(r['code'], r['companyname'], r['code'])

    uoms = collections.defaultdict(list)
    bcs = {(r['code'], r['uom']): r['barcode'] for r in q("SELECT CODE, UOM, BARCODE FROM ST_ITEM_BARCODE")}
    for r in q("SELECT CODE, UOM, RATE, REFPRICE, REFCOST FROM ST_ITEM_UOM ORDER BY CODE, RATE"):
        uoms[r['code']].append((r['uom'], r['rate'], r['refprice'] or 0, bcs.get((r['code'], r['uom']))))
    refcost = {r['code']: r['refcost'] for r in q("SELECT CODE, REFCOST FROM ST_ITEM_UOM WHERE RATE=1")}
    for r in q("SELECT CODE, DESCRIPTION, STOCKGROUP, REORDERLEVEL FROM ST_ITEM WHERE ISACTIVE IS NOT FALSE"):
        im.item(r['code'], r['description'], r['stockgroup'], uoms.get(r['code']) or [('UNIT', 1, 0, None)], reorder=r['reorderlevel'] or 0)

    stock = {}
    for r in q("""SELECT ITEMCODE, SUM(QTY) QTY, SUM(CASE WHEN QTY>0 THEN QTY*COST END) INV, SUM(CASE WHEN QTY>0 THEN QTY END) INQ
                  FROM ST_TR GROUP BY ITEMCODE"""):
        cost = (D(r['inv']) / D(r['inq'])) if r['inq'] and r['inv'] else D(refcost.get(r['itemcode']))
        stock[r['itemcode']] = (r['qty'], cost)
    bal = {r['code']: D(r['n']) for r in q("SELECT CODE, SUM(LOCALDR-LOCALCR) N FROM GL_TRANS WHERE CANCELLED IS NOT TRUE GROUP BY CODE")}
    as_at = q("SELECT MAX(POSTDATE) D FROM GL_TRANS")[0]['d']
    con.close()
    im.opening(as_at, bal, stock)
    return im.log


# ---------------- Peachtree (Mustawa) ----------------
PT_TYPE = {0: 'asset', 1: 'asset', 2: 'asset', 4: 'asset', 5: 'asset', 6: 'asset', 8: 'asset', 10: 'liability', 12: 'liability',
           14: 'liability', 16: 'equity', 18: 'equity', 19: 'equity', 21: 'income', 23: 'cogs', 24: 'expense'}


def import_peachtree(cur, path):
    import btrieve as bt
    im = Importer(cur, 'MUSTAWA')
    folder = tempfile.mkdtemp(prefix='msb_ptb_')
    try:
        zipfile.ZipFile(path).extractall(folder)
        T = lambda t, cols=None: list(bt.table(folder, t, cols))
        chart = {a['GLAcntNumber']: a for a in T('Chart', ['GLAcntNumber', 'AccountID', 'AccountDescription', 'AccountType'])}
        hdr = {h['PostOrder']: h for h in T('JrnlHdr', ['PostOrder', 'JrnlKey_Journal', 'TransactionDate'])}
        rows = T('JrnlRow', ['PostOrder', 'GLAcntNumber', 'Amount', 'ItemRecordNumber', 'Quantity', 'RowType'])
        customers = T('Customers', ['CustomerID', 'Customer_Bill_Name', 'Bill_Addr1', 'Bill_City', 'Phone_Number', 'Terms_CreditLimit', 'Terms_DueDays'])
        vendors = T('Vendors', ['VendorID', 'VendorName', 'Address1', 'PhoneNumber'])
        items = T('LineItem', ['ItemRecordNumber', 'ItemID', 'ItemDescription', 'ItemClass', 'StockingUM', 'PriceLevel1Amount', 'UPC_SKU'])
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    # customers / suppliers own the AR / AP accounts the bookkeeper created for them (matched by code or name)
    by_id = {a['AccountID'].upper(): a for a in chart.values()}
    by_name = {(a['AccountType'], a['AccountDescription'].upper()): a for a in chart.values()}
    # each ledger account can belong to only one customer/supplier; a second match gets its own new account
    taken = set()
    def claim(a):
        if not a or a['AccountID'] in taken: return None
        taken.add(a['AccountID']); return a
    cust_acc = {c['CustomerID']: claim(by_id.get('R' + c['CustomerID'].upper()) or by_name.get((1, c['Customer_Bill_Name'].upper()))) for c in customers}
    vend_acc = {v['VendorID']: claim(by_id.get('P' + v['VendorID'].upper()) or by_name.get((10, v['VendorName'].upper()))) for v in vendors}
    owned = {a['AccountID'] for a in list(cust_acc.values()) + list(vend_acc.values()) if a}

    # cash vs bank: a name with CASH is never the bank; the bank is the first account named like a bank
    # (BANK, BIBD, Baiduri, BIBD, HSBC, Standard Chartered, TAIB, "A/C"), else the first non-cash account
    BANK_WORDS = ('BANK', 'BIBD', 'BAIDURI', 'HSBC', 'STANDARD CHARTERED', 'TAIB', 'MAYBANK', 'RHB', 'CIMB', 'A/C', 'ACCOUNT')
    t0 = sorted((a for a in chart.values() if a['AccountType'] == 0 and a['AccountID'] not in owned), key=lambda a: a['AccountID'])
    cash_bank = {}
    cash = next((a for a in t0 if 'CASH' in a['AccountDescription'].upper()), None)
    bank = next((a for a in t0 if 'CASH' not in a['AccountDescription'].upper() and any(w in a['AccountDescription'].upper() for w in BANK_WORDS)), None) \
        or next((a for a in t0 if 'CASH' not in a['AccountDescription'].upper()), None)
    if cash: cash_bank[cash['AccountID']] = 'CASH'
    if bank: cash_bank[bank['AccountID']] = 'BANK'
    cur.execute("UPDATE account SET special=NULL WHERE company_id=%s AND special IN ('CASH','BANK')", (im.cid,))

    seen = set()
    for a in sorted(chart.values(), key=lambda a: a['AccountID']):
        if a['AccountID'] in owned: continue
        t = a['AccountType']; name = a['AccountDescription']; sp = None
        if t == 0: sp = cash_bank.get(a['AccountID'])
        elif t == 2 and 'STOCK' not in seen: sp = 'STOCK'
        elif t == 21 and name.upper() == 'SALES' and 'SALES' not in seen: sp = 'SALES'
        elif t == 23 and name.upper() == 'COST OF SALES' and 'COGS' not in seen: sp = 'COGS'
        elif t == 18 and 'RETAINED' not in seen: sp = 'RETAINED'
        if sp: seen.add(sp)
        im.account(a['AccountID'], name, PT_TYPE.get(t, 'expense'), sp)
    im.ensure_required()

    for c in customers:
        a = cust_acc[c['CustomerID']]
        im.customer(c['CustomerID'], c['Customer_Bill_Name'] or c['CustomerID'], a['AccountID'] if a else 'C-' + c['CustomerID'],
                    address=c['Bill_Addr1'], city=c['Bill_City'], phone=c['Phone_Number'], credit_limit=c['Terms_CreditLimit'], terms=c['Terms_DueDays'] or 30)
    for v in vendors:
        a = vend_acc[v['VendorID']]
        im.supplier(v['VendorID'], v['VendorName'] or v['VendorID'], a['AccountID'] if a else 'S-' + v['VendorID'], address=v['Address1'], phone=v['PhoneNumber'])
    # AR/AP accounts that belong to no customer/supplier record still need importing (their balances are real)
    for a in chart.values():
        if a['AccountID'] not in im.acc:
            special = 'CUSTOMER' if a['AccountType'] == 1 else None
            im.account(a['AccountID'], a['AccountDescription'], PT_TYPE.get(a['AccountType'], 'expense'), special,
                       engine.acct(cur, im.cid, 'AR_CONTROL') if special else None)

    by_rec = {i['ItemRecordNumber']: i for i in items}
    for i in items:
        im.item(i['ItemID'], i['ItemDescription'], str(i['ItemClass'] or ''), [(i['StockingUM'] or 'UNIT', 1, i['PriceLevel1Amount'] or 0, i['UPC_SKU'] or None)])

    bal = collections.Counter(); qty = collections.Counter(); cost_in = collections.Counter(); qty_in = collections.Counter()
    for r in rows:
        h = hdr.get(r['PostOrder'])
        if not h or h['JrnlKey_Journal'] == 11: continue           # sales orders never post
        acc = chart.get(r['GLAcntNumber'])
        if acc: bal[acc['AccountID']] += D(r['Amount'])
        it = by_rec.get(r['ItemRecordNumber'])
        if it and r['RowType'] == 0 and r['Quantity']:
            if h['JrnlKey_Journal'] == 4:
                qty[it['ItemID']] += D(r['Quantity']); qty_in[it['ItemID']] += D(r['Quantity']); cost_in[it['ItemID']] += D(r['Amount'])
            elif h['JrnlKey_Journal'] == 3:
                qty[it['ItemID']] -= D(r['Quantity'])
    stock = {k: (q, (cost_in[k] / qty_in[k]) if qty_in[k] else 0) for k, q in qty.items()}
    as_at = max(h['TransactionDate'] for h in hdr.values() if h['TransactionDate'])
    im.opening(as_at, bal, stock)
    return im.log


def run(cur, company_code):
    src = SOURCES[company_code]
    if not os.path.exists(src['file']): raise Rule(f"Source file not found: {src['file']}")
    return (import_sqlacc if company_code == 'ROCKWIN' else import_peachtree)(cur, src['file'])
