"""Build a demo database with SAMPLE data only: the two company names, and everything else made up
(chart of accounts, customers, suppliers, products, opening balances and three months of activity).
No customer, supplier, product, balance or transaction comes from the companies' real books.

    python seed_sample.py --yes            # local database
    $env:DATABASE_URL="<neon url>"; python seed_sample.py --yes     # Neon (the live site)

WARNING: this deletes everything in the target database first."""
import datetime, os, random, sys
from decimal import Decimal
from db import tx, one, all_, r2, DSN
import engine, migrate, seed_demo
from passwords import new_password, hash_password

random.seed(2026)

COMPANIES = [('ROCKWIN', 'Rockwin Sdn Bhd'), ('MUSTAWA', 'Mustawa Sdn Bhd')]
USERS = [('owner', 'Business Owner', 'admin'), ('books', 'Bookkeeper', 'bookkeeper'), ('counter', 'Counter Sales', 'sales'),
         ('store', 'Storekeeper', 'store'), ('ali', 'Ali (Field Sales)', 'field_sales'), ('siti', 'Siti (Field Sales)', 'field_sales'),
         ('till1', 'Nur (Cashier)', 'cashier')]

# code, name, type, special
CHART = [
    ('1000', 'Cash in Hand', 'asset', 'CASH'), ('1010', 'Bank - Current Account', 'asset', 'BANK'),
    ('1020', 'Bank - Savings Account', 'asset', None), ('1100', 'Trade Debtors (control)', 'asset', 'AR_CONTROL'),
    ('1200', 'Stock', 'asset', 'STOCK'), ('1300', 'Deposits & Prepayments', 'asset', None),
    ('1500', 'Motor Vehicles', 'asset', None), ('1510', 'Office Equipment', 'asset', None),
    ('2100', 'Trade Creditors (control)', 'liability', 'AP_CONTROL'), ('2150', 'Goods Received Not Invoiced', 'liability', 'GRNI'),
    ('2200', 'Accruals', 'liability', None), ('2500', 'Hire Purchase - Vehicle', 'liability', None),
    ('3000', 'Share Capital', 'equity', None), ('3100', 'Retained Earnings', 'equity', 'RETAINED'),
    ('3900', 'Opening Balance Suspense', 'equity', 'OB_SUSPENSE'),
    ('4000', 'Sales', 'income', 'SALES'), ('4010', 'Sales Returns', 'income', 'SALES_RETURN'), ('4100', 'Other Income', 'income', None),
    ('5000', 'Cost of Goods Sold', 'cogs', 'COGS'), ('5010', 'Purchases (non-stock)', 'cogs', 'PURCHASES'),
    ('5020', 'Stock Adjustments', 'cogs', 'STOCK_ADJ'),
    ('6000', 'Rent', 'expense', None), ('6010', 'Salaries & Wages', 'expense', None), ('6020', 'Electricity & Water', 'expense', None),
    ('6030', 'Transport & Fuel', 'expense', None), ('6040', 'Bank Charges', 'expense', None), ('6050', 'Office Supplies', 'expense', None),
]

# Fictional shops. Codes are made up. The last one is the sister company (shows inter-company elimination).
CUSTOMERS = {
    'ROCKWIN': ['Kedai Runcit Sinar Baru', 'Pasar Mini Seri Damai', 'Restoran Selera Kampung', 'Kafe Teh Tarik Sentosa', 'Kedai Serbaneka Bintang Timur',
                'Gerai Makan Nasi Katok Jaya', 'Pasar Raya Mutiara Indah', 'Syarikat Borong Cahaya Harapan', 'Kedai Kek & Roti Mawar',
                'Katering Sri Melati', 'Kedai Runcit Pelangi', 'Restoran Ikan Bakar Pantai'],
    'MUSTAWA': ['Kedai Runcit Anggerek', 'Kafe Kopi Senja', 'Gerai Satay Bukit', 'Pasar Mini Teratai', 'Restoran Mee Sup Seri',
                'Kedai Serbaneka Purnama', 'Katering Delima', 'Kedai Bunga & Hadiah Kasih', 'Syarikat Borong Embun Pagi', 'Kedai Makan Selera Desa'],
}
SUPPLIERS = {
    'ROCKWIN': ['Global Plastic Products (Sample) Sdn Bhd', 'Eastern Paper Mills (Sample)', 'Harbour Foil & Packaging (Sample)', 'Mustawa Sdn Bhd'],
    'MUSTAWA': ['Rockwin Sdn Bhd', 'Island Disposables Trading (Sample)', 'Coastal Cleaning Supplies (Sample)'],
}

# Sample catalogue: code, description, group, base unit, base price, (pack unit, units per pack) or None, cost as share of price
CATALOGUE = [
    ('SB1013', 'HDPE Bag 10x13 (Sample)', 'CARRY BAG', 'PKT', '0.40', ('BAG', 300), '0.58'),
    ('SB1316', 'HDPE Bag 13x16 (Sample)', 'CARRY BAG', 'PKT', '0.45', ('BAG', 200), '0.58'),
    ('SB2030', 'Garbage Bag 20x30 (Sample)', 'GARBAGE BAG', 'PKT', '1.20', ('CTN', 50), '0.60'),
    ('SB3039', 'Garbage Bag 30x39 (Sample)', 'GARBAGE BAG', 'PKT', '1.80', ('CTN', 40), '0.60'),
    ('SC0450', 'Round Container 450ml (Sample)', 'CONTAINER', 'PKT', '2.70', ('CTN', 20), '0.62'),
    ('SC0750', 'Round Container 750ml (Sample)', 'CONTAINER', 'PKT', '3.20', ('CTN', 20), '0.62'),
    ('SC1000', 'Rectangle Container 1000ml (Sample)', 'CONTAINER', 'PKT', '3.60', ('CTN', 20), '0.62'),
    ('SL0650', 'Lunch Box 650ml (Sample)', 'LUNCH BOX', 'PKT', '2.40', ('CTN', 25), '0.60'),
    ('SL0950', 'Lunch Box 2-Compartment (Sample)', 'LUNCH BOX', 'PKT', '2.90', ('CTN', 25), '0.60'),
    ('SP0080', 'Paper Cup 8oz (Sample)', 'PAPER CUP', 'PKT', '2.10', ('CTN', 20), '0.60'),
    ('SP0120', 'Paper Cup 12oz (Sample)', 'PAPER CUP', 'PKT', '2.60', ('CTN', 20), '0.60'),
    ('SP0900', 'Paper Plate 9in (Sample)', 'PAPER PLATE', 'PKT', '1.90', ('CTN', 30), '0.60'),
    ('SU0016', 'Plastic Cup 16oz (Sample)', 'PLASTIC CUP', 'PKT', '2.20', ('CTN', 20), '0.60'),
    ('SU0022', 'Plastic Cup 22oz (Sample)', 'PLASTIC CUP', 'PKT', '2.80', ('CTN', 20), '0.60'),
    ('SS0008', 'Straw 8in (Sample)', 'STRAW', 'PKT', '0.60', ('OUTER', 12), '0.55'),
    ('SS0010', 'Bubble Tea Straw (Sample)', 'STRAW', 'PKT', '1.30', ('OUTER', 12), '0.55'),
    ('SK0065', 'Plastic Fork 6.5in (Sample)', 'CUTLERY', 'PKT', '0.70', ('CTN', 40), '0.57'),
    ('SK0066', 'Plastic Spoon 6.5in (Sample)', 'CUTLERY', 'PKT', '0.70', ('CTN', 40), '0.57'),
    ('SF0030', 'Aluminium Foil 30cm (Sample)', 'FOIL & WRAP', 'ROLL', '6.50', ('CTN', 12), '0.65'),
    ('SF0045', 'Food Wrap 45cm (Sample)', 'FOIL & WRAP', 'ROLL', '8.90', ('CTN', 6), '0.65'),
    ('ST1350', 'Aluminium Tray 1350ml (Sample)', 'ALUMINIUM TRAY', 'PCS', '0.15', ('PKT', 100), '0.60'),
    ('ST4900', 'Aluminium Tray 4900ml (Sample)', 'ALUMINIUM TRAY', 'PCS', '0.45', ('PKT', 50), '0.60'),
    ('SG0001', 'Nitrile Gloves M (Sample)', 'GLOVES', 'BOX', '9.50', ('CTN', 10), '0.66'),
    ('SG0002', 'Vinyl Gloves L (Sample)', 'GLOVES', 'BOX', '7.80', ('CTN', 10), '0.66'),
    ('SX0001', 'Packing Tape 48mm (Sample)', 'TAPE', 'ROLL', '2.20', ('CTN', 36), '0.55'),
    ('SX0002', 'Rubber Band 500g (Sample)', 'RUBBER BAND', 'PKT', '6.00', None, '0.60'),
    ('SN0001', 'Polynet Fruit Bag (Sample)', 'POLYNET', 'PKT', '3.50', ('BAG', 20), '0.60'),
    ('SZ0001', 'Kraft Paper Bag M (Sample)', 'PAPER BAG', 'PKT', '4.20', ('CTN', 10), '0.62'),
]


def build(cur, with_companies=True):
    cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    here = os.path.dirname(__file__)
    cur.execute(open(os.path.join(here, 'schema.sql')).read())
    migrate.apply(cur)
    if not with_companies: return []       # brand-new system: no logins either; the setup wizard creates the owner
    made = [(u, new_password()) for u, _, _ in USERS]         # printed once by the caller
    for (u, n, r), (_, pw) in zip(USERS, made):
        cur.execute("INSERT INTO app_user(username,full_name,role,password_hash,must_change,password_expires) VALUES (%s,%s,%s,%s,true,now() + interval '24 hours')",
                    (u, n, r, hash_password(pw)))
    as_at = (datetime.date.today().replace(day=1) - datetime.timedelta(days=95)).replace(day=1)   # before the demo activity
    for n, (code, name) in enumerate(COMPANIES):
        cid = one(cur, "INSERT INTO company(code,name,source_system,source_file) VALUES (%s,%s,'Sample data','seed_sample.py') RETURNING id", code, name)['id']
        acc = {}
        for c, nm, t, sp in CHART:
            acc[c] = one(cur, "INSERT INTO account(company_id,code,name,type,special) VALUES (%s,%s,%s,%s,%s) RETURNING id", cid, c, nm, t, sp)['id']
        if code == 'MUSTAWA':
            acc['2900'] = one(cur, "INSERT INTO account(company_id,code,name,type,special) VALUES (%s,'2900','Due to Rockwin Sdn Bhd','liability','DUE_SISTER') RETURNING id", cid)['id']
        # customers and suppliers: each owns a sub-account, as in SQL Account
        prefix = 'R' if code == 'ROCKWIN' else 'M'
        for i, name_ in enumerate(CUSTOMERS[code] + (['Mustawa Sdn Bhd'] if code == 'ROCKWIN' else []), 1):
            ccode = f'{prefix}C{i:03d}'
            a = one(cur, "INSERT INTO account(company_id,code,name,type,special,parent_id) VALUES (%s,%s,%s,'asset','CUSTOMER',%s) RETURNING id", cid, ccode, name_, acc['1100'])['id']
            cur.execute("""INSERT INTO customer(company_id,code,name,city,phone,area,credit_limit,credit_term_days,account_id)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (cid, ccode, name_, random.choice(['Bandar Seri Begawan', 'Gadong', 'Kiulap', 'Tutong', 'Kuala Belait', 'Seria']),
                           f'+673 7{random.randint(100000, 999999)}', random.choice(['BSB', 'TUTONG', 'BELAIT']), random.choice([3000, 5000, 8000, 15000]), random.choice([30, 30, 60]), a))
        for i, name_ in enumerate(SUPPLIERS[code], 1):
            scode = f'{prefix}S{i:03d}'
            a = one(cur, "INSERT INTO account(company_id,code,name,type,special,parent_id) VALUES (%s,%s,%s,'liability','SUPPLIER',%s) RETURNING id", cid, scode, name_, acc['2100'])['id']
            cur.execute("INSERT INTO supplier(company_id,code,name,phone,account_id) VALUES (%s,%s,%s,%s,%s)", (cid, scode, name_, f'+673 2{random.randint(100000, 999999)}', a))
        # products: prices a little higher at the retail company. Barcodes in the in-store range (20...) so they match no real product.
        stock = []
        for j, (icode, desc, group, base, price, pack, cost_share) in enumerate(CATALOGUE):
            p = r2(Decimal(price) * (Decimal('1.15') if code == 'MUSTAWA' else 1))
            bc = f'2{n}{j:04d}000001'
            iid = one(cur, """INSERT INTO item(company_id,code,description,item_group,base_uom,sell_price,barcode,reorder_level)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", cid, icode, desc, group, base, p, bc, 0)['id']
            cur.execute("INSERT INTO item_uom VALUES (%s,%s,1,%s,%s)", (iid, base, p, bc))
            if pack:
                cur.execute("INSERT INTO item_uom VALUES (%s,%s,%s,%s,%s)", (iid, pack[0], pack[1], r2(p * pack[1] * Decimal('0.95')), f'2{n}{j:04d}000002'))
            qty = (pack[1] if pack else 10) * random.randint(30, 90)
            stock.append((iid, qty, (Decimal(price) * Decimal(cost_share)).quantize(Decimal('0.000001'))))
        # opening position, balanced: bank, cash, fixed assets, stock  =  share capital + vehicle loan + retained earnings
        doc = one(cur, "INSERT INTO document(company_id,doc_type,doc_no,doc_date,description) VALUES (%s,'OB','OB-00001',%s,'Opening balances (sample)') RETURNING id", cid, as_at)['id']
        stock_value = sum(r2(q * c) for _, q, c in stock)
        dr = {'1010': Decimal(60000 if code == 'ROCKWIN' else 25000), '1000': Decimal(1500), '1500': Decimal(48000), '1510': Decimal(9500)}
        cr = {'3000': Decimal(100000), '2500': Decimal(30000)}
        cr['3100'] = sum(dr.values()) + stock_value - sum(cr.values())
        seq = 0
        for c, v in list(dr.items()) + [(k, -v) for k, v in cr.items()]:
            seq += 1
            cur.execute("INSERT INTO document_line(document_id,seq,account_id,debit,credit,description) VALUES (%s,%s,%s,%s,%s,'Opening balance')",
                        (doc, seq, acc[c], v if v > 0 else 0, -v if v < 0 else 0))
        for iid, q, c in stock:
            seq += 1
            cur.execute("INSERT INTO document_line(document_id,seq,item_id,qty,uom_rate,unit_cost,description) VALUES (%s,%s,%s,%s,1,%s,'Opening stock')", (doc, seq, iid, q, c))
        engine.post(cur, doc)
    migrate.one_owner(cur)
    return made


def expenses(cur, code):
    """Monthly running costs, so the profit & loss has expenses."""
    cid = one(cur, "SELECT id FROM company WHERE code=%s", code)['id']
    acc = {r['code']: r['id'] for r in all_(cur, "SELECT id, code FROM account WHERE company_id=%s", cid)}
    bank = acc['1010']
    owner = one(cur, "SELECT id FROM app_user WHERE username='owner'")['id']
    day = seed_demo.START
    while day <= seed_demo.TODAY:
        if day.day == 1:
            for c, amt, desc in [('6000', 2500 if code == 'ROCKWIN' else 1800, 'Rent'), ('6010', 7800 if code == 'ROCKWIN' else 4200, 'Salaries'),
                                 ('6020', random.randint(380, 620), 'Electricity & water'), ('6030', random.randint(300, 700), 'Fuel'),
                                 ('6040', 25, 'Bank charges')]:
                no = engine.next_no(cur, cid, 'JE')
                d = one(cur, "INSERT INTO document(company_id,doc_type,doc_no,doc_date,description,reference,created_by) VALUES (%s,'JE',%s,%s,%s,'DEMO',%s) RETURNING id",
                        cid, no, day, f'{desc} (sample)', owner)['id']
                cur.execute("INSERT INTO document_line(document_id,seq,account_id,debit,credit,description) VALUES (%s,1,%s,%s,0,%s),(%s,2,%s,0,%s,%s)",
                            (d, acc[c], amt, desc, d, bank, amt, desc))
                engine.post(cur, d, owner)
        day += datetime.timedelta(days=1)


def locations(cur, code):
    """A shop and a van besides the main store, with part of the stock moved there, so stock can be shown per place. The till sells from the shop."""
    cid = one(cur, "SELECT id FROM company WHERE code=%s", code)['id']
    owner = one(cur, "SELECT id FROM app_user WHERE username='owner'")['id']
    main = engine.default_location(cur, cid)
    cur.execute("UPDATE stock_location SET name='Main store' WHERE id=%s", (main,))
    day = one(cur, "SELECT max(doc_date) d FROM document WHERE company_id=%s", cid)['d']
    stock = all_(cur, """SELECT i.id, i.base_uom, floor(least(sum(m.qty), i.qty_on_hand)) q FROM item i JOIN stock_move m ON m.item_id=i.id
                          WHERE i.company_id=%s GROUP BY i.id ORDER BY i.code""", cid)
    for name, is_till, every, share in (('Shop', True, 1, Decimal('0.25')), ('Delivery van', False, 3, Decimal('0.05'))):
        to = one(cur, "INSERT INTO stock_location(company_id,name,is_till) VALUES (%s,%s,%s) RETURNING id", cid, name, is_till)['id']
        lines = [(s, int(s['q'] * share)) for s in stock[::every] if int(s['q'] * share) > 0]
        d = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,location_id,to_location_id,description,reference,created_by)
                        VALUES (%s,'ST',%s,%s,%s,%s,%s,'DEMO',%s) RETURNING id""", cid, engine.next_no(cur, cid, 'ST'), day, main, to, f'Stock for the {name.lower()} (sample)', owner)['id']
        for i, (s, q) in enumerate(lines, 1):
            cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom,uom_rate)
                           VALUES (%s,%s,%s,(SELECT description FROM item WHERE id=%s),%s,%s,1)""", (d, i, s['id'], s['id'], q, s['base_uom']))
        engine.post(cur, d, owner)


if __name__ == '__main__':
    empty = '--empty' in sys.argv
    if '--yes' not in sys.argv:
        what = 'leaves it completely empty (the first visit to /admin runs the setup wizard, which creates the owner login)' if empty else 'fills it with sample data'
        sys.exit(f"This DELETES everything in {DSN.split('@')[-1].split('?')[0]} and {what}.\nRun again with --yes to go ahead.")
    with tx() as cur:
        logins = build(cur, with_companies=not empty)
    if empty:
        sys.exit("Fresh start ready: no companies and no logins. Open /admin to run the setup wizard; it creates the owner login at the end.")
    for code, _ in COMPANIES:
        with tx() as cur:
            seed_demo.seed_company(cur, code)
            expenses(cur, code)
            locations(cur, code)
    print('Sample data ready: 2 companies,', sum(len(v) for v in CUSTOMERS.values()) + 1, 'customers,', len(CATALOGUE), 'products each, 3 months of activity.')
    print('\nLogins. Write these down: the passwords are not shown again.')
    for u, pw in logins: print(f'  {u:10} {pw}')
