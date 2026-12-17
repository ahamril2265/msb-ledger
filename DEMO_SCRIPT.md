# MSB Ledger: 9-minute demo script

**All data in the demo is sample data.** Only the two company names are real. Every customer, supplier, product, price and transaction is made up (`backend/seed_sample.py`), so judges can click anything.

**Pitch (20 s):** Two companies run on two different systems: Rockwin on SQL Account and Mustawa on Peachtree 2005. MSB Ledger brings both into one place with SQL Account's accounting rules, and adds what Peachtree did better: profit on every sale.

**Logins** (password `demo123`; they're in the README, not on the sign-in pages):
| Page | Login | Role |
|---|---|---|
| `/admin` | `owner` | Owner: everything |
| `/admin` | `books`, `counter`, `store` | Bookkeeper, counter sales, storekeeper |
| `/sales` | `ali`, `siti` | Field salespeople |
| `/pos` | `till1` | Cashier (Mustawa) |

0. **Three pages (15 s).** Open the site: Office (`/admin`), Field sales (`/sales`), POS till (`/pos`), each with its own sign-in. Try `till1` on `/admin`: it's refused and told to use `/pos`.
1. **Field salesperson on a phone (1 min).** Open `/sales` and sign in as `ali` in a phone-sized window.
   - Search `SB1013`: stock and selling prices show, cost is hidden.
   - *New order* → type customer code `RC001` (Kedai Runcit Sinar Baru) and press Enter. Their balance shows. Add 2 items → *Submit for approval*.
2. **Owner approves (1 min).** Open `/admin` and sign in as `owner`. The dashboard shows "orders waiting for approval" → *Review now*.
   - Open the order. Change a quantity: the row turns amber and shows what the salesperson originally asked for.
   - Add a note → *Approve & create sales order*. The history records who changed what.
3. **Order to invoice (1 min).** From the sales order: *Make delivery order* → *Save & post*.
   - Open *Ledger entries posted*: cost of goods / stock at weighted-average cost. This is Peachtree's perpetual costing.
   - *Make invoice* → post. The ledger shows the customer's own account / sales, with no second stock movement.
4. **Getting paid in one click (1 min).** On that invoice, click *Receive payment*.
   - Everything is filled in: customer, the amount still owed, *Paid into* (Bank, or wherever this customer paid last time), today's date, "Payment for IV-…". Type only a cheque / bank reference.
   - Raise the amount above what's owed: the extra goes to the customer's **oldest other unpaid invoices**, and anything left is kept as credit. Lower it: it becomes a part-payment.
   - *Record payment*. The invoice turns **Paid**, and **Payment history** shows the receipt number, method, reference and what's still owed.
5. **Tracking payments by invoice number (45 s).**
   - *Customer receipts*: the *For invoice(s)* column shows which invoices each receipt paid, and how much. Money not matched shows as "on account".
   - Search an invoice number (for example `IV-00056`, part-paid): every receipt that paid toward it appears.
   - Open a customer → *Statement*: every invoice and receipt in date order with the running balance and what each was matched with.
6. **POS till, modelled on SQL-POS (1.5 min).** Open `/pos` in another tab and sign in as `till1`. The till sells for Mustawa.
   - The home menu matches SQL-POS: **POS** ("Sorry, we're CLOSED"), Cash In, Cash Out, Close Counter, Print Last Receipt, Bills/Void, Price Checker, Held Bills.
   - Tap **POS**, enter the opening balance, then **Open counter**.
   - Scan barcode `210000000001` (SB1013 bag), then type `3*SS0008` (3 packets of straws). Use the function keys (+ − QTY x2 x3 UOM). PRICE / DISC / 5% / 10% are greyed out for a cashier: supervisor only.
   - **F4 Hold** the bill, ring up another, then **Resume** the first.
   - **F10 Pay**: put part on **Credit Card** with an approval number and the rest in **Cash**. The receipt shows both payments and the change.
   - **Cash Out** a small petty expense. **Bills / Void** a bill.
   - **Close Counter**: count the drawer note by note. Short? A note is required. Print the counter closing report.
   - In the office: *Reports → POS shifts & cash counts*.
7. **Inventory (45 s).** *Items & stock* → filter *Only items to reorder* → open an item. The stock card shows every movement with the average cost after each one.
8. **Back as the salesperson (15 s).** `ali` → *My orders*: Approved, with the office's change highlighted.
9. **Reports, both companies (1 min).** Switch the company picker to *Both companies (combined)*.
   - The dashboard chart is stacked Rockwin + Mustawa.
   - *Reports → Profit & loss*: sales between the two companies **and their cost** are eliminated (Rockwin sells to its sister company).
   - *Balance sheet* shows "assets = liabilities + equity". *Stock value* matches the stock account exactly.
10. **Controls (30 s).** *Settings* → lock the period up to yesterday → try to cancel an older invoice: refused. Mention that real books import from SQL Account and Peachtree, and any imbalance in the old books goes to an *Opening Balance Suspense* account instead of being hidden.
11. **Setting up a new company (1 min).** Company picker → *+ Set up a new company…* (or *Settings → Set up a new company*). The wizard follows Peachtree's New Company Setup:
   - *Company*: name, business type, registration no., address and contacts. Next with an empty name is refused.
   - *Chart of accounts*: a ready-made chart for retail, distribution, service, manufacturing or construction (*View chart of accounts* shows it, with the accounts posting needs marked), a copy of another company's chart, or only the essential accounts.
   - *Accounting method* (accrual, like SQL Account), *Posting method* (real time, or batch: drafts first, posted after review), *Accounting periods* (financial-year start, first month of data, block earlier dates) and *Defaults* (customer and supplier terms, credit limit, currency).
   - *Finish* shows next steps; open the company. With *Batch* chosen, a new invoice offers *Save for review* first. Everything can be changed later under *Settings → Company information & defaults*.
   - Reset the demo afterwards (below) so the extra company doesn't stay on the live site.

**Tips**
- Every dropdown is searchable: type a code or part of a name, then press Enter.
- To reset the demo after rehearsing: run `python seed_sample.py --yes` again (see DEPLOY.md for the live site).
