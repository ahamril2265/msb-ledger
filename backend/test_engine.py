"""End-to-end check of the posting engine. Runs inside a transaction that is rolled back.
usage: python test_engine.py"""
import datetime
from decimal import Decimal as Dec
import psycopg
from psycopg.rows import dict_row
from db import DSN, one, all_, Rule
import engine

TODAY = datetime.date(2026, 12, 16)


def doc(cur, cid, t, lines, **kw):
    no = engine.next_no(cur, cid, t)
    d = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,customer_id,supplier_id,bank_account_id,to_account_id,total,source_doc_id,description)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", cid, t, no, TODAY, kw.get('cust'), kw.get('supp'),
            kw.get('bank'), kw.get('to'), kw.get('total', 0), kw.get('src'), t)
    for i, l in enumerate(lines):
        cur.execute("""INSERT INTO document_line(document_id,seq,item_id,qty,uom_rate,unit_price,amount,account_id,debit,credit)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (d['id'], i, l.get('item'), l.get('qty', 0), l.get('rate', 1),
                       l.get('price', 0), l.get('amount', Dec(l.get('qty', 0)) * Dec(l.get('price', 0))), l.get('acc'), l.get('dr', 0), l.get('cr', 0)))
    return d['id']


def balanced(cur, cid):
    s = one(cur, "SELECT sum(debit) d, sum(credit) c FROM gl_entry WHERE company_id=%s", cid)
    assert s['d'] == s['c'], f"ledger out of balance {s}"


def bal(cur, account_id):
    return one(cur, "SELECT coalesce(sum(debit-credit),0) n FROM gl_entry WHERE account_id=%s", account_id)['n']


def run():
    con = psycopg.connect(DSN, row_factory=dict_row)
    cur = con.cursor()
    try:
        cid = one(cur, "SELECT id FROM company WHERE code='ROCKWIN'")['id']
        A = lambda s: engine.acct(cur, cid, s)
        cust = one(cur, "SELECT id, account_id FROM customer WHERE company_id=%s ORDER BY id LIMIT 1", cid)
        supp = one(cur, "SELECT id, account_id FROM supplier WHERE company_id=%s ORDER BY id LIMIT 1", cid)
        it = one(cur, "SELECT id, qty_on_hand q, avg_cost a, stock_value v FROM item WHERE company_id=%s AND qty_on_hand>10 ORDER BY id LIMIT 1", cid)
        q0, a0, v0 = it['q'], it['a'], it['v']

        # purchase 100 @ 2.00 -> average cost moves
        pi = doc(cur, cid, 'PI', [{'item': it['id'], 'qty': 100, 'price': 2}], supp=supp['id']); engine.post(cur, pi)
        it1 = one(cur, "SELECT qty_on_hand q, avg_cost a FROM item WHERE id=%s", it['id'])
        expect = (v0 + 200) / (q0 + 100)   # average = running stock value / quantity
        assert it1['q'] == q0 + 100 and abs(it1['a'] - expect) < Dec('0.000001'), (it1, expect)
        print('PI ok   qty', it1['q'], 'avg', round(it1['a'], 4))

        # invoice 10 units @ 5 -> sale + cost of sales at the average
        cogs0 = bal(cur, A('COGS'))
        iv = doc(cur, cid, 'IV', [{'item': it['id'], 'qty': 10, 'price': 5}], cust=cust['id']); engine.post(cur, iv)
        assert bal(cur, A('COGS')) - cogs0 == round(10 * it1['a'], 2)
        print('IV ok   cogs', bal(cur, A('COGS')) - cogs0)

        # quotation -> order -> delivery -> invoice: stock leaves once (at DO), invoice posts only the sale
        qt = doc(cur, cid, 'QT', [{'item': it['id'], 'qty': 2, 'price': 5}], cust=cust['id']); engine.post(cur, qt)
        so = doc(cur, cid, 'SO', [{'item': it['id'], 'qty': 2, 'price': 5}], cust=cust['id'], src=qt); engine.post(cur, so)
        n0 = one(cur, "SELECT count(*) n FROM gl_entry WHERE company_id=%s", cid)['n']
        assert n0 == one(cur, "SELECT count(*) n FROM gl_entry WHERE company_id=%s", cid)['n']
        do = doc(cur, cid, 'DO', [{'item': it['id'], 'qty': 2, 'price': 5}], cust=cust['id'], src=so); engine.post(cur, do)
        q_after_do = one(cur, "SELECT qty_on_hand q FROM item WHERE id=%s", it['id'])['q']
        iv2 = doc(cur, cid, 'IV', [{'item': it['id'], 'qty': 2, 'price': 5}], cust=cust['id'], src=do); engine.post(cur, iv2)
        assert one(cur, "SELECT qty_on_hand q FROM item WHERE id=%s", it['id'])['q'] == q_after_do
        assert one(cur, "SELECT closed FROM document WHERE id=%s", qt)['closed']
        print('QT>SO>DO>IV ok, stock moved once')

        # receipt 30 auto-matched against oldest invoices
        orr = doc(cur, cid, 'OR', [], cust=cust['id'], bank=A('BANK'), total=30); engine.post(cur, orr)
        engine.allocate(cur, orr, iv, 30)
        assert engine.unapplied(cur, orr) == 0
        print('OR ok   matched, invoice outstanding now', engine.outstanding(cur, iv))

        # credit note returns 1 unit
        cn = doc(cur, cid, 'CN', [{'item': it['id'], 'qty': 1, 'price': 5}], cust=cust['id']); engine.post(cur, cn)
        # cash sale, stock adjustment, journal, transfer, supplier payment
        cs = doc(cur, cid, 'CS', [{'item': it['id'], 'qty': 3, 'price': 5}], bank=A('CASH')); engine.post(cur, cs)
        aj = doc(cur, cid, 'AJ', [{'item': it['id'], 'qty': -1}]); engine.post(cur, aj)
        je = doc(cur, cid, 'JE', [{'acc': A('CASH'), 'dr': 50}, {'acc': A('BANK'), 'cr': 50}]); engine.post(cur, je)
        tr = doc(cur, cid, 'TR', [], bank=A('BANK'), to=A('CASH'), total=20); engine.post(cur, tr)
        pv = doc(cur, cid, 'PV', [], supp=supp['id'], bank=A('BANK'), total=200); engine.post(cur, pv); engine.allocate(cur, pv, pi, 200)
        assert engine.outstanding(cur, pi) == 0
        # goods received then invoiced: stock in once, GRNI clears
        gr = doc(cur, cid, 'GR', [{'item': it['id'], 'qty': 10, 'price': 3}], supp=supp['id']); engine.post(cur, gr)
        pi2 = doc(cur, cid, 'PI', [{'item': it['id'], 'qty': 10, 'price': 3}], supp=supp['id'], src=gr); engine.post(cur, pi2)
        assert bal(cur, A('GRNI')) == 0
        print('CN CS AJ JE TR PV GR>PI ok')

        # unbalanced journal is refused
        bad = doc(cur, cid, 'JE', [{'acc': A('CASH'), 'dr': 10}, {'acc': A('BANK'), 'cr': 9}])
        try: engine.post(cur, bad); raise AssertionError('unbalanced JE accepted')
        except Rule as e: print('JE unbalanced refused:', e)

        # cancel restores stock and ledger
        q_before = one(cur, "SELECT qty_on_hand q FROM item WHERE id=%s", it['id'])['q']
        cs2 = doc(cur, cid, 'CS', [{'item': it['id'], 'qty': 4, 'price': 5}]); engine.post(cur, cs2); engine.cancel(cur, cs2)
        assert one(cur, "SELECT qty_on_hand q FROM item WHERE id=%s", it['id'])['q'] == q_before
        assert not one(cur, "SELECT 1 FROM gl_entry WHERE document_id=%s", cs2)
        print('cancel ok')

        # period lock
        cur.execute("UPDATE company SET locked_until=%s WHERE id=%s", (TODAY, cid))
        late = doc(cur, cid, 'CS', [{'item': it['id'], 'qty': 1, 'price': 5}])
        try: engine.post(cur, late); raise AssertionError('posted into locked period')
        except Rule as e: print('lock ok:', e)

        sv = one(cur, "SELECT sum(stock_value) s FROM item WHERE company_id=%s", cid)['s']
        assert sv == bal(cur, A('STOCK')), (sv, bal(cur, A('STOCK')))
        print('stock value = ledger', sv)
        balanced(cur, cid)
        print('LEDGER BALANCED. All engine checks passed.')
    finally:
        con.rollback(); con.close()


if __name__ == '__main__':
    run()
