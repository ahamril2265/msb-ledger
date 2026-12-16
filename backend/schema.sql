-- MSB Ledger schema. Accounting follows SQL Account: every posted document writes balanced gl_entry rows;
-- every customer/supplier owns a sub-account under the AR/AP control account; payments are matched via allocation.

CREATE TABLE company (
  id serial PRIMARY KEY, code text UNIQUE NOT NULL, name text NOT NULL,
  currency_symbol text NOT NULL DEFAULT 'B$', locked_until date, source_system text, source_file text, imported_at timestamptz
);

CREATE TABLE app_user (
  id serial PRIMARY KEY, username text UNIQUE NOT NULL, full_name text NOT NULL,
  role text NOT NULL CHECK (role IN ('admin','bookkeeper','sales','store','field_sales')),
  password_hash text NOT NULL, active boolean NOT NULL DEFAULT true
);

CREATE TABLE account (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company,
  code text NOT NULL, name text NOT NULL,
  type text NOT NULL CHECK (type IN ('asset','liability','equity','income','cogs','expense')),
  special text,          -- AR_CONTROL AP_CONTROL CUSTOMER SUPPLIER BANK CASH STOCK SALES SALES_RETURN COGS STOCK_ADJ OB_SUSPENSE RETAINED
  parent_id int REFERENCES account, active boolean NOT NULL DEFAULT true,
  UNIQUE (company_id, code)
);
CREATE INDEX ON account(company_id, special);

CREATE TABLE customer (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, code text NOT NULL, name text NOT NULL,
  address text, city text, phone text, area text, agent text,
  credit_limit numeric(14,2) DEFAULT 0, credit_term_days int DEFAULT 30,
  account_id int NOT NULL REFERENCES account, active boolean NOT NULL DEFAULT true,
  UNIQUE (company_id, code)
);

CREATE TABLE supplier (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, code text NOT NULL, name text NOT NULL,
  address text, phone text, credit_term_days int DEFAULT 30,
  account_id int NOT NULL REFERENCES account, active boolean NOT NULL DEFAULT true,
  UNIQUE (company_id, code)
);

CREATE TABLE item (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, code text NOT NULL, description text NOT NULL,
  item_group text, base_uom text NOT NULL DEFAULT 'UNIT', sell_price numeric(14,4) NOT NULL DEFAULT 0,
  barcode text, reorder_level numeric(14,4) NOT NULL DEFAULT 0, stock_control boolean NOT NULL DEFAULT true,
  qty_on_hand numeric(16,4) NOT NULL DEFAULT 0,   -- base units
  avg_cost numeric(16,6) NOT NULL DEFAULT 0,      -- weighted average cost per base unit
  stock_value numeric(14,2) NOT NULL DEFAULT 0,   -- running value; avg_cost = stock_value / qty_on_hand
  active boolean NOT NULL DEFAULT true,
  UNIQUE (company_id, code)
);
CREATE TABLE item_uom (
  item_id int NOT NULL REFERENCES item ON DELETE CASCADE, uom text NOT NULL, rate numeric(14,4) NOT NULL DEFAULT 1,
  price numeric(14,4), barcode text, PRIMARY KEY (item_id, uom)
);
CREATE INDEX ON item_uom(barcode);

-- Document types:
--  QT quotation, SO sales order, DO delivery order, IV invoice, CS cash sale, CN credit note, DN debit note,
--  PO purchase order, GR goods received, PI purchase invoice, OR customer receipt, PV supplier payment,
--  JE journal, TR bank transfer, AJ stock adjustment, OB opening balance
CREATE TABLE document (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company,
  doc_type text NOT NULL, doc_no text NOT NULL, doc_date date NOT NULL,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','posted','cancelled')),
  customer_id int REFERENCES customer, supplier_id int REFERENCES supplier,
  bank_account_id int REFERENCES account,          -- OR/PV/CS/TR: cash or bank account
  to_account_id int REFERENCES account,            -- TR: destination
  description text, reference text, total numeric(14,2) NOT NULL DEFAULT 0,
  source_doc_id int REFERENCES document,           -- converted from (QT->SO->DO->IV, PO->GR->PI)
  closed boolean NOT NULL DEFAULT false,           -- fully converted / no longer open
  created_by int REFERENCES app_user, created_at timestamptz NOT NULL DEFAULT now(),
  posted_at timestamptz,
  UNIQUE (company_id, doc_type, doc_no)
);
CREATE INDEX ON document(company_id, doc_type, doc_date);

CREATE TABLE document_line (
  id serial PRIMARY KEY, document_id int NOT NULL REFERENCES document ON DELETE CASCADE, seq int NOT NULL,
  item_id int REFERENCES item, description text, qty numeric(14,4) NOT NULL DEFAULT 0,
  uom text, uom_rate numeric(14,4) NOT NULL DEFAULT 1, unit_price numeric(14,4) NOT NULL DEFAULT 0,
  discount numeric(14,2) NOT NULL DEFAULT 0, amount numeric(14,2) NOT NULL DEFAULT 0,
  account_id int REFERENCES account,               -- JE lines / non-stock lines
  debit numeric(14,2) NOT NULL DEFAULT 0, credit numeric(14,2) NOT NULL DEFAULT 0,  -- JE / OB lines
  unit_cost numeric(16,6)                          -- base-unit cost used when posted
);

CREATE TABLE gl_entry (
  id bigserial PRIMARY KEY, company_id int NOT NULL REFERENCES company, document_id int NOT NULL REFERENCES document,
  entry_date date NOT NULL, account_id int NOT NULL REFERENCES account,
  debit numeric(14,2) NOT NULL DEFAULT 0, credit numeric(14,2) NOT NULL DEFAULT 0,
  description text, cleared_on date                -- bank reconciliation
);
CREATE INDEX ON gl_entry(company_id, account_id, entry_date);
CREATE INDEX ON gl_entry(document_id);

CREATE TABLE stock_move (
  id bigserial PRIMARY KEY, company_id int NOT NULL REFERENCES company, item_id int NOT NULL REFERENCES item,
  document_id int NOT NULL REFERENCES document, move_date date NOT NULL,
  qty numeric(16,4) NOT NULL,                      -- base units, + in / - out
  unit_cost numeric(16,6) NOT NULL, value numeric(14,2) NOT NULL,
  qty_after numeric(16,4) NOT NULL, avg_cost_after numeric(16,6) NOT NULL
);
CREATE INDEX ON stock_move(item_id, id);

-- Knock-off: a receipt/credit note (or supplier payment) settling an invoice (or purchase invoice)
CREATE TABLE allocation (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company,
  from_doc_id int NOT NULL REFERENCES document, to_doc_id int NOT NULL REFERENCES document,
  amount numeric(14,2) NOT NULL CHECK (amount > 0)
);

-- Field-sales order requests awaiting admin review
CREATE TABLE order_request (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, req_no text NOT NULL,
  customer_id int NOT NULL REFERENCES customer, salesperson_id int NOT NULL REFERENCES app_user,
  status text NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','approved','rejected')),
  note text, submitted_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by int REFERENCES app_user, reviewed_at timestamptz, review_note text,
  sales_order_id int REFERENCES document, total numeric(14,2) NOT NULL DEFAULT 0,
  UNIQUE (company_id, req_no)
);
CREATE TABLE order_request_line (
  id serial PRIMARY KEY, request_id int NOT NULL REFERENCES order_request ON DELETE CASCADE, seq int NOT NULL,
  item_id int NOT NULL REFERENCES item, qty numeric(14,4) NOT NULL, uom text, uom_rate numeric(14,4) NOT NULL DEFAULT 1,
  unit_price numeric(14,4) NOT NULL, amount numeric(14,2) NOT NULL,
  submitted_qty numeric(14,4), submitted_price numeric(14,4)    -- what the salesperson originally asked for
);

CREATE TABLE audit_log (
  id bigserial PRIMARY KEY, company_id int, user_id int REFERENCES app_user, at timestamptz NOT NULL DEFAULT now(),
  entity text NOT NULL, entity_id int, action text NOT NULL, detail jsonb
);

CREATE TABLE doc_sequence (company_id int NOT NULL, doc_type text NOT NULL, next_no int NOT NULL, PRIMARY KEY (company_id, doc_type));
