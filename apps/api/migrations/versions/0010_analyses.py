"""Analyses (plans d'expériences, sensibilité, incertitudes, optimisation…) portées par un scénario.

Colonne nulle : scénario ordinaire. Ajout sans réécriture de table ; l'ancienne version de l'API
l'ignore.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.execute("ALTER TABLE scenarios ADD COLUMN analysis jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE scenarios DROP COLUMN analysis")
