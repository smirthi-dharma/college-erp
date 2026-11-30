from django.db import migrations

CREATE = """
CREATE FUNCTION fees_ledgerentry_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'fees_ledgerentry is append-only (% blocked)', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER fees_ledgerentry_no_update_delete
    BEFORE UPDATE OR DELETE ON fees_ledgerentry
    FOR EACH ROW EXECUTE FUNCTION fees_ledgerentry_append_only();

CREATE TRIGGER fees_ledgerentry_no_truncate
    BEFORE TRUNCATE ON fees_ledgerentry
    FOR EACH STATEMENT EXECUTE FUNCTION fees_ledgerentry_append_only();
"""

DROP = """
DROP TRIGGER IF EXISTS fees_ledgerentry_no_truncate ON fees_ledgerentry;
DROP TRIGGER IF EXISTS fees_ledgerentry_no_update_delete ON fees_ledgerentry;
DROP FUNCTION IF EXISTS fees_ledgerentry_append_only();
"""


class Migration(migrations.Migration):
    """The database itself refuses to change or remove ledger rows: a correction is always a new, reversing row."""

    dependencies = [('fees', '0001_initial')]
    operations = [migrations.RunSQL(CREATE, DROP)]
