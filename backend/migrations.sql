-- Idempotent upgrades applied on top of schema.sql (safe to run any number of times).

-- POS: cashier role
ALTER TABLE app_user DROP CONSTRAINT IF EXISTS app_user_role_check;
ALTER TABLE app_user ADD CONSTRAINT app_user_role_check CHECK (role IN ('admin','bookkeeper','sales','store','field_sales','cashier'));

-- POS: how a cash sale was paid
ALTER TABLE document ADD COLUMN IF NOT EXISTS pay_method text;          -- cash | card | ewallet
ALTER TABLE document ADD COLUMN IF NOT EXISTS tendered numeric(14,2);   -- cash handed over

-- POS: till shifts (opening float -> sales -> cash count)
CREATE TABLE IF NOT EXISTS pos_shift (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, user_id int NOT NULL REFERENCES app_user,
  shift_no text NOT NULL, opened_at timestamptz NOT NULL DEFAULT now(), opening_float numeric(14,2) NOT NULL DEFAULT 0,
  closed_at timestamptz, expected_cash numeric(14,2), counted_cash numeric(14,2), note text
);
CREATE UNIQUE INDEX IF NOT EXISTS pos_shift_one_open ON pos_shift(company_id, user_id) WHERE closed_at IS NULL;
ALTER TABLE document ADD COLUMN IF NOT EXISTS shift_id int REFERENCES pos_shift;

-- POS (modelled on SQL-POS): payment types, split payments, cash in / out, remembered float
CREATE TABLE IF NOT EXISTS pos_paytype (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, code text NOT NULL, name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('cash','card','online')), account_id int NOT NULL REFERENCES account,
  sort int NOT NULL DEFAULT 0, active boolean NOT NULL DEFAULT true, UNIQUE (company_id, code)
);
CREATE TABLE IF NOT EXISTS document_payment (
  id serial PRIMARY KEY, document_id int NOT NULL REFERENCES document ON DELETE CASCADE,
  paytype_id int NOT NULL REFERENCES pos_paytype, amount numeric(14,2) NOT NULL CHECK (amount > 0), reference text
);
CREATE INDEX IF NOT EXISTS document_payment_doc ON document_payment(document_id);
CREATE TABLE IF NOT EXISTS pos_cash_move (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, shift_id int NOT NULL REFERENCES pos_shift,
  user_id int NOT NULL REFERENCES app_user, kind text NOT NULL CHECK (kind IN ('in','out')), amount numeric(14,2) NOT NULL CHECK (amount > 0),
  reason text NOT NULL, document_id int REFERENCES document, created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE company ADD COLUMN IF NOT EXISTS pos_default_float numeric(14,2) NOT NULL DEFAULT 100;

-- Company setup wizard: profile, accounting choices and defaults (like Peachtree's New Company Setup)
ALTER TABLE company ADD COLUMN IF NOT EXISTS business_type text NOT NULL DEFAULT 'Sdn Bhd (private limited)';
ALTER TABLE company ADD COLUMN IF NOT EXISTS reg_no text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS tax_no text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS address1 text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS address2 text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS city text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS district text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS postcode text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS country text NOT NULL DEFAULT 'Brunei Darussalam';
ALTER TABLE company ADD COLUMN IF NOT EXISTS phone text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS fax text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS website text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS industry text;
ALTER TABLE company ADD COLUMN IF NOT EXISTS accounting_method text NOT NULL DEFAULT 'accrual';
ALTER TABLE company ADD COLUMN IF NOT EXISTS posting_method text NOT NULL DEFAULT 'real_time' CHECK (posting_method IN ('real_time','batch'));
ALTER TABLE company ADD COLUMN IF NOT EXISTS fiscal_year_start int NOT NULL DEFAULT 1 CHECK (fiscal_year_start BETWEEN 1 AND 12);
ALTER TABLE company ADD COLUMN IF NOT EXISTS first_period date;
ALTER TABLE company ADD COLUMN IF NOT EXISTS cust_terms_days int NOT NULL DEFAULT 30;
ALTER TABLE company ADD COLUMN IF NOT EXISTS cust_credit_limit numeric(14,2) NOT NULL DEFAULT 5000;
ALTER TABLE company ADD COLUMN IF NOT EXISTS supp_terms_days int NOT NULL DEFAULT 30;
ALTER TABLE company ADD COLUMN IF NOT EXISTS costing_method text NOT NULL DEFAULT 'weighted_average';

-- Security: failed sign-in limit, and sessions that end when a password changes
CREATE TABLE IF NOT EXISTS login_attempt (
  id bigserial PRIMARY KEY, username text NOT NULL, ip text, ok boolean NOT NULL, at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_attempt_user_at ON login_attempt (username, at);
CREATE INDEX IF NOT EXISTS login_attempt_ip_at ON login_attempt (ip, at);
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS token_version int NOT NULL DEFAULT 0;      -- no longer used (see user_session)

-- Sign-ins: one row per open session, holding only a keyed hash of the cookie. Deleting the row ends the session.
CREATE TABLE IF NOT EXISTS user_session (
  id text PRIMARY KEY, user_id int NOT NULL REFERENCES app_user ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS user_session_user ON user_session (user_id);
ALTER TABLE user_session ADD COLUMN IF NOT EXISTS confirmed_until timestamptz;     -- password and code given again recently

-- Temporary passwords: valid until password_expires, and only to choose a new one
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS must_change boolean NOT NULL DEFAULT false;
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS password_expires timestamptz;

-- Browsers that have signed in to a login before: they keep their own count of wrong passwords (hash of a cookie)
CREATE TABLE IF NOT EXISTS known_device (
  id text NOT NULL, user_id int NOT NULL REFERENCES app_user ON DELETE CASCADE, last_used timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (id, user_id)
);
ALTER TABLE login_attempt ADD COLUMN IF NOT EXISTS device text NOT NULL DEFAULT '';

-- Resets, restores and backups. Never wiped, never in a backup, so a reset can't erase the record that it happened
CREATE TABLE IF NOT EXISTS system_log (
  id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), username text, ip text, action text NOT NULL, detail jsonb NOT NULL DEFAULT '{}'
);
-- Requests per person or address in the current time window (main.py, limit)
CREATE TABLE IF NOT EXISTS rate_limit (key text PRIMARY KEY, started timestamptz NOT NULL, n int NOT NULL);
-- Which migrations.sql was applied last (migrate.py)
CREATE TABLE IF NOT EXISTS schema_version (hash text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now());

-- Two-step sign-in (mfa.py): the app's secret itself is never stored, only the random part it is worked out from
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS mfa_on boolean NOT NULL DEFAULT false;
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS mfa_nonce text;
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS mfa_key text;                         -- which MSB_SECRET it was set up under
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS mfa_last_step bigint NOT NULL DEFAULT 0;
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS mfa_recovery text[] NOT NULL DEFAULT '{}';
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS mfa_waived boolean NOT NULL DEFAULT false;     -- an owner who chose to go without it (Settings, Security)

-- Audit packs: period reports the owner can annotate and adjust before issuing them (every figure edit is kept with its reason)
CREATE TABLE IF NOT EXISTS audit_pack (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company,
  title text NOT NULL, date_from date NOT NULL, date_to date NOT NULL, compare boolean NOT NULL DEFAULT true,
  prepared_by text, approved_by text, cover_note text,
  edits jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','final')),
  snapshot jsonb, created_by int REFERENCES app_user, created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(), finalized_by int REFERENCES app_user, finalized_at timestamptz
);
CREATE INDEX IF NOT EXISTS audit_pack_company ON audit_pack(company_id);

-- Product categories: each company keeps its own list; items pick one (item.item_group holds the name)
CREATE TABLE IF NOT EXISTS item_category (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, name text NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS item_category_name ON item_category (company_id, upper(name));
INSERT INTO item_category (company_id, name)
  SELECT DISTINCT ON (company_id, upper(trim(item_group))) company_id, trim(item_group) FROM item
  WHERE coalesce(trim(item_group), '') <> '' ORDER BY company_id, upper(trim(item_group)), trim(item_group)
  ON CONFLICT DO NOTHING;

-- Stock locations: the places a company keeps goods (warehouse, shop, van). Every stock movement happens at one of them.
-- Cost stays one average per item for the whole company, so moving goods between places never changes what they cost.
CREATE TABLE IF NOT EXISTS stock_location (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company, name text NOT NULL,
  is_default boolean NOT NULL DEFAULT false,         -- used when nobody chooses: always exactly one per company
  is_till boolean NOT NULL DEFAULT false,            -- offered first when a till counter is opened
  active boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX IF NOT EXISTS stock_location_name ON stock_location (company_id, upper(name));
CREATE UNIQUE INDEX IF NOT EXISTS stock_location_default ON stock_location (company_id) WHERE is_default;
CREATE UNIQUE INDEX IF NOT EXISTS stock_location_till ON stock_location (company_id) WHERE is_till;
ALTER TABLE document ADD COLUMN IF NOT EXISTS location_id int REFERENCES stock_location;      -- where the goods go out or come in
ALTER TABLE document ADD COLUMN IF NOT EXISTS to_location_id int REFERENCES stock_location;   -- ST: where they are moved to
ALTER TABLE stock_move ADD COLUMN IF NOT EXISTS location_id int REFERENCES stock_location;
ALTER TABLE pos_shift ADD COLUMN IF NOT EXISTS location_id int REFERENCES stock_location;     -- the stock this counter sells from
CREATE INDEX IF NOT EXISTS stock_move_location ON stock_move (location_id, item_id);
-- everything recorded before there were locations belongs to "Main" (also done by engine.ensure_locations after a restore)
INSERT INTO stock_location (company_id, name, is_default) SELECT id, 'Main', true FROM company ON CONFLICT DO NOTHING;
UPDATE stock_move m SET location_id = l.id FROM stock_location l WHERE m.location_id IS NULL AND l.company_id = m.company_id AND l.is_default;
UPDATE document d SET location_id = m.location_id FROM stock_move m WHERE d.location_id IS NULL AND m.document_id = d.id;

-- Print templates: the company's letterhead, and how each report, document and till receipt looks on paper (appearance only, never figures)
CREATE TABLE IF NOT EXISTS letterhead (
  company_id int PRIMARY KEY REFERENCES company,
  logo text,                                 -- a small PNG or JPEG as a data: address
  options jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS print_template (
  id serial PRIMARY KEY, company_id int NOT NULL REFERENCES company,
  kind text NOT NULL, name text NOT NULL, is_default boolean NOT NULL DEFAULT false,
  design jsonb NOT NULL,
  updated_by int REFERENCES app_user, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS print_template_name ON print_template (company_id, kind, lower(name));
CREATE UNIQUE INDEX IF NOT EXISTS print_template_default ON print_template (company_id, kind) WHERE is_default;
-- a final audit pack also keeps the company details and logo it was issued with
ALTER TABLE audit_pack ADD COLUMN IF NOT EXISTS company_info jsonb;

-- One owner per company. company.owner_id is that owner; app_user.owner_id is the owner a staff login works for (empty for owners
-- themselves). People only ever reach the companies of their own owner. Runs once: before this, every login saw every company.
DO $$
DECLARE boss int;
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='company' AND column_name='owner_id') THEN RETURN; END IF;
  ALTER TABLE app_user ADD COLUMN owner_id int REFERENCES app_user;
  ALTER TABLE company ADD COLUMN owner_id int REFERENCES app_user;
  SELECT id INTO boss FROM app_user WHERE role='admin' ORDER BY active DESC, id LIMIT 1;
  IF EXISTS (SELECT 1 FROM company) THEN       -- further owners of the same companies carry on as bookkeepers
    DELETE FROM user_session WHERE user_id IN (SELECT id FROM app_user WHERE role='admin' AND id<>boss);
    UPDATE app_user SET role='bookkeeper', mfa_waived=false WHERE role='admin' AND id<>boss;
  END IF;
  UPDATE company SET owner_id=boss;
  UPDATE app_user SET owner_id=boss WHERE role<>'admin';
END $$;
CREATE INDEX IF NOT EXISTS app_user_owner ON app_user (owner_id);
