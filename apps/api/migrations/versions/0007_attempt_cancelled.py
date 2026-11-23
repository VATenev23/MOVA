"""job_attempts.outcome may be 'cancelled' (POST /api/experiments/{id}/cancel)

Written by hand, then checked with `alembic check`. A running attempt whose
experiment is cancelled ends as 'cancelled', not 'failed': nothing went wrong
with it, someone stopped it.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-23 11:00:00
"""

from alembic import op


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f('ck_job_attempts_outcome_known'), 'job_attempts', type_='check')
    op.create_check_constraint(op.f('ck_job_attempts_outcome_known'), 'job_attempts',
                               "outcome IN ('running', 'succeeded', 'failed', 'lease_expired', 'cancelled')")


def downgrade() -> None:
    op.execute("UPDATE job_attempts SET outcome = 'failed', error_code = 'cancelled' WHERE outcome = 'cancelled'")
    op.drop_constraint(op.f('ck_job_attempts_outcome_known'), 'job_attempts', type_='check')
    op.create_check_constraint(op.f('ck_job_attempts_outcome_known'), 'job_attempts',
                               "outcome IN ('running', 'succeeded', 'failed', 'lease_expired')")
