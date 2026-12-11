"""add discrepancy resolutions and invoice write-offs

Revision ID: b7e2c4d91a3f
Revises: 934d9f7daa64
Create Date: 2026-12-11 07:20:10.000000

Members' decisions about discrepancies (the audit trail) and the amount of an
invoice settled without a bank payment. reconciliation_status is generated,
so it is dropped and added again to count the written-off amount. RLS is
enabled on the new table by the ensure_rls event trigger.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7e2c4d91a3f'
down_revision: Union[str, Sequence[str], None] = '934d9f7daa64'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATUS = (
    "CASE WHEN amount_matched + amount_written_off = 0 THEN 'unmatched' "
    "WHEN amount_matched + amount_written_off < total THEN 'partial' "
    "ELSE 'matched' END"
)
OLD_STATUS = (
    "CASE WHEN amount_matched = 0 THEN 'unmatched' "
    "WHEN amount_matched < total THEN 'partial' ELSE 'matched' END"
)


def _status(expression: str) -> None:
    op.drop_column('invoices', 'reconciliation_status')
    op.add_column('invoices', sa.Column('reconciliation_status', sa.Text(), sa.Computed(expression, persisted=True), nullable=False))


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('invoices', sa.Column('amount_written_off', sa.Numeric(precision=19, scale=4), server_default=sa.text('0'), nullable=False))
    op.create_check_constraint(op.f('invoices_amount_written_off_range_check'), 'invoices', 'amount_written_off >= 0 AND amount_matched + amount_written_off <= total')
    _status(STATUS)
    op.create_table('discrepancy_resolutions',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('business_id', sa.Uuid(), nullable=False),
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('action', sa.Enum('write_off', 'credit', 'not_duplicate', 'paid_outside', 'expected', 'dismiss', name='resolutionaction', native_enum=False, length=20), nullable=False),
    sa.Column('amount', sa.Numeric(precision=19, scale=4), nullable=False),
    sa.Column('currency', sa.Text(), nullable=True),
    sa.Column('invoice_id', sa.Uuid(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('resolved_by', sa.Uuid(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("action in ('write_off', 'credit', 'not_duplicate', 'paid_outside', 'expected', 'dismiss')", name=op.f('discrepancy_resolutions_action_check')),
    sa.CheckConstraint('amount >= 0', name=op.f('discrepancy_resolutions_amount_not_negative_check')),
    sa.CheckConstraint("action NOT IN ('write_off', 'paid_outside') OR invoice_id IS NOT NULL", name=op.f('discrepancy_resolutions_write_off_invoice_check')),
    sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], name=op.f('discrepancy_resolutions_business_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['invoice_id', 'business_id'], ['invoices.id', 'invoices.business_id'], name='discrepancy_resolutions_invoice_id_business_id_fkey', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['resolved_by'], ['profiles.id'], name=op.f('discrepancy_resolutions_resolved_by_fkey'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('discrepancy_resolutions_pkey')),
    sa.UniqueConstraint('business_id', 'key', name='discrepancy_resolutions_business_id_key_key')
    )
    op.create_index('discrepancy_resolutions_invoice_id_idx', 'discrepancy_resolutions', ['invoice_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('discrepancy_resolutions_invoice_id_idx', table_name='discrepancy_resolutions')
    op.drop_table('discrepancy_resolutions')
    _status(OLD_STATUS)
    op.drop_constraint(op.f('invoices_amount_written_off_range_check'), 'invoices', type_='check')
    op.drop_column('invoices', 'amount_written_off')
