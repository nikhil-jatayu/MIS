"""Record the recipient's explanation on a delay alert."""

import sqlalchemy as sa
from alembic import op

revision = "85d217fa306b"
down_revision = "f1a2b3c4d5e6"


def upgrade() -> None:
    op.add_column("alerts", sa.Column("reply", sa.Text(), nullable=True))
    op.add_column("alerts", sa.Column("reply_author", sa.Text(), nullable=True))
    op.add_column("alerts", sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("alerts", "replied_at")
    op.drop_column("alerts", "reply_author")
    op.drop_column("alerts", "reply")
