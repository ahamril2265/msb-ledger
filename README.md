# MSB Ledger

Sales, inventory and accounting for **Rockwin Sdn Bhd** and **Mustawa Sdn Bhd** in one web app.
It follows **SQL Account's accounting logic**: every document posts its own balanced ledger entries, every customer and supplier owns a sub-account, and payments are matched to invoices. It adds what Peachtree did better: **cost of goods posted on every sale at weighted-average cost**, so profit is always current.
The old systems stay as they are. MSB Ledger re-imports from them on demand (Settings → Re-import).

## Run it

**Every day (and after a restart):** one command starts the database, Firebird and the app, then opens the browser. Anything already running is left alone.
```powershell
powershell -ExecutionPolicy Bypass -File E:\MSB\msb-ledger\start.ps1
```

**First time only** (or to rebuild the data from scratch):
```powershell
pip install -r E:\MSB\msb-ledger\requirements-pc.txt
cd E:\MSB\msb-ledger\backend; python setup_db.py --reset; python seed_demo.py; python copy_company.py ROCKWIN MUSTAWA
cd E:\MSB\msb-ledger\frontend; npm ci; npm run build
```
After any change to the web screens, run `npm run build` in `frontend` again.

Open http://localhost:8040 and choose your page. Each page has its own address and sign-in, and only lets in its own roles (the owner can open all three). The sign-in pages don't show any logins. On a brand-new system there are no logins yet: `/admin` opens the setup wizard instead of a sign-in page, and its last step creates the owner's login (and, if ticked, one login per staff role as listed below, each with its own random password shown once). The `owner` login in the table is only created by `setup_db.py` / `seed_sample.py` without `--empty`, which print the random passwords once. At the first sign-in the owner is offered two-step sign-in with an authenticator app, or can choose *Not now*.

| Page | Address | Logins | What it is |
|---|---|---|---|
| Office | http://localhost:8040/admin | owner, books, counter, store | Sales documents, stock, accounting, reports, order approvals |
| Field sales | http://localhost:8040/sales | ali, siti (owner) | Phone screens: stock check, submit orders, track approval |
| POS till | http://localhost:8040/pos | till1 (cashier), counter, owner | Till for **Mustawa** only, modelled on SQL-POS: home menu, open/close counter with cash count, bill grid + function keys, hold/resume, split payment (Cash, Credit Card, DuitNow, BIBD Online, Baiduri Online), cash in/out, receipts, void |

| Login | Role | Sees |
|---|---|---|
| owner | Owner / admin | Everything; approves field orders; re-import |
| books | Bookkeeper | Accounting, reports, approvals |
| counter | Counter sales | Quotes, orders, invoices, cash sales, receipts (no costs); can give discounts at the till |
| store | Storekeeper | Items, stock, goods received, adjustments, transfers between locations, delivery orders, stock reports |
| ali, siti | Field salesperson | Stock check, submit orders, track approval (no costs) |
| till1 | Cashier | The till only: ring up sales at list prices, void own sales from today (no costs, no discounts) |

**Deploying online (Vercel + Neon):** see [DEPLOY.md](DEPLOY.md).

## Settings (environment variables)
| Variable | Default | What it is |
|---|---|---|
| `DATABASE_URL` | (not set) | PostgreSQL connection URL, e.g. Neon's. Used instead of `MSB_DSN` when set. Any database not on this PC must prove its identity by certificate |
| `MSB_DSN` | `host=localhost port=5434 dbname=msbledger user=msb` | The local PostgreSQL database |
| `MSB_TIMEZONE` | `Asia/Brunei` | Timezone for business dates |
| `MSB_SECRET` | on a PC: a random one, made at the first start and kept in `data/local_secret.key` | Protects sign-ins and two-step codes. Required on Vercel, 32+ random characters (the app refuses to start with less). **Keep it:** changing it signs everyone out and means two-step sign-in has to be set up again (`set_password.py --reset-mfa`) |
| `MSB_SETUP_CODE` | (not set) | Asked for on an empty system before anyone can create the owner login or load data. Required on Vercel (16+ characters); not needed on your own PC |
| `MSB_POS_COMPANY` | `MUSTAWA` | The company the POS till sells for |
| `ROCKWIN_FDB` | `E:\MSB\_work\sqlacc_rockwin\ROCKWIN.FDB` | SQL Account database to import Rockwin from |
| `MUSTAWA_PTB` | `E:\MSB\MUSTAWA SDN BHD _ 2024-060625.ptb` | Peachtree backup to import Mustawa from |
| `MSB_FBCLIENT` | `E:\MSB\_work\firebird3\fbclient.dll` | Firebird client library (for the SQL Account import) |
| `MSB_FB_USER` / `MSB_FB_PASSWORD` | `SYSDBA` / `masterkey` | Firebird login (Firebird's factory default) |

The company data files and the database (`data/`) are not in git. A fresh clone needs the SQL Account and Peachtree files above to import from.

## How it's built
- `backend/engine.py`: the accounting engine. Posting rules per document, weighted-average costing (running stock value per item), payment matching, cancel/reverse, period lock.
- `backend/importer.py`: re-import from SQL Account (Firebird) and Peachtree 2005 (`.ptb`, read with our own Btrieve reader in `backend/sources/btrieve.py`).
- `backend/reports.py`: P&L, balance sheet, trial balance, ageing, sales by item/customer, stock value. Works per company or combined, with inter-company sales and their cost eliminated.
- `backend/main.py`: the API and role permissions; it also serves the built frontend. With the database owner's login it applies `backend/migrations.sql` (idempotent) on its first request; with the limited login (`migrate.py --app-role`, see DEPLOY.md) you run `python migrate.py` after an update that changes the database, and the app says so if it's needed.
- `backend/charts.py`: starter charts of accounts (retail, distribution, service, manufacturing, construction) for the New Company Setup wizard (`frontend/src/pages/CompanySetup.tsx`).
- `frontend/`: React + Mantine screens, split into three pages by address: `/admin`, `/sales` (phone layout) and `/pos` (till).
- `backend/migrate.py`: brings a database up to date and creates the limited database login.
- Checks: `test_first_run`, `test_audit_pack`, `test_chart_of_accounts`, `test_opening_balances`, `test_stock_locations`, `test_security` and `test_database_role` each make and drop their own scratch database (`python test_security.py`), so they can run side by side. `python test_engine.py` posts every document type in a rolled-back transaction and asserts the ledger balances, the stock value equals the stock account, locks hold, and so on.

## Things to know
- **Demo database:** `python seed_sample.py --empty --yes` wipes it completely (no companies, no logins), so the first visit to `/admin` runs the setup wizard, which creates the owner login at the end. Until then `/sales` and `/pos` say the system isn't set up yet. Without `--empty` it loads two companies of made-up sample data instead. Neither contains anything from the companies' real books.
- **When importing real books:** if the old system's opening balances don't balance, the difference goes to *Opening Balance Suspense* for the accountant to review, never hidden. A customer's balance is always their ledger account (SQL Account's rule), even where the old system's customer list disagrees.
- Past transactions come in as **opening balances**, not every old document. Payments against them reduce the balance and show as "brought forward" in ageing.
- **Rockwin's items, stock, customers and suppliers are copied into Mustawa** (`python copy_company.py ROCKWIN MUSTAWA`, or the owner's `/api/admin/copy/ROCKWIN/MUSTAWA`). Stock arrives at Rockwin's cost on one *Stock In from Sister Company* document, credited to *Due to Rockwin*. Same codes are merged. Safe to re-run. Rockwin itself is unchanged.
- **Start screen:** `/admin` always opens on a start screen modelled on Peachtree's. On a set-up system: *Open an existing company* (a window lists the companies, then you sign in to the chosen one), *Create a new company* (the wizard first; the owner signs in at the end to create it), the guided tour, conversion notes and *Exit* (back to the page chooser); the sample is greyed out because it would replace real data. On a brand-new system it offers: open an existing company (a backup file), create a new company (setup wizard ending with the owner login), explore a sample company (bundled snapshot `backend/sample/sample_company.json.gz`; each login gets a random password, shown once), a guided tour, and how to convert from SQL Account or Peachtree.
- **Employee logins:** the owner creates and manages them under *Users & logins* (Office sidebar): name, username, role (owner, bookkeeper, counter sales, storekeeper, field salesperson, cashier), password reset, switch off. A new or reset login gets a random temporary password, shown once: it works for 24 hours, and at the first sign-in the person must choose their own. There is always at least one active owner. Anyone can change their own password from the menu under their name.
- **Delete a company:** owner only, *Settings → Delete this company*; type the company's name to confirm. Removes that company and all its data; other companies and the logins stay. Take a backup first.
- **Sign-in and sessions:** passwords are stored as bcrypt hashes. They need 12 characters or more and can't be a common password, a pattern, the person's name or username, or the company name (checked on the server; nothing is sent out). Someone whose older password doesn't meet this chooses a new one at the next sign-in. A sign-in is a random id in a cookie that page scripts can't read (HttpOnly, SameSite=Strict, Secure on https); the database keeps only a keyed hash of it, for 12 hours at most. Signing out, a new password, a new role, switching a login off, a restore and a reset end sessions at once. Changes are accepted only from the app's own pages.
- **Two-step sign-in (2FA):** owners are asked to set it up at their first sign-in and can choose *Not now*; it can be turned on or off at any time under *Settings → Security* (turning it off needs the password and a code). It's optional for everyone else (same place, the menu under your name, or the shield button on the field-sales and till pages). An owner who skipped it or turned it off isn't asked again, unless it is reset for them or their role changes. Works with any authenticator app. Each code works once; ten recovery codes are shown once and stored hashed. The owner can reset it for someone else under *Users & logins*; if an owner loses both phone and recovery codes, run `python set_password.py --reset-mfa <username>` on the office PC. Backup, restore, reset, deleting a company and changes to owner logins ask for the password again, and a code if 2FA is on (then not for 5 minutes).
- **Limits and access:** after 5 wrong passwords or codes for one login, each further miss doubles the wait, from 30 seconds up to 15 minutes; 30 misses from one address in 15 minutes pause that address. A browser that has signed in to a login before keeps its own count, so a stranger's guesses don't hold up the real user. Reports, PDF/Excel files, backups, restores and the pages open to visitors have request limits too. An empty system asks for the setup code. The dashboard, account balances and financial reports are for the owner and bookkeeper only; counter sales see sales by item without cost or profit. Every page is sent with protection headers (content policy, no framing by other sites, no type guessing) and API answers are never cached.
- **Records:** changes are kept in the audit trail (`audit_log`). Backups, restores and resets are also kept in `system_log`, which a reset or restore doesn't erase, and every sign-in attempt is kept for a year in `login_attempt`. Neither holds passwords or codes, and neither is part of a backup. There is no screen for these two yet.
- **Backup, restore, reset:** owner only, under *Settings → Backup & reset*. A backup is one JSON file with every table (it includes password hashes and all business data, so keep it private). Restore replaces everything; reset deletes everything and returns to the start screen. On Vercel an upload is limited to about 4.5 MB, so very large backups restore from the office PC instead.
- **Chart of accounts** (owner and bookkeeper): add accounts (code, name, type; an asset can be marked as a bank or cash account so it appears in the payment and till screens), rename or recode any account (postings follow the account, not its code), switch off an account you no longer use (only at a zero balance; it leaves the pickers, keeps its history and can't take new postings), and delete one that was never used. The type is fixed once an account has ledger entries, and the accounts the posting rules use (the first account of each role: cash, bank, debtors, stock, sales, cost of sales…) can only be renamed. Every change is in the audit trail. Tests: `python test_chart_of_accounts.py`.
- **Beginning balances** (Accounting → *Beginning balances*, owner and bookkeeper), modelled on Peachtree's: what every account held on the day before you started (debit column for assets and expenses, credit column for liabilities, equity and income), what each customer owed and each supplier was owed (onto their own accounts, shown as "brought forward" in ageing and statements), and opening stock (quantity and unit cost, which become the starting average cost). Totals, the difference (which goes to *Opening Balance Suspense*, i.e. opening balance equity) and net income show as you type. Saving replaces the previous figures; they can be dated inside a locked period. Opening stock is fixed once trading starts (correct it with a stock adjustment). Opening balances never count in the period profit and loss. Tests: `python test_opening_balances.py`.
- **Product categories:** each company keeps its own list (Items → *Categories*, storekeeper or owner): add, rename (renames it on every item), remove when unused. The item form picks a category from the list; categories already used by imported items join the list by themselves.
- **Customer and supplier accounts:** every customer and supplier gets its own ledger account the moment it's created (under *Trade Debtors* / *Trade Creditors*, as in SQL Account), so its invoices, receipts, purchases and payments post there. The chart of accounts shows them under the control account (*Show N customer accounts*), and the control account's balance is the total of them.
- **Stock locations** (Inventory → *Stock locations*; storekeeper, bookkeeper and owner): the places goods are kept, such as a warehouse, a shop or a van. Every company starts with one, *Main*. Goods received, deliveries, invoices, cash sales, credit notes and adjustments use the default location unless another is chosen; with only one location the choice isn't shown. A location can be renamed, made the default, used for the till, switched off once it's empty, and deleted if it was never used.
- **Stock transfers** (Inventory → *Stock transfers*) move goods between locations. There is one average cost per item for the whole company, so a transfer changes no cost, value or profit and posts nothing to the ledger. It can't move more than the location has, now or on the transfer's date. Selling more than a location has is still allowed and shows as a negative quantity there.
- **Stock by location** (Reports): every item's quantity at each location, with the total and value, for any date, one location or all, and one category or all; print or Excel. The total is compared with the stock account in the ledger. Stock from before locations existed, and imported stock, is in the default location until it is transferred: neither old system's books split stock by place.
- **Automatic refresh:** open screens (dashboard, lists, documents, reports, approvals, the till's stock and counter totals, field sales) reload every 20 seconds while the tab is visible, and when you come back to the tab. Forms you are typing in are never refreshed under you.
- **Audit pack** (Reports → *Audit pack*): for a chosen period, one PDF (cover, contents, reports, schedule of edits, sign-off) and one Excel workbook (a sheet per report) with the profit and loss and balance sheet (with the previous year alongside), trial balance, debtors and creditors ageing and stock valuation as at the period end, the general ledger, the period's journals and the audit trail. Only the owner can edit a pack: reword lines and titles, add notes and sign-off names, hide empty lines, and change figures on the statements. Every changed figure needs a reason, is marked * (yellow in Excel, with the ledger figure in a comment) and is listed in the *Schedule of edits*; totals follow the edited lines, and a statement that no longer agrees (balance sheet out of balance, P&L profit different from the balance sheet) carries a warning. The books never change. The ledger, journal and audit-trail listings are evidence and can't be edited. *Finalise* freezes the pack (it downloads the same forever) and can lock the period; a final pack can only be copied into a revised draft. The bookkeeper can open and download packs but not edit them. Code: `backend/auditpack.py`, `backend/packfiles.py`; tests: `python test_audit_pack.py`.
- **Till touch mode:** on touch screens the till switches to touch mode by itself (or tap *Touch mode* / *Keyboard mode* in its top bar; remembered per device). Product tiles by category fill the screen, bill lines have big −/+ buttons, and every number (quantity, price, cash received, float, cash in/out) is entered on an on-screen number pad, so the tablet keyboard never pops up. A barcode scanner works without tapping into the search box. The drawer count uses −/+/+10 per note and coin.
- **Light / dark theme:** the sun/moon button on every page (office header, field sales, till, sign-in). The choice is remembered in the browser.
- **New companies:** the owner sets one up with the New Company Setup wizard (company picker → *+ Set up a new company…*), modelled on Peachtree's: details, chart of accounts, accounting method (accrual only), posting method (real time or batch), financial year and defaults. On an empty database it opens straight after the owner signs in.
- The till company is set by `MSB_POS_COMPANY` (default `MUSTAWA`).
- Activity from Sep 2026 onward marked with the reference `DEMO` is generated demo data (`seed_demo.py`).
