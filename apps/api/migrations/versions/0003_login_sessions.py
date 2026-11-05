"""login: sessions table, and the brief's role names (brief §13.1, §14)

Written by hand, then checked with `alembic check`:
- sessions: one row per logged-in browser, with the SHA-256 of its session
  token and of its CSRF token. Deleting a user deletes their sessions.
- users.role: 'user' becomes 'planner' (планировчик), the default too. Any
  existing 'user' rows are renamed before the new CHECK applies.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-05 12:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('sessions',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('csrf_token_hash', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_sessions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sessions')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_sessions_token_hash'))
    )

    op.drop_constraint(op.f('ck_users_role_known'), 'users', type_='check')
    op.execute("UPDATE users SET role = 'planner' WHERE role = 'user'")
    op.alter_column('users', 'role', server_default='planner')
    op.create_check_constraint(op.f('ck_users_role_known'), 'users', "role IN ('planner', 'admin')")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_users_role_known'), 'users', type_='check')
    op.execute("UPDATE users SET role = 'user' WHERE role = 'planner'")
    op.alter_column('users', 'role', server_default='user')
    op.create_check_constraint(op.f('ck_users_role_known'), 'users', "role IN ('user', 'admin')")
    op.drop_table('sessions')
