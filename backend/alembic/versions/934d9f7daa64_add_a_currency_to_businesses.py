"""add a currency to businesses

Revision ID: 934d9f7daa64
Revises: 16d1deff82e9
Create Date: 2026-12-07 23:16:05.120823

The currency a business's amounts are shown in. New businesses default to
CAD; existing ones are backfilled from the most common currency of their
active accounts (ties alphabetically), else CAD. Display and defaults only:
nothing stored is converted.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '934d9f7daa64'
down_revision: Union[str, Sequence[str], None] = '16d1deff82e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Edited by hand: autogenerate found the column only. The backfill and the
# CHECK (which autogenerate doesn't detect on an existing table) were added.
# updated_at is left alone on purpose: the backfill isn't a user edit.
BACKFILL = """
UPDATE businesses AS b
SET currency = ranked.currency
FROM (
    SELECT business_id,
           currency,
           row_number() OVER (
               PARTITION BY business_id
               ORDER BY count(*) DESC, currency
           ) AS rank
    FROM (
        SELECT business_id, upper(currency) AS currency
        FROM financial_accounts
        WHERE inactive_since IS NULL
          AND currency IS NOT NULL
          AND upper(currency) ~ '^[A-Z]{3}$'
    ) AS active
    GROUP BY business_id, currency
) AS ranked
WHERE ranked.business_id = b.id
  AND ranked.rank = 1
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('businesses', sa.Column('currency', sa.Text(), server_default='CAD', nullable=False))
    op.execute(BACKFILL)
    op.create_check_constraint(op.f('businesses_currency_check'), 'businesses', "currency ~ '^[A-Z]{3}$'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('businesses_currency_check'), 'businesses', type_='check')
    op.drop_column('businesses', 'currency')
