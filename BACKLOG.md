# MSB Ledger: backlog

All three items below were **implemented on 16 Dec 2026** and are covered by tests (section 18 of `backend/test_system.py`).

## 1. Search in every dropdown, including by code / ID (done)
**Today:**
- Customer, supplier and item pickers already search, on the server, by **name or code** (e.g. `RC001`, `SB1013`).
- The account picker searches by code and name, but in the browser only.
- These dropdowns can't be searched at all: unit of measure, company switcher, bank/cash account on receipts and payments, and the report filters.

**To do:**
- Make every dropdown typeable and searchable.
- Search by the unique code in every picker: customer code, supplier code, item code, account code. Also by document number where a document is picked, and by barcode in item pickers (barcode already works in the item list and the scan box, not inside the picker).
- Show the code in front of the name in every option (e.g. `RC001 · Kedai Runcit Sinar Baru`), so what you type is visible in the result.
- An exact code match goes to the top of the results, so typing a full code selects it with Enter.
- Keyboard: type → arrow keys → Enter, without the mouse.

## 2. Receive payment directly from the invoice page (done)
**Today:** the invoice's "Receive payment" button opens an empty receipt form. You must pick the customer again, type the amount and match it to the invoice yourself.

**To do:**
- The button opens a small window on the invoice page itself, with:
  - **Amount** filled in with what's still owed (can be changed for part-payments)
  - **Paid into**: Bank by default, switchable to Cash
  - **Date**: today
  - **Reference**: optional cheque / bank reference
- One click, **Record payment**, posts the receipt and matches it to this invoice automatically.
- The invoice refreshes and shows Paid or the new outstanding amount, with the receipt listed under payment matching.
- If the amount is more than the invoice owes, the extra stays as an unmatched credit on the customer's account, and the window says so.
- The same quick window goes on supplier purchase invoices ("Pay supplier").

**Fields filled in automatically** (Invoices → open an invoice → Receive payment), whether in the quick window or the full receipt form:

| Field | Filled with |
|---|---|
| Customer | The invoice's customer, locked |
| Amount | What the invoice still owes |
| Matched to | This invoice, already ticked for the full amount |
| Paid into | Bank (or the account this customer paid into last time) |
| Date | Today |
| Description | "Payment for IV-00174" |
| Reference | Empty, for the cheque / bank reference |
| Other unpaid invoices | Listed below with the customer's total owed, in case they pay several at once |

- Changing the amount re-matches automatically: less = part-payment on this invoice; more = this invoice in full, then the oldest other unpaid invoices, and any remainder on account.
- Only the reference needs typing; everything else is one click to confirm.

## 3. Track every payment by invoice number (done)
**Today:**
- The system already records which invoice each receipt pays.
- You can see it only by opening a single receipt or invoice.
- The receipts list shows no invoice numbers, and you can't search receipts by invoice number.

**To do:**
- **Receipts list**: new column "For invoice(s)" showing e.g. `IV-00174, IV-00175`. Part-payments show the amount per invoice.
- **Search by invoice number**: typing `IV-00174` in the receipts search finds every receipt that paid it.
- **Invoices list**: new column "Paid by" with the receipt number(s) and date of last payment.
- **Invoice page**: a payment history table listing each receipt number, date, amount, method (bank/cash), reference, and the running amount still owed.
- **Printed receipt**: lists the invoice numbers it settles, so the customer's copy shows what was paid.
- **Unmatched money**: a receipt with money not yet matched to an invoice is clearly flagged "on account" in the list, so nothing goes untracked.
- **Customer statement** (new report): per customer, every invoice and the receipts against it, in date order with the running balance.
- The same for suppliers: payments listed against purchase invoice numbers.
