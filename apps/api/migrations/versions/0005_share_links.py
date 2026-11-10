"""share_links: read-only links to one finished experiment (brief §10.5, §13.1)

Like sessions and worker tokens, only the SHA-256 of the link's random token
is stored, so a database dump can't be turned into working links. A link
can expire and can be revoked.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-08 12:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'share_links',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('experiment_id', sa.Uuid(), nullable=False),
        sa.Column('created_by', sa.Uuid(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['experiment_id'], ['experiments.id'], ondelete='CASCADE',
                                name=op.f('fk_share_links_experiment_id_experiments')),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'],
                                name=op.f('fk_share_links_created_by_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_share_links')),
        sa.UniqueConstraint('token_hash', name=op.f('uq_share_links_token_hash')),
    )


def downgrade() -> None:
    op.drop_table('share_links')
