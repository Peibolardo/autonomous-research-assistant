"""Add persistent MCP server settings."""

import sqlalchemy as sa

from alembic import op

revision = "c3e17ab4d920"
down_revision = "321e8b0cdbe3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the credential and availability settings table."""
    op.create_table(
        "mcp_server_settings",
        sa.Column("server_name", sa.String(100), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("encrypted_token", sa.Text(), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False,
        ),
    )


def downgrade() -> None:
    """Remove persisted MCP settings."""
    op.drop_table("mcp_server_settings")
