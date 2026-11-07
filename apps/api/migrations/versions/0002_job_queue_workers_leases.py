"""job queue: workers and leases (brief §12.2–12.3, issue #16)

Generated with alembic revision --autogenerate, then reviewed:
- jobs.worker_id becomes a UUID foreign key to the new workers table. The
  cast needs USING, which autogenerate leaves out. No job has been claimed
  before this migration, so the column is empty.
- jobs.lease_token is replaced by lease_token_hash: only the SHA-256 of the
  token is kept, never the token itself. Nothing is copied over.
- attempt_id is unique: one claim, one attempt.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-05 10:18:09.744727
"""

from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('workers',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('name', sa.String(length=64), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('engine_version', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workers')),
    sa.UniqueConstraint('name', name=op.f('uq_workers_name')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_workers_token_hash'))
    )
    op.drop_column('jobs', 'lease_token')
    op.add_column('jobs', sa.Column('lease_token_hash', sa.String(length=64), nullable=True))
    op.add_column('jobs', sa.Column('error_message', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('jobs', sa.Column('heartbeat_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('jobs', sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True))
    op.alter_column('jobs', 'worker_id',
               existing_type=sa.TEXT(),
               type_=sa.Uuid(),
               existing_nullable=True,
               postgresql_using='worker_id::uuid')
    op.create_foreign_key(op.f('fk_jobs_worker_id_workers'), 'jobs', 'workers', ['worker_id'], ['id'])
    op.create_unique_constraint(op.f('uq_jobs_attempt_id'), 'jobs', ['attempt_id'])


def downgrade() -> None:
    op.drop_constraint(op.f('uq_jobs_attempt_id'), 'jobs', type_='unique')
    op.drop_constraint(op.f('fk_jobs_worker_id_workers'), 'jobs', type_='foreignkey')
    op.alter_column('jobs', 'worker_id',
               existing_type=sa.Uuid(),
               type_=sa.TEXT(),
               existing_nullable=True)
    op.drop_column('jobs', 'finished_at')
    op.drop_column('jobs', 'heartbeat_at')
    op.drop_column('jobs', 'claimed_at')
    op.drop_column('jobs', 'error_message')
    op.drop_column('jobs', 'lease_token_hash')
    op.add_column('jobs', sa.Column('lease_token', sa.TEXT(), autoincrement=False, nullable=True))
    op.drop_table('workers')
