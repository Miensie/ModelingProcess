-- Rôles de production sur Supabase. Lancé par infra/supabase.sh avec le rôle « postgres » du projet.
-- Mêmes rôles que infra/init-roles.sql ; ici « postgres » n'est pas superutilisateur et la base existe.
\getenv owner_pw OWNER_PW
\getenv app_pw APP_PW
BEGIN;
CREATE ROLE industria_owner LOGIN PASSWORD :'owner_pw' NOCREATEROLE NOCREATEDB NOBYPASSRLS;
CREATE ROLE industria_app LOGIN PASSWORD :'app_pw' NOCREATEROLE NOCREATEDB NOBYPASSRLS;
CREATE EXTENSION IF NOT EXISTS citext SCHEMA public;
-- L'API REST automatique de Supabase (rôles anon et authenticated) n'a aucun accès au schéma.
REVOKE ALL ON SCHEMA public FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE, CREATE ON SCHEMA public TO industria_owner WITH GRANT OPTION;
DO $$ BEGIN
  IF has_schema_privilege('anon', 'public', 'USAGE') THEN
    RAISE EXCEPTION 'Le rôle anon garde l''accès au schéma public : arrêt.';
  END IF;
END $$;
COMMIT;
