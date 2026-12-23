"""Chart of accounts create / edit / switch off / delete, on a scratch database with the sample data (created and dropped here).
Run:  python test_chart_of_accounts.py"""
import datetime, os, subprocess
PG = os.environ.get('MSB_PG_BIN', r'C:\Program Files\PostgreSQL\18\bin')
DB = 'msb_coa_check'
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
    H = {u: {'Authorization': 'Bearer ' + tok(u), 'X-Company': cid['ROCKWIN']} for u in ('owner', 'books', 'counter', 'store')}
    today = str(datetime.date.today())
    acc = lambda who='books', q='?all=1': {a['code']: a for a in c.get('/api/accounts' + q, headers=H[who]).json()}
    new = lambda body, who='books': c.post('/api/accounts', headers=H[who], json=body)
    edit = lambda aid, body, who='books': c.put(f'/api/accounts/{aid}', headers=H[who], json=body)
    je = lambda lines: c.post('/api/documents', headers=H['books'], json={'doc_type': 'JE', 'doc_date': today, 'post': True, 'lines': lines})
    # ---- who
    check('counter sales sees names, no balances', all('balance' not in a for a in acc('counter', '').values()))
    check('counter sales cannot list inactive accounts or manage', c.get('/api/accounts?all=1', headers=H['counter']).status_code == 403
          and new({'code': '6999', 'name': 'X', 'type': 'expense'}, 'counter').status_code == 403)
    check('storekeeper cannot create accounts', new({'code': '6999', 'name': 'X', 'type': 'expense'}, 'store').status_code == 403)
    # ---- create
    r = new({'code': '6100', 'name': 'Advertising', 'type': 'expense'})
    check('bookkeeper creates an expense account', r.status_code == 200, r.text); adv = r.json()['id']
    for body, why in [({'code': '6100', 'name': 'Dup', 'type': 'expense'}, 'duplicate code'), ({'code': '61 00', 'name': 'X', 'type': 'expense'}, 'space in code'),
                      ({'code': '6101', 'name': ' ', 'type': 'expense'}, 'no name'), ({'code': '6101', 'name': 'X', 'type': 'misc'}, 'unknown type'),
                      ({'code': '6101', 'name': 'X', 'type': 'expense', 'bank_or_cash': 'bank'}, 'bank flag on an expense')]:
        check(f'refused: {why}', new(body).status_code == 400)
    r = new({'code': '1030', 'name': 'Bank - Baiduri', 'type': 'asset', 'bank_or_cash': 'bank'})
    bk2 = r.json()['id']; a = acc()['1030']
    check('a second bank account is a bank account but not a system account', a['special'] == 'BANK' and not a['system'] and a['used'] == [])
    check('the original bank account is still the one the posting rules use', acc()['1010']['system'] is True)
    # ---- use, edit
    bank = acc()['1010']['id']
    check('a journal can use the new accounts', je([{'account_id': adv, 'debit': 250}, {'account_id': bk2, 'credit': 250}]).status_code == 200)
    check("an account with entries can't change type", edit(adv, {'code': '6100', 'name': 'Advertising', 'type': 'asset'}).status_code == 400)
    r = edit(adv, {'code': '6110', 'name': 'Advertising & promotions', 'type': 'expense'})
    check('rename and recode an account with entries', r.status_code == 200 and acc()['6110']['name'] == 'Advertising & promotions', r.text)
    led = c.get(f'/api/accounts/{adv}/ledger', headers=H['books']).json()
    check('its ledger entries stay with it after the new code', len(led) == 1 and float(led[0]['debit']) == 250)
    with tx() as cur:
        lg = one(cur, "SELECT detail FROM audit_log WHERE entity='account' AND entity_id=%s AND action='edit' ORDER BY id DESC LIMIT 1", adv)['detail']
    check('the change is recorded with old and new values', lg.get('code') == ['6100', '6110'], lg)
    # ---- switch off
    r = edit(adv, {'code': '6110', 'name': 'Advertising & promotions', 'type': 'expense', 'active': False})
    check("an account with a balance can't be switched off", r.status_code == 400 and 'zero' in r.json()['detail'], r.text)
    je([{'account_id': bank, 'debit': 250}, {'account_id': adv, 'credit': 250}])
    check('once the balance is zero it can be switched off', edit(adv, {'code': '6110', 'name': 'Advertising & promotions', 'type': 'expense', 'active': False}).status_code == 200)
    check('a switched-off account leaves the pickers but stays in the full list', '6110' not in acc('books', '') and acc()['6110']['active'] is False)
    r = je([{'account_id': adv, 'debit': 1}, {'account_id': bank, 'credit': 1}])
    check("new postings can't use a switched-off account", r.status_code == 400 and 'switched off' in r.json()['detail'], r.text)
    check('it can be switched back on', edit(adv, {'code': '6110', 'name': 'Advertising & promotions', 'type': 'expense', 'active': True}).status_code == 200 and '6110' in acc('books', ''))
    # ---- delete
    r = c.delete(f'/api/accounts/{adv}', headers=H['books'])
    check('a used account cannot be deleted (kept for the records)', r.status_code == 400 and 'ledger entries' in r.json()['detail'], r.text)
    unused = new({'code': '6200', 'name': 'Typo account', 'type': 'expense'}).json()['id']
    check('a never-used account can be deleted', c.delete(f'/api/accounts/{unused}', headers=H['books']).status_code == 200 and '6200' not in acc())
    # ---- system accounts
    sales = acc()['4000']
    check('a system account can be renamed', edit(sales['id'], {'code': '4000', 'name': 'Sales - packaging', 'type': 'income'}).status_code == 200)
    check("a system account can't change type", edit(sales['id'], {'code': '4000', 'name': 'Sales', 'type': 'expense'}).status_code == 400)
    check("a system account can't be switched off", edit(sales['id'], {'code': '4000', 'name': 'Sales', 'type': 'income', 'active': False}).status_code == 400)
    check("a system account can't be deleted", c.delete(f'/api/accounts/{sales["id"]}', headers=H['books']).status_code == 400)
    check("the main bank account stays a bank account", edit(bank, {'code': '1010', 'name': 'Bank', 'type': 'asset', 'bank_or_cash': ''}).status_code == 400)
    check("the extra bank account can stop being a bank account", edit(bk2, {'code': '1030', 'name': 'Bank - Baiduri', 'type': 'asset', 'bank_or_cash': ''}).status_code == 200 and acc()['1030']['special'] is None)
    # ---- boundaries
    with tx() as cur:
        cust = one(cur, "SELECT account_id FROM customer WHERE company_id=%s LIMIT 1", int(cid['ROCKWIN']))['account_id']
        must = one(cur, "SELECT id FROM account WHERE company_id=%s AND code='6000'", int(cid['MUSTAWA']))['id']
    check('customer accounts are changed from the customer, not here', edit(cust, {'code': 'X1', 'name': 'X', 'type': 'asset'}).status_code == 404)
    check("another company's account is not reachable", edit(must, {'code': '6000', 'name': 'Hacked', 'type': 'expense'}).status_code == 404
          and c.delete(f'/api/accounts/{must}', headers=H['books']).status_code == 404)
    tb = c.get('/api/reports/trial-balance', headers=H['books']).json()
    check('books still balance', abs(float(tb['total_debit']) - float(tb['total_credit'])) < 0.005)
    passed = sum(1 for _, ok, _ in R if ok)
    for n, ok, d in R: print(f"  {'PASS' if ok else 'FAIL'}  {n}" + (f"\n        -> {d}" if not ok else ''))
    print(f'\n{passed}/{len(R)} passed, {len(R) - passed} failed')
finally:
    subprocess.run([os.path.join(PG, 'dropdb.exe'), '-h', 'localhost', '-p', '5434', '-U', 'msb', '--if-exists', '--force', DB])
