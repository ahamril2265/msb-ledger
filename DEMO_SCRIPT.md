# MSB Ledger: demo script for the judges (about 18 minutes)

**Site:** https://msb-ledger.vercel.app. It works on a laptop, a tablet (the till has a touch mode) and a phone (the field-sales page).

**The story in one line:** Rockwin keeps its books in SQL Account and Mustawa in Peachtree 2005. MSB Ledger brings both into one system that follows SQL Account's accounting rules, and adds what Peachtree did well: guided company setup and profit worked out on every sale. Around that it adds a phone page for field sales and a touch-screen till.

Every figure below was worked out by hand and checked against the system in a full test run, so judges can verify the accounting as they go.

---

## Before the demo (presenter)

1. **Start from an empty system**, so the judges see the whole journey. Either:
   - signed in as owner: *Settings → Backup & reset → Download backup*, then *Reset everything* (type `RESET`). This clears your own companies; if other owners made companies, each resets their own; or
   - on the office PC: `python seed_sample.py --empty --yes` with `DATABASE_URL` set to Neon (see DEPLOY.md).
2. Open https://msb-ledger.vercel.app/admin and check that it shows **Start MSB Ledger**.
3. Have the **setup code** at hand (the `MSB_SETUP_CODE` value in Vercel) and a phone with an **authenticator app** (Google Authenticator, Microsoft Authenticator or Authy) for the owner login. No phone needed if you choose **Not now** in step 1, but then the 2FA part of the security step can't be shown.
4. Have a second browser window ready (or a phone) for the field-sales page, and a tablet if you have one for the till.

**Logins.** None exist until setup finishes. At the *Your login* step you create the owner. Tick *Also create a login for each staff role* so every page can be tried. Each gets its own temporary password, shown **once** when setup finishes: click *Copy all* and keep the list open for the demo. The first time each one signs in, it asks for a new password of 12 characters or more (for example four unrelated words). The temporary ones stop working after 24 hours.

| Page | Login | Role |
|---|---|---|
| `/admin` | the owner you create | Owner: everything |
| `/admin` | `books`, `counter`, `store` | Bookkeeper, counter sales, storekeeper |
| `/sales` | `ali`, `siti` | Field salespeople (phone) |
| `/pos` | `till1` | Cashier |

---

## 1. Start screen and company setup (3 min)

Open `/admin`. There is no sign-in page yet. Type the setup code (it stops strangers from claiming an empty site), and a start screen modelled on Peachtree's *Start Peachtree* window offers:
- *Open an existing company* (a backup file)
- *Create a new company*
- *Explore a sample company*
- *Take a guided tour*
- *Convert from SQL Account or Peachtree*
- *Exit*

Click the **moon** (top right) to show dark mode, then switch back. Choose **Create a new company**. The wizard follows Peachtree's *New Company Setup*:

| Step | Enter | Point out |
|---|---|---|
| Company | `Seri Ujian Trading Sdn Bhd`, registration `RC/00055555`, address in Kiulap, Bandar Seri Begawan | Brunei districts; Next with an empty name is refused |
| Chart of accounts | **Distribution company**, then *View chart of accounts* | 41 accounts; the ones posting needs are marked. Also offered: copy another company's chart, or only the essentials |
| Accounting method | Accrual | As in SQL Account. Cash is shown, greyed out, with the reason |
| Posting method | Real time | Batch = drafts first, reviewed, then posted |
| Accounting periods | January year start, first month = this month | Earlier dates are blocked |
| Defaults | 30 days, B$ 5,000 credit limit | Used automatically for new customers and suppliers |
| Your login | Owner name, username, password typed twice | This is the company's one owner. Tick the staff logins |

**Finish** signs you in as the owner and shows the staff passwords. Click **Open**: *Protect your owner login* asks you to scan a QR code with the authenticator app and type the 6-digit code. Save the recovery codes, and you're on an empty dashboard. (Or click **Not now** to skip it; it can be turned on later under *Settings → Security*.)

## 2. Opening balance and master data (2 min)

- **Accounting → Beginning balances:** Bank (1010) **50,000** in the debit column, Share Capital (3000) **50,000** in the credit column. The header shows *Balanced ✓*; *Save*. (Type 49,000 for capital first to show the 1,000 difference going to Opening Balance Equity, then correct it.)
- **Suppliers → New:** `S001` *Test Plastics Supplier*. Payment terms fill in as 30 days from setup.
- **Customers → New:** `C001` *Kedai Ujian Satu*. Credit limit 5,000 and 30 days fill in from setup. Each customer gets its own ledger account, as in SQL Account: show it in *Chart of accounts → Trade Debtors → Show 1 customer accounts*.
- **Items & stock → New item:**
  - *Categories* (button on the items list): add **CARRY BAG**;
  - code `T1013`, *Test Bag 10x13*, category **CARRY BAG** from the dropdown, base unit `PKT`, price **0.50**, barcode `299990000011`, reorder at 500;
  - *Add pack size*: `BAG` = **100** PKT at **45.00**.

## 3. Buying stock and placing it (2.5 min)

1. **Purchase orders → New:** supplier S001, item T1013, unit **BAG**, quantity **20**, price **30.00**. Total 600.00. *Save & confirm*.
2. **Make goods received → Save & post.** The ledger shows Stock 600 debit and Goods Received Not Invoiced 600 credit.
3. **Make purchase invoice → Save & post.** Goods Received Not Invoiced is cleared and the supplier is owed 600.
4. **Pay supplier:** the payment window is already filled in (600.00 from the bank, "Payment for PI-00001"). *Record payment*. The invoice shows **PAID**.
5. **Items & stock → T1013:** **2,000 PKT** at an average cost of **0.30**, with a stock card showing every movement.
6. **Stock locations → New location:** `Shop`. In its **⋯** menu choose *Use it for the till*.
7. **Move stock:** from Main to Shop, item T1013, unit **BAG**, quantity **5**. *Save & post*. The item now shows Main **1,500** and Shop **500**, still 2,000 in all at 0.30: moving goods changes no cost or profit. (Then try to move another 16 BAG: it's refused, because Main has only 1,500 PKT, or 15 BAG, left.)

## 4. Field sales on a phone, then approval (2 min)

1. In the second window (phone-sized), open `/sales`, sign in as `ali` and choose a password when asked. *Check stock* shows 2,000 PKT, how many are at each location, and the selling prices, **but no cost**.
2. *New order:* type `C001` and it shows how much the customer already owes. Add T1013, switch to **BAG**, quantity **3**. Total 135.00. *Submit for approval*.
3. Back in `/admin` as owner, the dashboard says **"1 order from field sales waiting for approval"** → *Review now*. Open REQ-00001 and change the quantity to **4**. The original request ("Salesperson asked: 3") stays visible. Add a note, then **Approve & create sales order**. It becomes SO-00001.
4. On the phone, *My orders* shows it as **Approved**, with the owner's change highlighted.

## 5. Order to cash (2 min)

1. **SO-00001 → Make delivery order → Save & post.** Cost of goods sold is exactly **120.00** (400 PKT × 0.30): profit is worked out on every sale.
2. **Make invoice → Save & post.** Customer 180 debit, Sales 180 credit. No second cost entry, because the delivery order already took the stock.
3. **Receive payment** on the invoice. Everything is filled in; change the amount to **100** and the window says *"Part-paid, B$ 80.00 left"*. Record it. The invoice shows **PART-PAID** with its payment history.
4. **Receive payment** again: it suggests exactly **80.00**. Record it, and the invoice shows **PAID** (OR-00001 + OR-00002).
5. **Customer receipts:** the *For invoice(s)* column shows which invoices each receipt paid. Search by an invoice number to find its payments.

## 6. The till: keyboard and touch (2.5 min)

Open `/pos`, sign in as `till1` and choose a password when asked. The till sells for the company you set up.

1. **Touch mode.** On a tablet it switches on by itself; on a laptop tap **Touch mode** in the top bar.
2. **Open the counter:** tap **1 5 0** on the number pad for a B$ 150 float. No on-screen keyboard appears. *Sell stock from* already says **Shop**, so the till only reduces the shop's stock.
3. **Ringing up:** product tiles fill the screen, filtered by category. Tap *Test Bag 10x13* **twice**. In the bill on the right, use the big **−/+** buttons, or select a line and tap **QTY** to type a quantity on the pad.
4. **Barcode scanner:** without tapping the search box, scan `299990000011` (a USB or Bluetooth scanner types it). The item is added, and no on-screen keyboard pops up.
5. **PAY:** choose Cash, tap the amount handed over on the pad (or a quick note button), and the change shows. *Complete bill* shows the receipt, and *Print* prints it at till-roll size.
6. **Keyboard mode:** tap *Keyboard mode* to show the SQL-POS-style grid. Type `10*T1013` + Enter to add 10 at once. Keys: F2 products, F4 hold, F10 pay.
7. **Close counter:**
   - the summary lists sales per payment type and the cash expected;
   - in touch mode, count the drawer with **−/+** for each note and coin;
   - any difference needs an explanation;
   - the closing report prints.

## 7. Reports: the accounting adds up (1.5 min)

The figures follow from the steps above. If the till sold **N packets** of T1013 at 0.50 (for example N = 13 after two taps, one scan and `10*T1013`), the reports show:

| Report | Formula | With N = 13 |
|---|---|---|
| Profit & loss: sales | 180 + 0.50 × N | **186.50** |
| Cost of goods sold | 120 + 0.30 × N | **123.90** |
| Profit | 60 + 0.20 × N | **62.60** |
| Balance sheet | Cash 0.50 × N + Bank 49,580 + Stock 0.30 × (1,600 − N) = 50,000 + profit | 6.50 + 49,580 + 476.10 = **50,062.60** |
| Stock value | 0.30 × (1,600 − N), *"matches the stock account exactly"* | **476.10** |
| Stock by location: Main | 1,500 − 400 delivered = 1,100 PKT × 0.30 | **330.00** |
| Stock by location: Shop | 500 − N = 487 PKT × 0.30 | **146.10** |

The balance sheet shows *"Balances: assets = liabilities + equity"*. The till's opening float is drawer cash, not a bookkeeping entry, so it doesn't appear here. In *Stock by location*, pick one location or a past date, and click **Excel** to download it.

## 8. Your own look: letterhead and templates (1.5 min)

1. **Settings → Templates → Letterhead:** *Add a logo* (any PNG or JPEG), type a line under the name, and *Save letterhead*. The preview beside it changes as you type. Switch it to *Till receipt* to see the same logo there.
2. Open the invoice from step 5 and click **Print**. The window shows the exact pages, now with the letterhead. Click **Design your own**.
3. **Options:** change the colour and the table style. Under *Columns*, untick *Discount* and rename *Item*. Under *Words*, add a signature line.
4. **Drag and drop:** drag the totals somewhere else, resize them, then press Ctrl+Z to undo. *Field* adds anything the system knows, such as the due date.
5. Name it, tick *Use as the default* and save. Print the invoice again: it uses the new template.
6. **The point for the judges:** a template changes the look, never the figures. Hide the *Profit* column of *Sales & profit by item* and the printed page says *"Not shown: Profit."*

## 9. Running it as a real business (1.5 min)

- **Users & logins:** *New login* creates a cashier, shows a temporary password once and says which page they sign in at. The cashier chooses their own password at the first sign-in, so the owner never knows it. Switching a login off signs that person out at their next click. A login made by mistake can be deleted, as long as it hasn't made any records.
- **Chart of accounts:** *New account* (for example 1030 Bank - Baiduri, marked as a bank account, so it appears in the payment screens). Open an account to rename, recode, switch off (at a zero balance) or delete it (if never used). The main bank account explains that the posting rules use it, so it can only be renamed.
- **Live updates:** open the dashboard on a second device (or a second browser), ring up a till sale on the first; within 20 seconds the dashboard and lists update without a refresh.
- **Settings:** company details and defaults are editable; *Period lock* closes a month.
- **Backup & reset:** one file with everything of this owner; restore it, or start again.
- **Delete this company:** you type the company's name to confirm.
- **Another company with its own owner:** sign out, *Create a new company*, setup code, wizard. Its last step makes that company's owner login. Signed in with it, the first company is nowhere to be seen; on *Open an existing company*, picking the other one with this login is refused.
- **A second company of your own:** company picker → *+ Set up a new company…* → copy the first company's chart. The picker then offers *All companies (combined)*: reports for both, with sales between the companies removed.

## 10. Audit pack (1.5 min)

1. Sidebar → **Audit pack** → *New audit pack*. The period defaults to the financial year to date. The pack holds:
   - the profit and loss and balance sheet (with last year alongside);
   - the trial balance, debtors and creditors ageing and stock valuation, all as at the period end;
   - the general ledger, the period's journals and the audit trail.
2. **Only the owner edits.**
   - Click the rent figure, change it to 10,500 and give a reason. The cell turns yellow and is marked *, and total expenses and net profit follow.
   - A red warning appears because the P&L profit no longer matches the balance sheet. Edits are never hidden.
   - Reword a line with the pencil, and add a note under a report and on the cover.
3. **Schedule of edits** tab: the ledger figure, the reported figure, the difference, the reason, who and when.
4. **PDF** and **Excel**:
   - the PDF has a cover, contents, a DRAFT watermark, the edited lines marked, the schedule of edits and a sign-off page;
   - in Excel, the edited cells are yellow, with the ledger figure in a comment.
5. **Finalise** (tick *lock the books up to the period end*). The pack is frozen and downloads the same forever, even if the books change. *Revise (copy)* starts a new draft.
6. Signed in as `books`, the bookkeeper can open and download packs but sees no edit controls.

## 11. Security (1 min, optional)

- **Roles:** sign in to `/admin` as `till1` and you are refused and told to use `/pos`. A cashier or field salesperson can't read the dashboard, the chart of accounts or any balances.
- **Two-step sign-in:** sign out and back in as the owner: the password alone isn't enough, and a code can't be used twice. *Download backup* or *Reset everything* asks for the password and a code again (if you signed in more than 5 minutes ago). An owner who prefers to go without can choose *Not now* at the first sign-in, or turn it off under *Settings → Security*, with the password and a code.
- **Wrong passwords:** after **5** wrong passwords the next try has to wait 30 seconds, then 1 minute, 2 minutes and so on ("Too many wrong passwords or codes…"). Try it with `store`: in a browser that has never signed in as `store`, so nobody else is held up.
- **Weak passwords:** try `password1234` or the company's name as a new password: refused.
- **Password changes:** changing your password (*menu under your name*) signs out every other session of that login immediately.
- **Under the hood:**
  - passwords are bcrypt-hashed; sessions live in the database behind cookies that scripts can't read;
  - every page has browser protection headers;
  - all database queries are parameterised;
  - nearly 900 automated checks cover the accounting, the roles and the security.

## Talking points: the integration

- **Real books imported:** the importers read Rockwin's SQL Account backup (Firebird) and Mustawa's Peachtree 2005 company files (`.ptb`, through a Btrieve reader written for this project). Re-importing is tested.
- **Old books that don't balance** keep the difference visible in an *Opening Balance Suspense* account, never hidden (SQL Account's opening balances were out by B$ 506,151.82).
- **No real company data on the live site**, only what you type in or the sample company.

**Tips**
- Every dropdown is searchable: type a code or part of a name, then press Enter.
- After the demo, reset again (Before the demo, step 1) so the next judge starts clean.
- If a page looks out of date after a deployment, reload once. The site tells browsers not to keep old copies.
