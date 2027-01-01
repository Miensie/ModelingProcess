"""Fiches de matériaux des organisations (le catalogue public est un fichier de sim-core).

Les versions sont immuables (ni UPDATE ni DELETE) : une étude cite « org-<id>@<version> » et sa
valeur est recalculée depuis cette version. Retirer une fiche la masque, sans rien effacer.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"

UPGRADE = """
CREATE TABLE materials (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);
CREATE INDEX ON materials (organization_id);

CREATE TABLE material_versions (
  id uuid PRIMARY KEY,
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  material_id uuid NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
  number integer NOT NULL CHECK (number >= 1),
  sheet jsonb NOT NULL,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (material_id, number)
);
CREATE INDEX ON material_versions (organization_id);

ALTER TABLE materials ENABLE ROW LEVEL SECURITY;
CREATE POLICY material_tenant ON materials
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());
ALTER TABLE material_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY material_version_tenant ON material_versions
  USING (organization_id = app_org_id()) WITH CHECK (organization_id = app_org_id());
GRANT SELECT, INSERT, UPDATE ON materials TO industria_app;
GRANT SELECT, INSERT ON material_versions TO industria_app;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE material_versions, materials")
