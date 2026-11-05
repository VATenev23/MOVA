"""regions.config: what the API needs to plan runs for a region

Written by hand, then checked with `alembic check`. Filled by
`python -m mova_api.regions add <folder>`: the closure and its SUMO edges,
simulation settings, the SHA-256 of the input files (network, trips,
catalog, street geometry) and the intervention catalog itself.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-05 18:00:00
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('regions', sa.Column('config', postgresql.JSONB(astext_type=sa.Text()),
                                       server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column('regions', 'config')
