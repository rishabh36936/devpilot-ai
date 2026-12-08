"""llm_usage.trace_id: attribute every LLM call to an agent run

Revision ID: 0003
Revises: 0002
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("llm_usage", sa.Column("trace_id", sa.String(length=64), nullable=False, server_default=""))
    op.create_index(op.f("ix_llm_usage_trace_id"), "llm_usage", ["trace_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_llm_usage_trace_id"), table_name="llm_usage")
    op.drop_column("llm_usage", "trace_id")
