"""Add room_styles

Saved looks for living rooms, family rooms, dining rooms, bedrooms, offices and
bathrooms (furniture colours, wall paint, photo models of the key pieces) that any
house's rooms can be drawn in.

Revision ID: e8b4c1f7a3d9
Revises: d2f6b9a4c8e1
Create Date: 2026-11-13 09:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'e8b4c1f7a3d9'
down_revision: Union[str, None] = 'd2f6b9a4c8e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'room_styles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('room_type', sa.String(length=20), nullable=False),
        sa.Column('style', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_index(op.f('ix_room_styles_id'), 'room_styles', ['id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_room_styles_id'), table_name='room_styles')
    op.drop_table('room_styles')
