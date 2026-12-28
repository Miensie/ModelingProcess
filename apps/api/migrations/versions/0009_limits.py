"""Limites contre les abus : inscriptions, réinitialisations, organisations créées par compte.

Les compteurs lisent le journal d'audit, en ajout seul : l'application ne peut pas les remettre à
zéro. RLS lui cache les lignes des autres organisations, d'où ces deux fonctions étroites.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"

UPGRADE = """
-- Vrai et une ligne de journal si la demande est permise ; faux sans rien écrire sinon, pour
-- qu'une demande refusée ne prolonge pas le blocage. Le verrou évite les dépassements simultanés.
CREATE FUNCTION register_attempt(p_action text, p_subject citext, p_ip inet, p_since timestamptz,
                                 p_max_subject integer, p_max_ip integer) RETURNS boolean
  LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
  DECLARE blocked boolean;
  BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(p_action));
    SELECT count(*) FILTER (WHERE subject = p_subject) >= p_max_subject
        OR count(*) FILTER (WHERE ip = p_ip) >= p_max_ip
      INTO blocked FROM audit_events
     WHERE action = p_action AND occurred_at >= p_since AND (subject = p_subject OR ip = p_ip);
    IF blocked THEN RETURN false; END IF;
    INSERT INTO audit_events (id, action, subject, ip)
    VALUES (gen_random_uuid(), p_action, p_subject, p_ip);
    RETURN true;
  END $$;

CREATE FUNCTION organizations_created(p_user uuid) RETURNS integer
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
  AS $$ SELECT count(*)::integer FROM audit_events
         WHERE actor_user_id = p_user AND action IN ('auth.signup', 'organization.created') $$;
CREATE INDEX ON audit_events (actor_user_id, action);

REVOKE ALL ON FUNCTION organizations_created(uuid),
  register_attempt(text, citext, inet, timestamptz, integer, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION organizations_created(uuid),
  register_attempt(text, citext, inet, timestamptz, integer, integer) TO industria_app;
"""

DOWNGRADE = """
DROP FUNCTION organizations_created(uuid),
  register_attempt(text, citext, inet, timestamptz, integer, integer);
DROP INDEX audit_events_actor_user_id_action_idx;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
