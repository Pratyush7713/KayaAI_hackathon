CREATE EXTENSION IF NOT EXISTS citext;
-- KayaAI relational model (PostgreSQL 15+).
--
-- STATUS: target schema, not yet wired in. Today the API persists agent runs,
-- uploads and approvals as JSONL in storage/, and the web app keeps operational
-- records (projects, RFQs, POs, deliveries) in browser localStorage, labelled as
-- demo data. These tables mirror those record types one-to-one
-- (web/src/lib/demo/seed.ts, procureai/schemas/*) so the swap is a storage change,
-- not a model change.
--
--   psql "$DATABASE_URL" -f db/schema.sql

CREATE TYPE user_role AS ENUM ('admin','procurement_manager','project_manager','technical_reviewer','vendor','pending');
CREATE TYPE stage     AS ENUM ('requirement','discovery','prequalification','rfq_sent','quotations','analysis','approval','purchase_order','delivery');
CREATE TYPE rfq_status AS ENUM ('draft','pending_approval','sent','viewed','quotation_received','closed','cancelled');
CREATE TYPE po_status  AS ENUM ('draft','pending_approval','approved','issued','cancelled');

CREATE TABLE organizations (
  id          text PRIMARY KEY,
  name        text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Vendor master. Facts about a vendor carry their source; unverified facts stay flagged.
CREATE TABLE vendors (
  id                text PRIMARY KEY,                 -- e.g. VEN-ALPHA
  name              text NOT NULL,
  role              text,                             -- manufacturer | distributor | dealer | unknown (never assumed 'authorized')
  location          text,
  categories        text[] NOT NULL DEFAULT '{}',
  website           text,
  source            text NOT NULL,                    -- where the record came from
  verified          boolean NOT NULL DEFAULT false,
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id            text PRIMARY KEY,
  org_id        text REFERENCES organizations(id),
  vendor_id     text REFERENCES vendors(id),          -- set only for vendor users; scopes everything they see
  name          text NOT NULL,
  email         citext UNIQUE NOT NULL,
  password_hash text,                                 -- null when SSO (OIDC/SAML) is used
  role          user_role NOT NULL DEFAULT 'pending',
  status        text NOT NULL DEFAULT 'pending_approval' CHECK (status IN ('active','pending_approval','disabled')),
  title         text,
  phone         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK ((role = 'vendor') = (vendor_id IS NOT NULL))
);

CREATE TABLE products (
  id             text PRIMARY KEY,
  vendor_id      text NOT NULL REFERENCES vendors(id),
  model          text NOT NULL,
  manufacturer   text,
  category       text,
  specifications jsonb NOT NULL DEFAULT '{}',         -- {param: {value, unit, evidence}}
  datasheet_ref  text
);

CREATE TABLE documents (
  id           text PRIMARY KEY,
  file_name    text NOT NULL,
  stored_as    text NOT NULL,
  file_type    text NOT NULL,
  size_bytes   bigint NOT NULL,
  pages        int,
  status       text NOT NULL CHECK (status IN ('parsed','failed')),
  error        text,
  vendor_id    text REFERENCES vendors(id),
  uploaded_by  text REFERENCES users(id),
  uploaded_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE projects (
  id          text PRIMARY KEY,
  org_id      text REFERENCES organizations(id),
  name        text NOT NULL,
  location    text,
  manager_id  text REFERENCES users(id),
  start_date  date,
  end_date    date,
  budget      numeric(16,2),
  status      text NOT NULL CHECK (status IN ('Planning','Active','On Hold','Completed')),
  description text
);

CREATE TABLE procurement_requests (
  id                text PRIMARY KEY,
  project_id        text NOT NULL REFERENCES projects(id),
  product           text NOT NULL,
  category          text,
  quantity          numeric NOT NULL CHECK (quantity > 0),
  unit              text NOT NULL,
  budget            numeric(16,2),
  required_by       date,
  delivery_location text,
  certifications    text[] NOT NULL DEFAULT '{}',
  instructions      text,
  stage             stage NOT NULL DEFAULT 'requirement',
  created_by        text REFERENCES users(id),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

-- One row per technical parameter; evidence points at the source page.
CREATE TABLE requirement_specs (
  request_id   text NOT NULL REFERENCES procurement_requests(id) ON DELETE CASCADE,
  parameter    text NOT NULL,
  value        text NOT NULL,
  unit         text,
  rule         text NOT NULL CHECK (rule IN ('exact','min','max','tolerance','cert','compatibility')),
  document_id  text REFERENCES documents(id),
  page         int,
  excerpt      text,
  confirmed_by text REFERENCES users(id),             -- a human confirms extracted values
  PRIMARY KEY (request_id, parameter)
);

CREATE TABLE request_documents (
  request_id  text REFERENCES procurement_requests(id) ON DELETE CASCADE,
  document_id text REFERENCES documents(id),
  PRIMARY KEY (request_id, document_id)
);

CREATE TABLE rfqs (
  id                    text PRIMARY KEY,
  request_id            text NOT NULL REFERENCES procurement_requests(id),
  project_id            text NOT NULL REFERENCES projects(id),
  product               text NOT NULL,
  quantity              numeric NOT NULL,
  unit                  text NOT NULL,
  specs                 jsonb NOT NULL,
  delivery_requirements text,
  deadline              timestamptz NOT NULL,
  payment_terms         text,
  warranty              text,
  conditions            text,
  status                rfq_status NOT NULL DEFAULT 'draft',
  created_by            text REFERENCES users(id),
  approved_by           text REFERENCES users(id),   -- distribution needs an approver
  sent_at               timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rfq_vendors (
  rfq_id       text REFERENCES rfqs(id) ON DELETE CASCADE,
  vendor_id    text REFERENCES vendors(id),
  status       text NOT NULL CHECK (status IN ('not_sent','sent','viewed','responded','declined')),
  responded_at timestamptz,
  PRIMARY KEY (rfq_id, vendor_id)
);

-- Quotations are append-only: a revision supersedes, never overwrites.
CREATE TABLE quotations (
  id                    text PRIMARY KEY,
  rfq_id                text NOT NULL REFERENCES rfqs(id),
  vendor_id             text NOT NULL REFERENCES vendors(id),
  revision              int NOT NULL,
  product_model         text NOT NULL,
  manufacturer          text,
  unit_price            numeric(16,2) NOT NULL,
  quantity              numeric NOT NULL,
  tax_rate_pct          numeric(5,2) NOT NULL,
  transportation        numeric(16,2),                -- NULL = not quoted (unknown), 0 = included
  installation          numeric(16,2),
  installation_included boolean NOT NULL DEFAULT false,
  delivery_days         int NOT NULL,
  payment_terms         text NOT NULL,
  warranty_months       int NOT NULL,
  exclusions            text[] NOT NULL DEFAULT '{}',
  conditions            text[] NOT NULL DEFAULT '{}',
  datasheet_document_id text REFERENCES documents(id),
  status                text NOT NULL CHECK (status IN ('submitted','revision_requested','superseded')),
  clarification_request text,
  submitted_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (rfq_id, vendor_id, revision)
);

-- Every specialist call, with its full structured output (AgentRunResult envelope).
CREATE TABLE agent_runs (
  run_id         text PRIMARY KEY,
  agent          text NOT NULL,
  request_id     text REFERENCES procurement_requests(id),
  model          text NOT NULL,
  confidence     numeric(4,3),
  needs_review   boolean NOT NULL,
  latency_ms     int,
  input          jsonb NOT NULL,
  output         jsonb NOT NULL,                       -- includes evidence + missing_information
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE approvals (
  id            text PRIMARY KEY,
  type          text NOT NULL,                         -- vendor_selection | technical_signoff | rfq_distribution | purchase_order
  subject_id    text NOT NULL,
  project_id    text REFERENCES projects(id),
  decision      text NOT NULL CHECK (decision IN ('pending','approved','rejected','clarification','alternate','rerun')),
  decided_by    text REFERENCES users(id),
  comment       text,
  agent_run_ids text[] NOT NULL DEFAULT '{}',          -- the evidence the decision was made on
  requested_at  timestamptz NOT NULL DEFAULT now(),
  decided_at    timestamptz
);

CREATE TABLE purchase_orders (
  id                text PRIMARY KEY,
  project_id        text NOT NULL REFERENCES projects(id),
  request_id        text NOT NULL REFERENCES procurement_requests(id),
  rfq_id            text NOT NULL REFERENCES rfqs(id),
  quotation_id      text NOT NULL REFERENCES quotations(id),
  vendor_id         text NOT NULL REFERENCES vendors(id),
  product           text NOT NULL,
  model             text,
  quantity          numeric NOT NULL,
  unit              text NOT NULL,
  unit_price        numeric(16,2) NOT NULL,
  tax_rate_pct      numeric(5,2) NOT NULL,
  freight           numeric(16,2) NOT NULL DEFAULT 0,
  payment_terms     text,
  warranty          text,
  delivery_location text,
  expected_delivery date,
  status            po_status NOT NULL DEFAULT 'draft',
  created_by        text REFERENCES users(id),
  approved_by       text REFERENCES users(id),
  approved_at       timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (status NOT IN ('approved','issued') OR approved_by IS NOT NULL)   -- never issued without a human approver
);

CREATE TABLE deliveries (
  id          text PRIMARY KEY,
  po_id       text NOT NULL REFERENCES purchase_orders(id),
  project_id  text NOT NULL REFERENCES projects(id),
  vendor_id   text NOT NULL REFERENCES vendors(id),
  qty_ordered numeric NOT NULL,
  qty_received numeric NOT NULL DEFAULT 0,
  qty_damaged  numeric NOT NULL DEFAULT 0
);

CREATE TABLE delivery_events (
  delivery_id text REFERENCES deliveries(id) ON DELETE CASCADE,
  key         text NOT NULL CHECK (key IN ('order_confirmed','manufacturing','dispatch','in_transit','arrived','inspected')),
  planned     date,
  actual      date,
  note        text,
  PRIMARY KEY (delivery_id, key)
);

CREATE TABLE notifications (
  id        text PRIMARY KEY,
  user_id   text REFERENCES users(id),
  vendor_id text REFERENCES vendors(id),
  title     text NOT NULL,
  body      text,
  href      text,
  read      boolean NOT NULL DEFAULT false,
  at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE audit_log (
  id         bigserial PRIMARY KEY,
  actor_id   text REFERENCES users(id),
  action     text NOT NULL,
  entity     text NOT NULL,
  entity_id  text NOT NULL,
  detail     jsonb,
  at         timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX ON procurement_requests (project_id, stage);
CREATE INDEX ON quotations (rfq_id, vendor_id);
CREATE INDEX ON agent_runs (request_id, agent);
CREATE INDEX ON approvals (subject_id);
CREATE INDEX ON purchase_orders (project_id, status);
