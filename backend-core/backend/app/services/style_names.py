"""Matching the style names people and the AI use against the saved room styles."""

from __future__ import annotations

import re
from typing import Any

from .vr_plants import name_key


def find_style(styles: list[dict], name: Any) -> dict | None:
    """The saved style a name calls for.

    Args:
        styles: Style dicts, each with a ``name``.
        name: What the plan or the request calls it ("farmhouse", "Farmhouse kitchen").

    Returns:
        The style whose name matches exactly (case and spacing ignored), else the one
        with the longest name contained in ``name`` or containing it, else None.
    """
    key = name_key(name)
    if not key or not styles:
        return None
    exact = next((s for s in styles if name_key(s["name"]) == key), None)
    if exact:
        return exact

    def contains(outer: str, inner: str) -> bool:
        """Whether ``inner`` occurs in ``outer`` as whole words."""
        return bool(inner) and re.search(rf"\b{re.escape(inner)}\b", outer) is not None

    return max(
        (s for s in styles if contains(key, name_key(s["name"])) or contains(name_key(s["name"]), key)),
        key=lambda s: len(name_key(s["name"])),
        default=None,
    )
