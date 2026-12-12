"""Per-user knowledge-base documents, user-connected MCP servers, usage fallback/rate-limit flags

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kb_documents",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("owner_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False, server_default="upload"),
        sa.Column("source_url", sa.String(length=1000), nullable=False, server_default=""),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
        sa.Column("chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=False, server_default=""),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "name", name="uq_kb_documents_owner_name"),
    )
    op.create_index(op.f("ix_kb_documents_owner_id"), "kb_documents", ["owner_id"], unique=False)

    op.create_table(
        "mcp_servers",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("owner_id", sa.String(length=32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "url", name="uq_mcp_servers_owner_url"),
    )
    op.create_index(op.f("ix_mcp_servers_owner_id"), "mcp_servers", ["owner_id"], unique=False)

    op.add_column("llm_usage", sa.Column("provider", sa.String(length=40), nullable=False, server_default="openrouter"))
    op.add_column("llm_usage", sa.Column("fallback", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("llm_usage", sa.Column("rate_limited", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("llm_usage", "rate_limited")
    op.drop_column("llm_usage", "fallback")
    op.drop_column("llm_usage", "provider")
    op.drop_index(op.f("ix_mcp_servers_owner_id"), table_name="mcp_servers")
    op.drop_table("mcp_servers")
    op.drop_index(op.f("ix_kb_documents_owner_id"), table_name="kb_documents")
    op.drop_table("kb_documents")
