"""Crédits de calcul (tranche 1.11, F15) : 1 crédit = 1 vCPU-heure.

``organizations.credits_granted`` : total attribué. ``simulation_runs.credits`` : réservation
(plafond du run) tant qu'il n'est pas terminé, puis consommation réelle. Solde = attribué - somme
des runs : il se déduit toujours des runs, rien à resynchroniser.

Le rôle applicatif ne peut pas modifier ``credits_granted``. Attribution à la main, avec le rôle
propriétaire : SELECT grant_credits('<organisation>', 100, 'motif') ; elle est journalisée.

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"

REAP = """
CREATE OR REPLACE FUNCTION reap_stale_runs(p_older_than interval) RETURNS integer
  LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
    WITH reaped AS (
      UPDATE simulation_runs SET status = 'failed', finished_at = now(), {extra}
             error = 'Le worker s''est arrêté pendant le calcul. Relancez le run.'
       WHERE status = 'running' AND started_at < now() - p_older_than
      RETURNING 1)
    SELECT count(*)::integer FROM reaped $$;
"""

UPGRADE = """
ALTER TABLE organizations ADD COLUMN credits_granted numeric(14, 6) NOT NULL DEFAULT 5
  CHECK (credits_granted >= 0);
ALTER TABLE simulation_runs ADD COLUMN credits numeric(14, 6) NOT NULL DEFAULT 0
  CHECK (credits >= 0);
REVOKE INSERT, UPDATE ON organizations FROM industria_app;
GRANT INSERT (id, name, created_at), UPDATE (name) ON organizations TO industria_app;

CREATE FUNCTION grant_credits(p_org uuid, p_amount numeric, p_reason text) RETURNS numeric
  LANGUAGE plpgsql VOLATILE SET search_path = public, pg_temp
  AS $$
  DECLARE total numeric;
  BEGIN
    UPDATE organizations SET credits_granted = credits_granted + p_amount
     WHERE id = p_org RETURNING credits_granted INTO total;
    IF total IS NULL THEN RAISE EXCEPTION 'organisation inconnue : %', p_org; END IF;
    INSERT INTO audit_events (id, organization_id, action, target_type, target_id, metadata)
    VALUES (gen_random_uuid(), p_org, 'credits.granted', 'organization', p_org::text,
            jsonb_build_object('amount', p_amount, 'reason', p_reason, 'total', total));
    RETURN total;
  END $$;
REVOKE ALL ON FUNCTION grant_credits(uuid, numeric, text) FROM PUBLIC;
"""

DOWNGRADE = """
DROP FUNCTION grant_credits(uuid, numeric, text);
GRANT INSERT, UPDATE ON organizations TO industria_app;
ALTER TABLE simulation_runs DROP COLUMN credits;
ALTER TABLE organizations DROP COLUMN credits_granted;
"""


def upgrade() -> None:
    op.execute(UPGRADE)
    op.execute(REAP.format(extra="credits = 0,"))


def downgrade() -> None:
    op.execute(REAP.format(extra=""))
    op.execute(DOWNGRADE)
