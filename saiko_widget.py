from __future__ import annotations

from typing import Any


class SaikoWidget:
    def __init__(
        self,
        *,
        width: int | None = None,
        height: int | None = None,
        background_color: str | None = None,
        **kwargs: Any,
    ) -> None:
        self.width = width
        self.height = height
        self.background_color = background_color
        self.props: dict[str, Any] = kwargs
        self.children: list[SaikoWidget] = []

    def add_child(self, child: SaikoWidget) -> None:
        self.children.append(child)

    def render(self) -> Any:
        raise NotImplementedError("Subclasses must implement render().")
