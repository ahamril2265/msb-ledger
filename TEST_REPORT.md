# MSB Ledger: test report (16 Dec 2026)

**Result: 423 of 423 automated checks pass** (28 Dec 2026), plus a browser pass over every screen with no server errors.
The full log is in [TEST_RESULTS.txt](TEST_RESULTS.txt). Re-run with:
```powershell
cd E:\MSB\msb-ledger\backend; $env:MSB_DSN="host=localhost port=5434 dbname=msbledger_test user=msb"; python setup_db.py --reset; python seed_demo.py; python test_system.py
```
Nine more suites, 623 checks, each on a scratch database it creates and drops: `test_first_run` (121), `test_audit_pack` (42), `test_chart_of_accounts` (32), `test_opening_balances` (32), `test_stock_locations` (86: locations on every document, transfers, the till, the report and its Excel file, old backups; after every step the places must add up to the stock and the ledger), `test_security` (144: sessions, passwords, sign-in limits, roles, audit trail, odd input, settings, two-step sign-in), `test_database_role` (31: the app on the limited database login) `test_print_templates` (58: letterhead, templates, who may change them, odd input, backups, the audit pack's logo) and `test_one_owner` (77: two companies with their own owners and staff; every address the server has is called with the other company's record numbers, to read and to change, and must give nothing away and change nothing; backups, changed backup files, restore, reset and delete reach only the owner's own companies; staff logins can be deleted only while no record names them; upgrading older databases and backups). `npm test` in `frontend` runs 23 more on the page layout. Also `python test_engine.py` with the same `MSB_DSN` (it needs a company with stock).

The tests run on a **separate test database** (`msbledger_test`), so the demo data is untouched. The script refuses to run against any other database.

## What was tested

| # | Area | Checks | What it covers |
|---|---|---|---|
| 1 | Sign-in & security | 15 | Correct, wrong and unknown logins; missing or forged tokens; company required; all 6 demo users |
| 2 | Role permissions | 26 | What each of the 5 roles can and can't open or post; cost hidden from sales and field staff (items, lines, dashboard); owner-only re-import |
| 3 | Customers, suppliers, items | 16 | New customer gets its own ledger account under Trade Debtors; supplier; item with a BOX-of-12 pack; barcode lookup by item and by pack; reorder list; weighted average (10 @1.00 + 24 @1.50 = 1.3529) |
| 4 | Sales chain | 22 | Quotation → order → delivery → invoice; nothing posts until goods move; 2 BAG = 600 PKT out at average cost; invoice from a delivery posts only the sale; closed documents can't be converted again; wrong conversions refused |
| 5 | Invoices, cash sales, credit & debit notes | 15 | Multi-line invoice with discount (148.00); cost of goods on direct invoices; walk-in cash sale; credit note returns stock at average cost; debit note; missing customer or lines refused |
| 6 | Receipts & payment matching | 16 | Match to a chosen invoice; over-matching, wrong customer and receipt-to-receipt refused; unmatched remainder; unmatch; oldest-first auto-match; credit note settling an invoice; customer balance = what's still owed |
| 7 | Purchasing & supplier payments | 11 | PO → goods received → purchase invoice; average cost updated; GRNI clears; no double stock-in; expense bill; supplier payment matched |
| 8 | Journals, transfers, stock adjustments | 7 | Balanced or unbalanced or empty journal; bank-to-cash transfer; stock adjustment out and in |
| 9 | Drafts, editing, cancelling | 14 | Drafts post nothing; edit then post; posted documents can't be edited, posted twice or cancelled twice; cancel restores stock and ledger exactly; full history trail; cancelling an invoice re-opens its order |
| 10 | Period lock | 7 | Locked dates refuse posting and cancelling; today still works; quotations unaffected; other company unaffected; unlock |
| 11 | Field orders & approval | 25 | Submit; empty or zero orders refused; salespeople see only their own; only owner or bookkeeper can approve; admin edits keep the original quantities and prices; approval creates a confirmed sales order with the edits and moves no stock; reject needs a reason; the salesperson sees the result |
| 12 | Reports & book integrity | 58 | Trial balance, balance sheet and stock = ledger for each company and combined; P&L profit = balance-sheet profit; ageing = customer accounts and buckets add up; item profit = sales − cost; combined profit removes inter-company margin; every report and every document list loads for each company and combined |
| 13 | Bank reconciliation & settings | 4 | Clear / un-clear entries; currency symbol |
| 14 | Company separation | 5 | A Rockwin user can't open or cancel Mustawa documents, items or customers |
| 15 | Re-import from old systems | 8 | Peachtree and SQL Account re-import; the old books' known opening-balance difference lands in suspense; stock not double-counted; books balance; MSB documents kept |
| 16 | Input validation | 11 | Bad dates; negative price, quantity or receipt; zero receipt; another company's customer or item; unknown document type |
| 18 | Code search, quick payment, payment tracking, statements | 36 | Exact code first in customer, item and supplier search; payment defaults (customer, amount owed, "Payment for IV-…", last-used bank, other unpaid invoices); refused for quotations and drafts; payment spills to older invoices; receipt ↔ invoice tracking in lists and search; money left on account; statements match the ledger, running balance adds up, brought-forward balance, permissions |
| 20 | New company setup | 33 | Five industry charts, each with every account posting needs and no duplicate codes; only an owner can set up a company while signed in; blank or duplicate name, cash method, bad posting method, bad email, unknown industry, negative terms and month 13 refused, with nothing half-created; details, batch posting, financial-year start, currency and defaults saved; earlier dates locked; a customer, invoice and balanced books in the new company straight away; copied chart without customers or suppliers; essential-only chart; owner-only edits afterwards; combined view with more than two companies |
| 17 | Final integrity | 2 | Both companies' books balance after the whole run |

**Browser pass (owner):** all 15 document lists, 10 new-document forms, invoice / receipt / purchase invoice views, customers and customer detail, suppliers, items, item detail, new item, chart of accounts, account ledger, bank reconciliation, settings, approval inbox and review, and all 8 reports. All 192 server requests returned success. Earlier in the session the phone screens were tested by hand as `ali`, along with the approve → delivery → invoice flow.

## Bugs found by this testing, all fixed

| Severity | Bug | Fix |
|---|---|---|
| **High** | Every document list failed to load and showed "Not saved" (found when you reported it) | Corrected the list query. Loading errors now say "Could not load" |
| **High** | A Rockwin invoice could use a Mustawa customer or item. The stock moved in one company and the ledger in the other, breaking stock = ledger | Every document is now checked: customer, supplier, items, accounts and source document must belong to the current company. Posting, cancelling and converting another company's document returns "not found" |
| **High** | Negative prices and quantities, and zero or negative receipts, were accepted | Refused with a clear message. Quantities must be above zero (returns go through a credit note); stock adjustments must be non-zero; discounts can't exceed the line |
| **Medium** | Two Mustawa customers matched the same Peachtree ledger account, so debtor ageing counted that balance twice (809k vs 792k) | Each ledger account now belongs to only one customer or supplier; a second match gets its own new account. Your demo database was re-imported to apply this |
| Low | Field orders accepted items or customers from the other company | Same company check added |
| Low | A transfer could go from an account to itself | Refused |
| Low | "Latest activity" on the dashboard listed documents out of order | Sorted newest first |
| Low | Editing a draft could change its document type | Refused |
| **Medium** | Mustawa's bank was set to a cash account; the real bank account was not recognised | The importer now recognises local bank names (BIBD, Baiduri, TAIB…) and never treats an account named "cash" as the bank. Mustawa re-imported |
| Low | Quick payment could default to an account that's no longer a bank or cash account | Defaults only to current bank/cash accounts |

Two early failures were mistakes in the tests, not the app: one expected the wrong amount for a supplier that already had bills, and one used a role that correctly isn't allowed to make delivery orders. Both tests were corrected.

## Not covered
- **Printing** was checked by letting Microsoft Edge make PDFs (28 Dec 2026): every report, the document types in the sample company, a 130-line invoice, a till receipt, dark mode, a phone and the combined view. Page count, paper size, margins and content were checked, and the pages looked at. The other document types were checked in the preview. No real printer was used, and other browsers weren't tried.
- **Multiple users editing the same document at the same moment** wasn't tested. Each save is a single database transaction, and stock rows are locked while posting.
- **Load and speed** with years of data weren't tested. The current data (about 5,000 documents) loads instantly.
- **Phone screens** were checked by hand earlier, not by an automated test.
