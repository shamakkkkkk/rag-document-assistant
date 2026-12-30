"""Private libraries for the public demo, duplicate detection"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("workspace", sa.String(64), nullable=False, server_default="default"))
    op.create_index("ix_documents_workspace", "documents", ["workspace"])
    op.add_column("documents", sa.Column("content_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "content_hash")
    op.drop_index("ix_documents_workspace", "documents")
    op.drop_column("documents", "workspace")
