from __future__ import annotations

import json
from typing import Any

from saiko_widget import SaikoWidget


def serialize_widget_tree(root: SaikoWidget, *, indent: int | None = None) -> str:
    """
    Serialize a nested SaikoWidget tree into a JSON string for native rendering.

    The payload is intentionally generic so custom widgets (Text, Button, etc.)
    can be serialized without extra adapters.
    """
    payload = _widget_to_payload(root)
    return json.dumps(payload, indent=indent)


def _widget_to_payload(widget: SaikoWidget) -> dict[str, Any]:
    style = {
        "width": widget.width,
        "height": widget.height,
        "background_color": widget.background_color,
    }

    dynamic_props = dict(widget.props)
    dynamic_attrs = _extract_widget_attributes(widget)

    return {
        "type": widget.__class__.__name__,
        "style": style,
        "props": dynamic_props,
        "attributes": dynamic_attrs,
        "children": [_widget_to_payload(child) for child in widget.children],
    }


def _extract_widget_attributes(widget: SaikoWidget) -> dict[str, Any]:
    excluded = {"children", "props", "width", "height", "background_color"}
    attributes: dict[str, Any] = {}

    for key, value in vars(widget).items():
        if key in excluded or key.startswith("_"):
            continue
        if callable(value):
            continue
        if _is_json_serializable(value):
            attributes[key] = value
        else:
            attributes[key] = str(value)

    return attributes


def _is_json_serializable(value: Any) -> bool:
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return False
    return True


if __name__ == "__main__":
    from saiko_layout_widgets import Column

    class Text(SaikoWidget):
        def __init__(self, value: str, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.value = value

        def render(self) -> Any:
            return {"type": "Text", "value": self.value}

    class Button(SaikoWidget):
        def __init__(self, label: str, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.label = label

        def render(self) -> Any:
            return {"type": "Button", "label": self.label}

    tree = Column(
        children=[
            Text("Hello SAIKO", width=120),
            Button("Tap Me", background_color="#2E8B57"),
        ],
        width=300,
        gap=8,
    )

    print(serialize_widget_tree(tree, indent=2))
