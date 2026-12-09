"""Merge kitchen_styles into room_styles

Kitchens are styled like every other room: each kitchen style becomes a room style of
type "kitchen", the older style forms (a ``models`` map, ``stove_model_id`` /
``fridge_model_id``) become ``items``, and a floor plan's kitchen pieces that named a
style give it to the room through ``furniture["styles"]``.

Revision ID: f1a8c3e5b7d9
Revises: e8b4c1f7a3d9
Create Date: 2026-12-09 12:00:00.000000

"""
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f1a8c3e5b7d9'
down_revision: Union[str, None] = 'e8b4c1f7a3d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KITCHEN_FIELDS = ("cabinet", "door", "uppers", "handle", "crown", "top", "fleck", "backsplash", "backsplash_color")
APPLIANCES = {"stove_model_id": "stove", "fridge_model_id": "refrigerator"}

room_styles = sa.table(
    "room_styles",
    sa.column("id", sa.Integer), sa.column("name", sa.String), sa.column("room_type", sa.String),
    sa.column("style", sa.JSON),
)
kitchen_styles = sa.table(
    "kitchen_styles",
    sa.column("id", sa.Integer), sa.column("name", sa.String), sa.column("style", sa.JSON),
)
floor_plans = sa.table("floor_plans", sa.column("id", sa.Integer), sa.column("furniture", sa.JSON))


def _items_from_models(models: Any) -> list[dict]:
    """Style items from the older ``{piece type: model id}`` form."""
    if not isinstance(models, dict):
        return []
    return [{"type": str(t), "model_id": m, "count": 1} for t, m in models.items() if m]


def _room_style(style: Any) -> dict:
    """A room style's JSON with ``items`` in place of the older ``models`` map."""
    style = dict(style or {})
    if "items" not in style:
        style["items"] = _items_from_models(style.get("models"))
    style.pop("models", None)
    return style


def _kitchen_style(style: Any) -> dict:
    """A kitchen style's JSON as a kitchen-type room style."""
    style = dict(style or {})
    out = {k: style.get(k) for k in KITCHEN_FIELDS}
    out["crown"] = bool(out["crown"])
    items = [dict(i) for i in style.get("items") or [] if isinstance(i, dict)]
    have = {i.get("type") for i in items}
    for key, kind in APPLIANCES.items():
        if style.get(key) and kind not in have:
            items.append({"type": kind, "model_id": style[key], "count": 1})
    out["items"] = items
    return out


def _lift_piece_styles(furniture: Any) -> dict | None:
    """``furniture`` with each room's piece ``style`` moved to ``styles[room]``, or None
    when nothing changes."""
    if not isinstance(furniture, dict) or not isinstance(furniture.get("rooms"), dict):
        return None
    changed = False
    styles = dict(furniture.get("styles") or {})
    rooms = {}
    for room, items in furniture["rooms"].items():
        kept = []
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and item.get("style"):
                styles.setdefault(room, item["style"])
                item = {k: v for k, v in item.items() if k != "style"}
                changed = True
            kept.append(item)
        rooms[room] = kept
    if not changed:
        return None
    return {**furniture, "rooms": rooms, "styles": styles}


def upgrade() -> None:
    bind = op.get_bind()
    for row in bind.execute(sa.select(room_styles.c.id, room_styles.c.style)).fetchall():
        bind.execute(room_styles.update().where(room_styles.c.id == row.id).values(style=_room_style(row.style)))
    taken = {name.strip().lower() for (name,) in bind.execute(sa.select(room_styles.c.name)).fetchall()}
    for row in bind.execute(sa.select(kitchen_styles.c.name, kitchen_styles.c.style)).fetchall():
        name = row.name if row.name.strip().lower() not in taken else f"{row.name} kitchen"
        taken.add(name.strip().lower())
        bind.execute(room_styles.insert().values(name=name, room_type="kitchen", style=_kitchen_style(row.style)))
    for row in bind.execute(sa.select(floor_plans.c.id, floor_plans.c.furniture)).fetchall():
        lifted = _lift_piece_styles(row.furniture)
        if lifted is not None:
            bind.execute(floor_plans.update().where(floor_plans.c.id == row.id).values(furniture=lifted))
    op.drop_index(op.f('ix_kitchen_styles_id'), table_name='kitchen_styles')
    op.drop_table('kitchen_styles')


def downgrade() -> None:
    op.create_table(
        'kitchen_styles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('style', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_index(op.f('ix_kitchen_styles_id'), 'kitchen_styles', ['id'], unique=False)
    bind = op.get_bind()
    rows = bind.execute(sa.select(room_styles.c.id, room_styles.c.name, room_styles.c.style)
                        .where(room_styles.c.room_type == "kitchen")).fetchall()
    for row in rows:
        style = dict(row.style or {})
        out = {k: style.get(k) for k in KITCHEN_FIELDS}
        out["items"] = style.get("items") or []
        bind.execute(kitchen_styles.insert().values(name=row.name, style=out))
        bind.execute(room_styles.delete().where(room_styles.c.id == row.id))
