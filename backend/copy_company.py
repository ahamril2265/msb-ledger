"""Copy one group company's items (with stock), customers and suppliers into another.
Same code in both = the same thing: the target keeps its own record and only gains the stock.
Stock arrives on one 'TI' (transfer in) document at the source's average cost, credited to 'Due to <source>',
so the target's books stay balanced. Safe to re-run: records are only added once, stock is only transferred once.
usage: python copy_company.py ROCKWIN MUSTAWA"""
import sys
from decimal import Decimal
from db import tx, one, all_, D
import engine, importer


def copy_into(cur, src_code, dst_code, user_id=None):
    src = one(cur, "SELECT id, name FROM company WHERE code=%s", src_code)['id']
    dst = one(cur, "SELECT id, name FROM company WHERE code=%s", dst_code)
    dst_id = dst['id']
    ref = f'COPY-{src_code}'
    log = {'items_added': 0, 'items_matched': 0, 'stock_lines': 0, 'stock_value': Decimal(0), 'customers_added': 0, 'suppliers_added': 0}
    im = importer.Importer(cur, dst_code); im.acc = {}

    # the liability that balances the stock coming in
    if not one(cur, "SELECT 1 FROM account WHERE company_id=%s AND special='DUE_SISTER'", dst_id):
        src_name = one(cur, "SELECT name FROM company WHERE id=%s", src)['name']
        im.account('MSB-2900', f'Due to {src_name} (stock transferred)', 'liability', 'DUE_SISTER')

    # items and pack sizes
    dst_items = {r['code']: r['id'] for r in all_(cur, "SELECT id, code FROM item WHERE company_id=%s", dst_id)}
    for it in all_(cur, "SELECT * FROM item WHERE company_id=%s AND active", src):
        uoms = all_(cur, "SELECT uom, rate, price, barcode FROM item_uom WHERE item_id=%s", it['id'])
        if it['code'] in dst_items:
            log['items_matched'] += 1
            for u in uoms:   # add pack sizes the target doesn't have yet
                cur.execute("INSERT INTO item_uom VALUES (%s,%s,%s,%s,%s) ON CONFLICT (item_id,uom) DO NOTHING",
                            (dst_items[it['code']], u['uom'], u['rate'], u['price'], u['barcode']))
            continue
        row = one(cur, """INSERT INTO item(company_id,code,description,item_group,base_uom,sell_price,barcode,reorder_level,stock_control)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", dst_id, it['code'], it['description'], it['item_group'],
                  it['base_uom'], it['sell_price'], it['barcode'], it['reorder_level'], it['stock_control'])
        for u in uoms:
            cur.execute("INSERT INTO item_uom VALUES (%s,%s,%s,%s,%s)", (row['id'], u['uom'], u['rate'], u['price'], u['barcode']))
        dst_items[it['code']] = row['id']; log['items_added'] += 1

    # stock: once only
    if not one(cur, "SELECT 1 FROM document WHERE company_id=%s AND doc_type='TI' AND reference=%s AND status='posted'", dst_id, ref):
        stock = all_(cur, "SELECT code, qty_on_hand q, avg_cost a FROM item WHERE company_id=%s AND active AND stock_control AND qty_on_hand > 0", src)
        if stock:
            no = engine.next_no(cur, dst_id, 'TI')
            d = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,description,reference,created_by)
                            VALUES (%s,'TI',%s,current_date,%s,%s,%s) RETURNING id""", dst_id, no, f'Stock copied from {src_code}', ref, user_id)
            for i, s in enumerate(stock):
                cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom_rate,unit_cost,amount)
                               VALUES (%s,%s,%s,%s,%s,1,%s,%s)""", (d['id'], i + 1, dst_items[s['code']], f"{s['code']} from {src_code}", s['q'], s['a'],
                                                                   round(D(s['q']) * D(s['a']), 2)))
            log['stock_value'] = engine.post(cur, d['id'], user_id); log['stock_lines'] = len(stock)

    # customers and suppliers (without balances: what Rockwin's customers owe stays in Rockwin's books)
    have = {r['code'] for r in all_(cur, "SELECT code FROM customer WHERE company_id=%s", dst_id)}
    for cu in all_(cur, "SELECT * FROM customer WHERE company_id=%s AND active", src):
        if cu['code'] in have: continue
        im.customer(cu['code'], cu['name'], 'C-' + cu['code'], address=cu['address'], city=cu['city'], phone=cu['phone'], area=cu['area'],
                    agent=cu['agent'], credit_limit=cu['credit_limit'], terms=cu['credit_term_days'])
        log['customers_added'] += 1
    have = {r['code'] for r in all_(cur, "SELECT code FROM supplier WHERE company_id=%s", dst_id)}
    for s in all_(cur, "SELECT * FROM supplier WHERE company_id=%s AND active", src):
        if s['code'] in have: continue
        im.supplier(s['code'], s['name'], 'S-' + s['code'], address=s['address'], phone=s['phone'])
        log['suppliers_added'] += 1
    engine.audit(cur, dst_id, user_id, 'company', dst_id, 'copy', {'from': src_code, **{k: str(v) for k, v in log.items()}})
    return log


if __name__ == '__main__':
    with tx() as cur:
        print(copy_into(cur, sys.argv[1], sys.argv[2]))
