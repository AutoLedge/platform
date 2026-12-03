"""add the invoice list index

Revision ID: 9a94e758a797
Revises: 72a21067a858
Create Date: 2026-12-03 12:32:21.493235

The invoice list reads one business's invoices ordered by issue_date desc,
id desc, and pages with a (issue_date, id) keyset: this index serves both.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '9a94e758a797'
down_revision: Union[str, Sequence[str], None] = '72a21067a858'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index('invoices_business_issue_date_idx', 'invoices', ['business_id', 'issue_date', 'id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('invoices_business_issue_date_idx', table_name='invoices')
