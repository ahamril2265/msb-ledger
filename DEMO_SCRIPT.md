# MSB Ledger: demo script (empty start, about 10 minutes)

**The system starts empty.** No company data and no logins. Opening `/admin` goes straight into setup (no sign-in page); the last step creates the owner's login, so judges see the whole journey from a blank system. To reset after a rehearsal: `python seed_sample.py --empty --yes` (DEPLOY.md, step 2).

**Pitch (20 s):** Two companies run on two different systems: Rockwin on SQL Account and Mustawa on Peachtree 2005. MSB Ledger brings both into one place with SQL Account's accounting rules, and adds what Peachtree did better: guided company setup and profit on every sale.

**Logins:** none exist until setup finishes. In the wizard's *Your login* step, choose the owner's username and password, and leave *Also create sample staff logins* ticked so every page can be tried (password `demo123`):
| Page | Login | Role |
|---|---|---|
| `/admin` | the owner you create | Owner: everything |
| `/admin` | `books`, `counter`, `store` | Bookkeeper, counter sales, storekeeper |
| `/sales` | `ali`, `siti` | Field salespeople |
| `/pos` | `till1` | Cashier (sells for the first company set up) |

1. **Start screen and company setup (2.5 min).** Open `/admin`: no sign-in page; a start screen like Peachtree's offers *Open an existing company* (backup file), *Create a new company*, *Explore a sample company*, a guided tour and *Convert from SQL Account or Peachtree*. Click the moon (top right) to show dark mode, then *Create a new company*. The wizard follows Peachtree's New Company Setup:
   - *Company*: name (for example Mustawa Sdn Bhd), business type, registration no., address. Next with an empty name is refused.
   - *Chart of accounts*: pick *Distribution company* and click *View chart of accounts*: the accounts posting needs are marked. (Also offered: copy a company's chart, or only the essentials.)
   - *Accounting method*: accrual, as in SQL Account. *Posting method*: real time (or batch: drafts first, reviewed, then posted).
   - *Accounting periods*: financial-year start and first month of data; earlier dates are blocked. *Defaults*: customer and supplier terms, credit limit, currency.
   - *Your login*: owner name, username and password (typed twice); sample staff logins ticked.
   - *Finish*: you're signed in as the owner → *Open*. The dashboard is empty and ready. Sign out and back in to show the sign-in page now makes sense.
2. **Opening position (1 min).** *Journal entries → New*: bank 50,000 Dr / Share Capital 50,000 Cr → *Save & post*. The dashboard's Cash & bank shows 50,000.
3. **Masters (1.5 min).** *Suppliers → New* (terms default from setup). *Items & stock → New item*: code, price, a pack size (e.g. BAG of 300) and a barcode. *Customers → New*: terms and credit limit already filled in from setup; each customer gets its own ledger account.
4. **Buying stock (1 min).** *Purchase orders → New* → *Make goods received* → *Make purchase invoice*. *Items & stock* shows the quantity and the weighted average cost.
5. **Field salesperson and approval (1.5 min).** `/sales` as `ali` on a phone-sized window: search the item, see stock and price, pick the customer, submit. Back in `/admin` as owner: *Order approvals* → change a quantity → *Approve*: it becomes a sales order.
6. **Order to cash (1.5 min).** Sales order → *Make delivery order* → *Save & post* → *Make invoice* → *Save & post*. On the invoice, *Receive payment*: everything is filled in, only the reference is typed. The invoice shows Paid with its payment history.
7. **POS till (1 min).** `/pos` as `till1`: *Open counter* with a float, scan or type the item code, pay *Cash* with change due, print the receipt, then *Close counter* with a note-by-note cash count.
8. **Reports (45 s).** *Reports → Profit & loss*: sales, cost of goods sold on every sale, gross profit. *Balance sheet*: "assets = liabilities + equity". *Stock value* equals the stock account.
9. **A second company (optional, 45 s).** Company picker → *+ Set up a new company…* → *Copy the chart of accounts from an existing company*. The picker now offers *Both companies (combined)*.

10. **Sign out (15 s).** The Office page returns to the start screen: *Open an existing company* signs in and lists the companies to choose from, like Peachtree's Open dialog.
11. **Running it for real (1 min).** *Users & logins* → *New login*: a cashier for the till, with role, password and which page they sign in at. *Settings → Backup & reset*: download a backup (one file with everything), restore it, or reset back to the start screen.

**Tips**
- Every dropdown is searchable: type a code or part of a name, then press Enter.
- Settings → *Company information & defaults* changes anything from setup later (owner only); *Period lock* closes months.
