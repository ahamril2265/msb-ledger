# MSB Ledger: 8-minute demo script

**Pitch (20 s):** Two companies run on two different systems: Rockwin on SQL Account and Mustawa on Peachtree 2005. MSB Ledger reads both, runs them in one place with SQL Account's accounting rules, and adds what Peachtree did better: profit on every sale.

0. **Three pages (15 s).** Open http://localhost:8040: Office (`/admin`), Field sales (`/sales`), POS till (`/pos`), each with its own sign-in. Try `till1` on `/admin`: it's refused and told to use `/pos`.
1. **Field salesperson on a phone (1 min).** Open `/sales` and sign in as `ali` in a phone-sized window.
   - Search an item: stock and selling price show, cost is hidden.
   - *New order* → type a customer **code** (e.g. `A1207`) and press Enter. Their current balance shows. Add 2 items → *Submit for approval*.
2. **Owner approves (1 min).** Open `/admin` and sign in as `owner`. The dashboard shows "orders waiting for approval" → *Review now*.
   - Open the order. Change a quantity: the row turns amber and shows what the salesperson originally asked for.
   - Add a note → *Approve & create sales order*. The history records who changed what.
3. **Order to invoice (1 min).** From the sales order: *Make delivery order* → *Save & post*.
   - Open *Ledger entries posted*: cost of goods / stock at weighted-average cost. This is Peachtree's perpetual costing.
   - *Make invoice* → post. The ledger shows the customer's own account / sales, with no second stock movement.
4. **Getting paid in one click (1 min).** On that invoice, click *Receive payment*.
   - Point out that everything is already filled in: customer, the amount still owed, *Paid into* (Bank, or wherever this customer paid last time), today's date, "Payment for IV-…". Type only the cheque / bank reference.
   - Raise the amount above what's owed: the window shows the extra going to the customer's **oldest other unpaid invoices**, and anything left kept as credit. Lower it: it becomes a part-payment.
   - *Record payment*. The invoice turns **Paid**, and the new **Payment history** shows the receipt number, method, reference and "still owed" after each payment. This is SQL Account's knock-off, without leaving the invoice.
5. **Tracking payments by invoice number (45 s).**
   - *Customer receipts*: the *For invoice(s)* column shows which invoices each receipt paid, and how much. Money not matched shows as "on account".
   - Type an invoice number (e.g. `IV-00064`) in the search: every receipt that paid toward it appears, including part-payments.
   - Open the customer → *Statement*: every invoice and receipt in date order with the running balance, what each was matched with, and which invoices are still open.
6. **POS till, modelled on SQL-POS (1.5 min).** Open `/pos` in another tab and sign in as `till1`. The till is fixed to Mustawa.
   - The home menu matches SQL-POS: **POS** ("Sorry, we're CLOSED"), Cash In, Cash Out, Close Counter, Print Last Receipt, Bills/Void, Price Checker, Held Bills.
   - Tap **POS**, enter the opening balance (tick *Save as default*), then **Open counter**.
   - Scan `A1013`, then type `3*1119` (quantity 3 in one scan). Use the function keys (+ − QTY x2 x3 UOM). PRICE / DISC / 5% / 10% are greyed out for a cashier: supervisor only.
   - **F4 Hold** the bill, ring up another, then **Resume** the first.
   - **F10 Pay**: put B$10 on **Credit Card** with an approval number, then **Cash** for the rest with a B$10 note. The receipt shows both payments and the change.
   - **Cash Out** B$5 "bought ice" (petty expense). **Bills / Void** a bill.
   - **Close Counter**: count the drawer note by note. Short? A note is required. Print the counter closing report (per payment type, cash in/out, expected vs counted).
   - In the office: *Reports → POS shifts & cash counts*. Rockwin's items are on sale in Mustawa (copied over, stock balanced against *Due to Rockwin*).
7. **Inventory (45 s).** *Items & stock* → filter *Only items to reorder* → open an item.
   - The stock card shows every movement with the average cost after each one.
   - The till sales from step 6 are in the stock card, and in *Cash sales* in the office.
8. **Back as the salesperson (15 s).** `ali` → *My orders*: Approved, with the office's change highlighted.
9. **Reports, both companies (1 min).** Switch the company picker to *Both companies (combined)*.
   - The dashboard chart is stacked Rockwin + Mustawa.
   - *Reports → Profit & loss*: sales between the two companies **and their cost** are eliminated.
   - *Balance sheet* shows the badge "assets = liabilities + equity". *Stock value* matches the stock account exactly.
10. **Controls (30 s).** *Settings* → lock the period up to yesterday → try to cancel an old invoice: refused. Mention re-import from the old systems and the Opening Balance Suspense (the old SQL Account books were out by 506k, and it's shown, not hidden).

**Tips**
- Do step 4 on a **Rockwin** invoice. Some Mustawa customers carry old credit balances from Peachtree, which makes their statements harder to explain on stage.
- Every dropdown is searchable: type a code or part of a name, then press Enter.
