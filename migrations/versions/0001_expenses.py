"""Adopt the legacy expenses schema or create it for a fresh database."""

import sqlalchemy as sa
from alembic import op
from alembic.util import CommandError

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    columns = [
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("net_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("vat_rate", sa.Numeric(5, 4), nullable=False),
        sa.Column("vat_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("gross_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("created_at", sa.DateTime),
        sa.Column("category_detail", sa.String(100)),
        sa.Column("vat_known", sa.Boolean, nullable=False, server_default=sa.text("1")),
    ]
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("expenses"):
        actual = {col["name"]: str(col["type"]) for col in inspector.get_columns("expenses")}
        expected = {col.name: str(col.type) for col in columns}
        if actual != expected or inspector.get_pk_constraint("expenses")["constrained_columns"] != ["id"]:
            raise CommandError("Unexpected legacy expenses schema. Review before migration.")
    else:
        op.create_table("expenses", *columns)
    if "ix_expenses_id" not in {idx["name"] for idx in inspector.get_indexes("expenses")}:
        op.create_index("ix_expenses_id", "expenses", ["id"])


def downgrade():
    # The table may predate Alembic. Never drop the expense ledger.
    pass
