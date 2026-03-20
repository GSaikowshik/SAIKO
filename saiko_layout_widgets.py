from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from saiko_widget import SaikoWidget


@dataclass(slots=True)
class LayoutBoundary:
    x: int
    y: int
    width: int
    height: int
    children: list[LayoutBoundary] = field(default_factory=list)


class Container(SaikoWidget):
    def __init__(
        self,
        child: SaikoWidget | None = None,
        *,
        width: int | None = None,
        height: int | None = None,
        background_color: str | None = None,
        padding: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            width=width,
            height=height,
            background_color=background_color,
            **kwargs,
        )
        self.padding = max(0, padding)
        if child is not None:
            self.add_child(child)

    def render(self) -> dict[str, Any]:
        return {
            "type": "Container",
            "width": self.width,
            "height": self.height,
            "background_color": self.background_color,
            "children": [child.render() for child in self.children],
        }

    def calculate_layout(self, x: int, y: int, width: int, height: int) -> LayoutBoundary:
        own_width = self.width if self.width is not None else width
        own_height = self.height if self.height is not None else height

        boundary = LayoutBoundary(x=x, y=y, width=own_width, height=own_height)

        if not self.children:
            return boundary

        inner_x = x + self.padding
        inner_y = y + self.padding
        inner_width = max(0, own_width - (self.padding * 2))
        inner_height = max(0, own_height - (self.padding * 2))

        first_child = self.children[0]
        child_layout = _calculate_child_layout(first_child, inner_x, inner_y, inner_width, inner_height)
        boundary.children.append(child_layout)
        return boundary


class Column(SaikoWidget):
    def __init__(
        self,
        children: list[SaikoWidget] | None = None,
        *,
        width: int | None = None,
        height: int | None = None,
        background_color: str | None = None,
        gap: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            width=width,
            height=height,
            background_color=background_color,
            **kwargs,
        )
        self.gap = max(0, gap)
        if children:
            self.children.extend(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": "Column",
            "width": self.width,
            "height": self.height,
            "background_color": self.background_color,
            "children": [child.render() for child in self.children],
        }

    def calculate_layout(self, x: int, y: int, width: int, height: int) -> LayoutBoundary:
        own_width = self.width if self.width is not None else width
        own_height = self.height if self.height is not None else height

        boundary = LayoutBoundary(x=x, y=y, width=own_width, height=own_height)

        if not self.children:
            return boundary

        gap_total = self.gap * max(0, len(self.children) - 1)
        available_height = max(0, own_height - gap_total)

        total_flex = sum(int(child.props.get("flex", 1)) for child in self.children)
        total_flex = total_flex if total_flex > 0 else len(self.children)

        cursor_y = y
        remaining_height = available_height
        remaining_flex = total_flex

        for index, child in enumerate(self.children):
            child_flex = max(1, int(child.props.get("flex", 1)))

            if index == len(self.children) - 1:
                child_height = remaining_height
            else:
                child_height = (remaining_height * child_flex) // remaining_flex

            child_layout = _calculate_child_layout(child, x, cursor_y, own_width, child_height)
            boundary.children.append(child_layout)

            cursor_y += child_height + self.gap
            remaining_height -= child_height
            remaining_flex -= child_flex

        return boundary


class Row(SaikoWidget):
    def __init__(
        self,
        children: list[SaikoWidget] | None = None,
        *,
        width: int | None = None,
        height: int | None = None,
        background_color: str | None = None,
        gap: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            width=width,
            height=height,
            background_color=background_color,
            **kwargs,
        )
        self.gap = max(0, gap)
        if children:
            self.children.extend(children)

    def render(self) -> dict[str, Any]:
        return {
            "type": "Row",
            "width": self.width,
            "height": self.height,
            "background_color": self.background_color,
            "children": [child.render() for child in self.children],
        }

    def calculate_layout(self, x: int, y: int, width: int, height: int) -> LayoutBoundary:
        own_width = self.width if self.width is not None else width
        own_height = self.height if self.height is not None else height

        boundary = LayoutBoundary(x=x, y=y, width=own_width, height=own_height)

        if not self.children:
            return boundary

        gap_total = self.gap * max(0, len(self.children) - 1)
        available_width = max(0, own_width - gap_total)

        total_flex = sum(int(child.props.get("flex", 1)) for child in self.children)
        total_flex = total_flex if total_flex > 0 else len(self.children)

        cursor_x = x
        remaining_width = available_width
        remaining_flex = total_flex

        for index, child in enumerate(self.children):
            child_flex = max(1, int(child.props.get("flex", 1)))

            if index == len(self.children) - 1:
                child_width = remaining_width
            else:
                child_width = (remaining_width * child_flex) // remaining_flex

            child_layout = _calculate_child_layout(child, cursor_x, y, child_width, own_height)
            boundary.children.append(child_layout)

            cursor_x += child_width + self.gap
            remaining_width -= child_width
            remaining_flex -= child_flex

        return boundary


class Spacer(SaikoWidget):
    def __init__(self, *, flex: int = 1) -> None:
        super().__init__(flex=max(1, flex))

    def render(self) -> dict[str, Any]:
        return {"type": "Spacer", "flex": self.props.get("flex", 1)}

    def calculate_layout(self, x: int, y: int, width: int, height: int) -> LayoutBoundary:
        return LayoutBoundary(x=x, y=y, width=width, height=height)


def _calculate_child_layout(child: SaikoWidget, x: int, y: int, width: int, height: int) -> LayoutBoundary:
    if hasattr(child, "calculate_layout"):
        result = child.calculate_layout(x, y, width, height)
        if isinstance(result, LayoutBoundary):
            return result

    fallback_width = child.width if child.width is not None else width
    fallback_height = child.height if child.height is not None else height
    return LayoutBoundary(x=x, y=y, width=fallback_width, height=fallback_height)
