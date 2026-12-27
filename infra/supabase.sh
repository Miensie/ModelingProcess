#!/bin/sh
# Prépare la base Supabase : rôles, tables, contrôles. À lancer une fois, dans WSL :
#   sh wsl-run.sh sh infra/supabase.sh
# Les mots de passe sont créés ici et écrits seulement dans .env.production (jamais commité).
set -eu
umask 077
out=.env.production
[ ! -e "$out" ] || { echo "$out existe déjà : rien n'est fait." >&2; exit 1; }

echo "Supabase > Connect > Session pooler : coller l'hôte et l'utilisateur."
printf "Hôte (aws-….pooler.supabase.com) : "; read -r host
printf "Utilisateur (postgres.xxxxxxxx) : "; read -r user
printf "Mot de passe de la base (invisible) : "; stty -echo; read -r PGPASSWORD; stty echo; echo
case "$user" in postgres.?*) ref=${user#postgres.} ;; *) echo "Utilisateur inattendu." >&2; exit 1 ;; esac
export PGPASSWORD PGSSLMODE="${PGSSLMODE:-require}"
port=${PGPORT:-5432}

OWNER_PW=$(openssl rand -hex 24) APP_PW=$(openssl rand -hex 24)
export OWNER_PW APP_PW
psql -X -v ON_ERROR_STOP=1 -h "$host" -p "$port" -U "$user" -d postgres -f infra/supabase-roles.sql

base="$host:$port/postgres?sslmode=$PGSSLMODE"
# Écrit dès que les rôles existent : un échec plus bas ne perd pas les mots de passe.
cat > "$out" <<EOF
DATABASE_URL=postgresql+psycopg://industria_app.$ref:$APP_PW@$base
DATABASE_ADMIN_URL=postgresql+psycopg://industria_owner.$ref:$OWNER_PW@$base
PROXY_SECRET=$(openssl rand -hex 32)
EOF
DATABASE_ADMIN_URL=$(sed -n 's/^DATABASE_ADMIN_URL=//p' "$out") \
  uv run --no-sync alembic -c apps/api/alembic.ini upgrade head

# Option « automatic RLS » de Supabase : elle bloquerait les tables sans politique (users, sessions).
blocked=$(psql -XAt -h "$host" -p "$port" -U "$user" -d postgres -c "
  SELECT string_agg(relname, ', ') FROM pg_class c
   WHERE relnamespace = 'public'::regnamespace AND relkind = 'r' AND relrowsecurity
     AND NOT EXISTS (SELECT 1 FROM pg_policy WHERE polrelid = c.oid)")
[ -z "$blocked" ] || { echo "RLS activé sans politique sur : $blocked" >&2; exit 1; }
echo "Base prête. Valeurs à copier dans Render et Cloudflare : $out"
