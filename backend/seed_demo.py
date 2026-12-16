"""Generate ~3 months of clearly-labelled DEMO activity on top of the imported data, so dashboards and reports
have something to show. Every demo document carries the reference 'DEMO'.  usage: python seed_demo.py"""
import datetime, random
from decimal import Decimal
from db import tx, one, all_, r2
import engine

random.seed(7)
TODAY = datetime.date.today()
START = (TODAY.replace(day=1) - datetime.timedelta(days=62)).replace(day=1)


def mk(cur, cid, t, day, lines, **kw):
    no = engine.next_no(cur, cid, t)
    d = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,customer_id,supplier_id,bank_account_id,total,description,reference,source_doc_id,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'DEMO',%s,%s) RETURNING id""", cid, t, no, day, kw.get('cust'), kw.get('supp'),
            kw.get('bank'), kw.get('total', 0), kw.get('desc', 'Demo data'), kw.get('src'), kw.get('user'))
    tot = Decimal(0)
    for i, (item, qty, price, uom, rate) in enumerate(lines):
        amt = r2(Decimal(qty) * Decimal(price)); tot += amt
        cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom,uom_rate,unit_price,amount)
                       SELECT %s,%s,id,description,%s,%s,%s,%s,%s FROM item WHERE id=%s""", (d['id'], i + 1, qty, uom, rate, price, amt, item))
    if lines: cur.execute("UPDATE document SET total=%s WHERE id=%s", (tot, d['id']))
    return d['id']


def seed_company(cur, code):
    cid = one(cur, "SELECT id FROM company WHERE code=%s", code)['id']
    if one(cur, "SELECT 1 FROM document WHERE company_id=%s AND reference='DEMO' LIMIT 1", cid):
        print(code, 'demo data already present'); return
    A = lambda s: engine.acct(cur, cid, s)
    owner = one(cur, "SELECT id FROM app_user WHERE username='owner'")['id']
    items = all_(cur, """SELECT i.id, i.base_uom, i.sell_price, i.avg_cost FROM item i WHERE i.company_id=%s AND i.sell_price > 0
                         ORDER BY i.qty_on_hand DESC, i.id LIMIT 40""", cid)
    if len(items) < 10:   # Peachtree items often have no list price: price them from cost or a default
        items = all_(cur, "SELECT id, base_uom, sell_price, avg_cost FROM item WHERE company_id=%s ORDER BY id LIMIT 40", cid)
    # sell in the largest pack that has a price (e.g. BAG of 300) so amounts look realistic
    for it in items:
        u = one(cur, "SELECT uom, rate, price FROM item_uom WHERE item_id=%s AND price > 0 ORDER BY rate DESC LIMIT 1", it['id'])
        it['uom'], it['rate'] = (u['uom'], u['rate']) if u else (it['base_uom'], 1)
        if u: it['sell_price'] = u['price']
        if not it['sell_price']:
            it['sell_price'] = r2(Decimal(it['avg_cost'] or 0) * Decimal('1.35')) or Decimal(random.choice([4, 6.5, 9, 12, 18, 25]))
            cur.execute("UPDATE item SET sell_price=%s WHERE id=%s", (it['sell_price'], it['id']))
    custs = [r['id'] for r in all_(cur, "SELECT id FROM customer WHERE company_id=%s ORDER BY id LIMIT 25", cid)]
    supps = [r['id'] for r in all_(cur, "SELECT id FROM supplier WHERE company_id=%s ORDER BY id LIMIT 3", cid)]
    # reorder levels so alerts are meaningful
    # opening restock so demo sales never drive stock negative
    need = [it for it in items if one(cur, "SELECT qty_on_hand q FROM item WHERE id=%s", it['id'])['q'] < 60 * it['rate']]
    if need and supps:
        engine.post(cur, mk(cur, cid, 'PI', START, [(it['id'], 60, r2(Decimal(it['sell_price']) * Decimal('0.62')), it['uom'], it['rate']) for it in need],
                            supp=supps[0], user=owner, desc='Demo opening restock'))
    for it in items:
        cur.execute("UPDATE item SET reorder_level=greatest(reorder_level, round(greatest(qty_on_hand,0)*0.45 + 20*%s)) WHERE id=%s", (it['rate'], it['id']))

    day = START
    while day <= TODAY:
        if day.weekday() < 6:
            low = [it for it in items if one(cur, "SELECT qty_on_hand q FROM item WHERE id=%s", it['id'])['q'] < 40 * it['rate']]
            if (day.day in (1, 15) or len(low) > 6) and supps and low:   # restock what is running low
                lines = [(it['id'], random.choice([60, 80, 120]), r2(Decimal(it['sell_price']) * Decimal(random.choice(['0.60', '0.62', '0.65']))), it['uom'], it['rate'])
                         for it in low]
                engine.post(cur, mk(cur, cid, 'PI', day, lines, supp=random.choice(supps), user=owner, desc='Demo restock'))
            for _ in range(random.randint(1, 3)):
                lines = [(it['id'], random.randint(2, 20), it['sell_price'], it['uom'], it['rate']) for it in random.sample(items, random.randint(1, 4))]
                engine.post(cur, mk(cur, cid, 'IV', day, lines, cust=random.choice(custs), user=owner))
            if random.random() < 0.6:
                lines = [(it['id'], random.randint(1, 5), it['sell_price'], it['uom'], it['rate']) for it in random.sample(items, 2)]
                engine.post(cur, mk(cur, cid, 'CS', day, lines, bank=A('CASH'), user=owner, desc='Demo counter sale'))
            if day.weekday() == 4:              # Friday collections
                for cu in random.sample(custs, 4):
                    open_ = one(cur, """SELECT coalesce(sum(d.total - (SELECT coalesce(sum(amount),0) FROM allocation a WHERE a.to_doc_id=d.id)),0) s
                                        FROM document d WHERE d.customer_id=%s AND d.doc_type='IV' AND d.status='posted'""", cu)['s']
                    if open_ > 0:
                        rid = mk(cur, cid, 'OR', day, [], cust=cu, bank=A('BANK'), total=r2(Decimal(open_) * Decimal(random.choice(['0.5', '1']))), user=owner, desc='Demo receipt')
                        engine.post(cur, rid); engine.auto_allocate(cur, rid)
        day += datetime.timedelta(days=1)

    # a sale to the sister company, so the combined view can show it being eliminated
    sister = one(cur, "SELECT id FROM customer WHERE company_id=%s AND name ILIKE %s LIMIT 1", cid, '%MUSTAWA%' if code == 'ROCKWIN' else '%ROCKWIN%')
    if sister:
        engine.post(cur, mk(cur, cid, 'IV', TODAY - datetime.timedelta(days=3), [(it['id'], 10, it['sell_price'], it['uom'], it['rate']) for it in items[8:10]],
                            cust=sister['id'], user=owner, desc='Demo inter-company sale'))

    # an open sales order waiting for delivery, and order requests waiting for approval
    so = mk(cur, cid, 'SO', TODAY, [(it['id'], 10, it['sell_price'], it['uom'], it['rate']) for it in items[:3]], cust=custs[0], user=owner, desc='Demo order awaiting delivery')
    engine.post(cur, so)
    for uname, cust, picks, note in [('ali', custs[1], items[3:6], 'Customer wants delivery this week'), ('siti', custs[2], items[6:8], None)]:
        u = one(cur, "SELECT id FROM app_user WHERE username=%s", uname)['id']
        n = one(cur, "SELECT count(*)+1 n FROM order_request WHERE company_id=%s", cid)['n']
        r = one(cur, "INSERT INTO order_request(company_id,req_no,customer_id,salesperson_id,note) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                cid, f'REQ-{n:05d}', cust, u, note)
        tot = Decimal(0)
        for i, it in enumerate(picks):
            q = random.randint(2, 12); amt = r2(q * Decimal(it['sell_price'])); tot += amt
            cur.execute("""INSERT INTO order_request_line(request_id,seq,item_id,qty,uom,uom_rate,unit_price,amount,submitted_qty,submitted_price)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (r['id'], i + 1, it['id'], q, it['uom'], it['rate'], it['sell_price'], amt, q, it['sell_price']))
        cur.execute("UPDATE order_request SET total=%s WHERE id=%s", (tot, r['id']))
        engine.audit(cur, cid, u, 'request', r['id'], 'submit', {'req_no': f'REQ-{n:05d}'})
    print(code, 'demo data added from', START)


if __name__ == '__main__':
    for code in ('ROCKWIN', 'MUSTAWA'):
        with tx() as cur:
            seed_company(cur, code)
