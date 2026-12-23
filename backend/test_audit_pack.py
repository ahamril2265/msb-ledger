"""Audit pack checks on a scratch database with the sample data (created and dropped by this script).
Run:  python test_audit_pack.py"""
import datetime, io, os, subprocess
from decimal import Decimal as Dec
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_audit_pack_check'
subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB], check=True)
subprocess.run([os.path.join(PG, 'createdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', DB], check=True)
os.environ.pop('DATABASE_URL', None); os.environ['MSB_DSN'] = f'host=localhost port=5434 user=msb dbname={DB}'
R = []
def check(name, cond, detail=''): R.append((name, bool(cond), '' if cond else str(detail)[:300]))
try:
    from db import tx, one
    with tx() as cur: cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
    from fastapi.testclient import TestClient
    import main, testkit as kit
    c = TestClient(main.app); kit.load_sample(c)
    tok = lambda u: c.post('/api/login', json={'username': u, 'password': kit.PW}).json()['token']
    me = c.get('/api/me', headers={'Authorization': 'Bearer ' + tok('owner')}).json()
    cid = {x['code']: str(x['id']) for x in me['companies']}
    H = {u: {'Authorization': 'Bearer ' + tok(u), 'X-Company': cid['ROCKWIN']} for u in ('owner', 'books', 'counter', 'store', 'till1', 'ali')}
    t = datetime.date.today(); f = t.replace(day=1) - datetime.timedelta(days=95)
    # ---- who may do what
    for u in ('counter', 'store', 'ali', 'till1'):
        check(f'{u} cannot open audit packs', c.get('/api/audit-packs', headers=H[u]).status_code == 403)
    check('bookkeeper cannot create a pack', c.post('/api/audit-packs', headers=H['books'], json={'date_from': str(f), 'date_to': str(t)}).status_code == 403)
    check('period that ends before it starts is refused', c.post('/api/audit-packs', headers=H['owner'], json={'date_from': str(t), 'date_to': str(f)}).status_code == 400)
    pid = c.post('/api/audit-packs', headers=H['owner'], json={'date_from': str(f), 'date_to': str(t)}).json()['id']
    p = c.get(f'/api/audit-packs/{pid}', headers=H['books'])
    check('bookkeeper can open the pack, read-only', p.status_code == 200 and p.json()['can_edit'] is False)
    p = c.get(f'/api/audit-packs/{pid}', headers=H['owner']).json()
    check('owner can edit the draft', p['can_edit'] is True)
    reps = {r['key']: r for r in p['reports']}
    check('all ten parts present', list(reps) == ['pl', 'bs', 'tb', 'debtors', 'creditors', 'stock', 'gl', 'journals', 'trail', 'edits'], list(reps))
    g = lambda rep, key, col='cur': Dec(next(r for r in reps[rep]['rows'] if r['key'] == key)['cells'][col])
    # ---- figures straight from the ledger agree with each other
    check('P&L: net = income - cost of sales - expenses', g('pl', 'net') == g('pl', 't-income') - g('pl', 't-cogs') - g('pl', 't-expense'))
    with tx() as cur:
        led = one(cur, """SELECT coalesce(sum(g.credit-g.debit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id JOIN document d ON d.id=g.document_id
                          WHERE g.company_id=%s AND a.type IN ('income','cogs','expense') AND g.entry_date BETWEEN %s AND %s AND d.doc_type<>'OB'""", int(cid['ROCKWIN']), f, t)['s']
        ar = one(cur, """SELECT coalesce(sum(g.debit-g.credit),0) s FROM gl_entry g JOIN account a ON a.id=g.account_id WHERE g.company_id=%s AND a.special='CUSTOMER' AND g.entry_date <= %s""", int(cid['ROCKWIN']), t)['s']
    check('P&L net profit equals the ledger', g('pl', 'net') == Dec(led), (g('pl', 'net'), led))
    check('balance sheet balances', g('bs', 't-assets') == g('bs', 'l-e') and not reps['bs']['warnings'], reps['bs']['warnings'])
    check('trial balance balances', g('tb', 'total', 'dr') == g('tb', 'total', 'cr'))
    check('debtors ageing total equals trade debtors in the ledger', g('debtors', 'total', 'balance') == Dec(ar), (g('debtors', 'total', 'balance'), ar))
    check('stock valuation equals the stock account', not reps['stock']['warnings'], reps['stock']['warnings'])
    tb_bank = next(Dec(r['cells']['dr']) for r in reps['tb']['rows'] if r['label'].startswith('1010'))
    gl_bank = next(Dec(r['cells']['bal']) for r in reps['gl']['rows'] if r['key'] == 'c-1010')
    check('general ledger closing balance agrees with the trial balance (bank)', tb_bank == gl_bank, (tb_bank, gl_bank))
    check('journals list the opening balance and the monthly expense journals', sum(1 for r in reps['journals']['rows'] if r['kind'] == 'heading') >= 4)
    check('audit trail lists recorded changes', len(reps['trail']['rows']) > 10)
    check('schedule of edits says nothing was changed', reps['edits']['rows'][0]['kind'] == 'note')
    # ---- editing (owner only)
    rent = next(r for r in reps['pl']['rows'] if r['label'].startswith('6000'))
    base = {'title': p['title'], 'prepared_by': 'Owner', 'approved_by': 'Auditor', 'cover_note': 'For the audit.'}
    put = lambda who, edits: c.put(f'/api/audit-packs/{pid}', headers=H[who], json={**base, 'edits': edits})
    ek = f'pl|{rent["key"]}|cur'
    check('bookkeeper cannot edit', put('books', {'values': {ek: {'value': '1', 'reason': 'test'}}}).status_code == 403)
    check('a changed figure needs a reason', put('owner', {'values': {ek: {'value': '10500', 'reason': ''}}}).status_code == 400)
    check('a changed figure must be a number', put('owner', {'values': {ek: {'value': 'lots', 'reason': 'test it'}}}).status_code == 400)
    gl_line = next(r for r in reps['gl']['rows'] if r['key'].startswith('e-'))
    check('ledger listings cannot be changed (evidence)', put('owner', {'values': {f'gl|{gl_line["key"]}|dr': {'value': '1', 'reason': 'test it'}}}).status_code == 400)
    check('a line with amounts cannot be hidden', put('owner', {'hidden': [f'pl|{rent["key"]}']}).status_code == 400)
    r = put('owner', {'values': {ek: {'value': '10500', 'reason': 'December invoice received late'}}, 'labels': {f'pl|{rent["key"]}': 'Shop rent'}, 'notes': {'pl': 'A note'}})
    check('owner changes a figure, wording and a note', r.status_code == 200, r.text)
    p2 = c.get(f'/api/audit-packs/{pid}', headers=H['owner']).json(); reps2 = {x['key']: x for x in p2['reports']}
    row2 = next(x for x in reps2['pl']['rows'] if x['key'] == rent['key'])
    check('edited figure shown, ledger figure kept', Dec(row2['cells']['cur']) == Dec('10500') and Dec(row2['edited']['cur']) == Dec(rent['cells']['cur']) and row2['label'] == 'Shop rent')
    old_exp = g('pl', 't-expense'); reps_save = reps; reps = reps2
    check('totals follow the edited line', g('pl', 't-expense') == old_exp + Dec('10500') - Dec(rent['cells']['cur']) and g('pl', 'net') == g('pl', 'gross') - g('pl', 't-expense'))
    check('the P&L/balance-sheet profit difference is flagged on both', reps2['pl']['warnings'] and reps2['bs']['warnings'])
    sched = [x for x in reps2['edits']['rows'] if x['kind'] == 'line']
    check('schedule of edits lists the figure (ledger, reported, difference, reason, who) and the wording',
          len(sched) == 2 and Dec(sched[0]['cells']['diff']) == Dec('10500') - Dec(rent['cells']['cur']) and sched[0]['cells']['reason'] == 'December invoice received late' and 'Business Owner' in sched[0]['cells']['who'], sched)
    with tx() as cur:
        log = one(cur, "SELECT detail FROM audit_log WHERE entity='audit_pack' AND entity_id=%s AND action='edit' ORDER BY id DESC LIMIT 1", pid)['detail']
    check('the edit is recorded in the audit trail with value and reason', log['figures_changed'][0]['reason'] == 'December invoice received late', log)
    zero = next((x for x in reps2['creditors']['rows'] if x['kind'] == 'line' and all(not Dec(str(x['cells'].get(k) or 0)) for k in ('current', 'd30', 'd60', 'd90', 'bf'))), None)
    # ---- files
    pdf = c.get(f'/api/audit-packs/{pid}/file/pdf', headers=H['books'])
    check('PDF downloads (bookkeeper too)', pdf.status_code == 200 and pdf.content[:5] == b'%PDF-' and 'attachment' in pdf.headers['content-disposition'])
    xl = c.get(f'/api/audit-packs/{pid}/file/xlsx', headers=H['owner'])
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(xl.content))
    plws = wb['Profit and loss statement']
    marked = [cell for row in plws.iter_rows() for cell in row if cell.comment]
    check('Excel has a sheet per report and marks edited cells', len(wb.sheetnames) == 11 and len(marked) == 2, (wb.sheetnames, len(marked)))
    # ---- finalise
    check('bookkeeper cannot finalise', c.post(f'/api/audit-packs/{pid}/finalize', headers=H['books'], json={}).status_code == 403)
    r = c.post(f'/api/audit-packs/{pid}/finalize', headers=H['owner'], json={'lock_period': True})
    p_final = c.get(f'/api/audit-packs/{pid}', headers=H['owner']).json()
    check('owner finalises and locks the period', r.status_code == 200 and c.get('/api/me', headers=H['owner']).json()['companies'][0]['locked_until'] == str(t), r.text)
    with tx() as cur: cur.execute("UPDATE company SET locked_until=NULL WHERE id=%s", (int(cid['ROCKWIN']),))
    cash = next(a['id'] for a in c.get('/api/accounts', headers=H['owner']).json() if a['special'] == 'CASH')
    bank = next(a['id'] for a in c.get('/api/accounts', headers=H['owner']).json() if a['special'] == 'BANK')
    rent_acc = next(a['id'] for a in c.get('/api/accounts', headers=H['owner']).json() if a['code'] == '6000')
    je = c.post('/api/documents', headers=H['owner'], json={'doc_type': 'JE', 'doc_date': str(t), 'post': True, 'lines': [{'account_id': rent_acc, 'debit': 999}, {'account_id': bank, 'credit': 999}]})
    check('a new journal posts after the period is unlocked', je.status_code == 200, je.text)
    p3 = c.get(f'/api/audit-packs/{pid}', headers=H['owner']).json()
    check('a final pack does not change when the books change later', p3['reports'] == p_final['reports'] and p3['status'] == 'final' and p3['can_edit'] is False)
    check('a final pack cannot be edited', put('owner', {}).status_code == 400)
    check('a final pack cannot be deleted', c.delete(f'/api/audit-packs/{pid}', headers=H['owner']).status_code == 400)
    pdf2 = c.get(f'/api/audit-packs/{pid}/file/pdf', headers=H['owner'])
    check('final pack still downloads', pdf2.status_code == 200 and pdf2.content[:5] == b'%PDF-')
    r = c.post(f'/api/audit-packs/{pid}/copy', headers=H['owner'])
    nid = r.json()['id']; p4 = c.get(f'/api/audit-packs/{nid}', headers=H['owner']).json()
    rent4 = next(x for x in next(r for r in p4['reports'] if r['key'] == 'pl')['rows'] if x['key'] == rent['key'])
    check('revised copy is a draft with the same edits, measured against the new ledger figures', p4['status'] == 'draft' and p4['edits']['values'] == p2['edits']['values']
          and Dec(rent4['cells']['cur']) == Dec('10500') and Dec(rent4['edited']['cur']) == Dec(rent['cells']['cur']) + 999, rent4)
    check('a draft can be deleted', c.delete(f'/api/audit-packs/{nid}', headers=H['owner']).status_code == 200)
    hm = {**H['owner'], 'X-Company': cid['MUSTAWA']}
    check("another company's pack is not reachable", c.get(f'/api/audit-packs/{pid}', headers=hm).status_code == 404)
    passed = sum(1 for _, ok, _ in R if ok)
    for n, ok, d in R: print(f"  {'PASS' if ok else 'FAIL'}  {n}" + (f"\n        -> {d}" if not ok else ''))
    print(f'\n{passed}/{len(R)} passed, {len(R) - passed} failed')
finally:
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
