-- Owner, 2027-01-02: EduSync follows its own money. Each reminder of an unpaid invoice is written once, with the people it reached.
CREATE TABLE IF NOT EXISTS saas_invoice_reminders (
  invoice_id uuid NOT NULL REFERENCES saas_invoices(id) ON DELETE CASCADE,
  step varchar(12) NOT NULL CHECK (step IN ('ISSUED','SOON','DUE','LATE_3','LATE_7','LATE_15','LATE_30')),
  people integer NOT NULL DEFAULT 0 CHECK (people >= 0),
  sent_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (invoice_id, step)
);
REVOKE ALL ON saas_invoice_reminders FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='edusync_platform') THEN
    GRANT SELECT,INSERT ON saas_invoice_reminders TO edusync_platform;
  END IF;
END $$;
