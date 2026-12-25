"""us exchanges

US1 (docs/plans/US1.md, decision 0021): the US instance's exchanges in the `exchange`
enum. Postgres cannot drop enum values, so the downgrade leaves them (the type itself
goes with the first migration's downgrade).

Revision ID: a1c9e2b7d4f0
Revises: efb58f22d0e4
Create Date: 2026-12-25 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1c9e2b7d4f0"
down_revision: str | Sequence[str] | None = "efb58f22d0e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

US_EXCHANGES = ("NYSE", "NASDAQ", "NYSE American", "NYSE Arca", "Cboe BZX", "US")


def upgrade() -> None:
    """Upgrade schema."""
    for value in US_EXCHANGES:
        op.execute(f"ALTER TYPE exchange ADD VALUE IF NOT EXISTS '{value}'")


def downgrade() -> None:
    """Downgrade schema: enum values cannot be removed; they are left in place."""
