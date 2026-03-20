import pygame
from copy import deepcopy
import json
import os
import time
import re
import importlib
import threading
import queue
import math

try:
    import psutil  # type: ignore
except Exception:
    psutil = None

from saiko_ui import State


THEMES = {
    "light": {
        "background": (244, 247, 250),
        "text": (34, 41, 51),
        "button": (229, 236, 242),
        "accent": (36, 112, 199),
    },
    "dark": {
        "background": (8, 12, 28),
        "text": (124, 243, 255),
        "button": (18, 28, 44),
        "accent": (255, 47, 187),
    },
}

SAFE_MARGIN = 20
SAFE_TOP_MARGIN = 40


THEME_KEY_ALIASES = {
    "button_color": "button",
    "text_color": "text",
    "background_color": "background",
    "accent_color": "accent",
}


COMPONENT_REGISTRY = {
    "StyledButton": {
        "type": "Button",
        "id": "{{id}}",
        "text": "{{text}}",
        "on_click": "{{action}}",
        "style": {
            "width": 160,
            "height": 44,
            "background_color_type": "button",
            "border_color_type": "accent",
            "text_color_type": "text",
            "border_radius": 10,
            "text_align": "center",
        },
        "children": [],
    },
    "StyledTextInput": {
        "type": "TextInput",
        "id": "{{id}}",
        "text": "{{text}}",
        "style": {
            "width": 200,
            "height": 40,
            "background_color_type": "background",
            "text_color_type": "text",
            "focus_border_color_type": "accent",
            "blur_border_color_type": "text",
        },
        "children": [],
    },
    "MobileJoystick": {
        "type": "VirtualJoystick",
        "id": "{{id}}",
        "style": {
            "size": 140,
            "base_color_type": "button",
            "ring_color_type": "text",
            "knob_color_type": "accent",
        },
        "children": [],
    },
}


def _deep_merge_dict(base, overlay):
    merged = deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge_dict(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _load_external_templates():
    templates_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "components", "templates.json")
    if not os.path.exists(templates_path):
        return {}

    try:
        with open(templates_path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        return payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


EXTERNAL_COMPONENT_TEMPLATES = _load_external_templates()


INITIAL_UI = {
    "type": "Column",
    "style": {"x": 80, "y": 80},
    "children": [
        {"type": "Text", "text": "Welcome to SAIKO Pro", "style": {}, "children": []},
        {
            "type": "Image",
            "id": "brand_logo",
            "src": "logo.png",
            "style": {"width": 120, "height": 120, "border_radius": 8},
            "children": [],
        },
        {
            "type": "Text",
            "text": "Counter Value: {{counter}}",
            "style": {"text_color_type": "text"},
            "children": [],
        },
        {
            "type": "Row",
            "style": {},
            "children": [
                {
                    "type": "StyledButton",
                    "id": "increment_btn",
                    "text": "Increment",
                    "action": "increment_counter",
                    "style": {"border_radius": 14, "width": 180, "height": 50},
                },
                {
                    "type": "StyledButton",
                    "id": "decrement_btn",
                    "text": "Decrement",
                    "action": "decrement_counter",
                },
                {
                    "type": "StyledButton",
                    "id": "reset_btn",
                    "text": "Reset",
                    "action": "reset_counter",
                },
                {
                    "type": "StyledButton",
                    "id": "toggle_theme_btn",
                    "text": "Toggle Theme",
                    "action": "toggle_theme",
                },
            ],
        },
        {
            "type": "StyledTextInput",
            "id": "main_input",
            "text": "{{input_text}}",
        },
    ],
}


EMPTY_PROJECT_UI = {
    "type": "Column",
    "style": {},
    "children": [
        {
            "type": "Button",
            "id": "start_design_btn",
            "text": "Start Designing",
            "on_click": "start_designing",
            "style": {
                "width": 220,
                "height": 56,
                "background_color_type": "button",
                "border_color_type": "accent",
                "text_color_type": "text",
                "border_radius": 10,
            },
            "children": [],
        }
    ],
}


def _replace_placeholders(value, replacements):
    if isinstance(value, str):
        out = value
        for key, replacement in replacements.items():
            out = out.replace("{{" + key + "}}", str(replacement))
        return out

    if isinstance(value, dict):
        return {k: _replace_placeholders(v, replacements) for k, v in value.items()}

    if isinstance(value, list):
        return [_replace_placeholders(item, replacements) for item in value]

    return value


def expand_component_templates(node):
    if isinstance(node, dict):
        node_type = node.get("type")
        if node_type in COMPONENT_REGISTRY or node_type in EXTERNAL_COMPONENT_TEMPLATES:
            internal_template = COMPONENT_REGISTRY.get(node_type, {})
            external_template = EXTERNAL_COMPONENT_TEMPLATES.get(node_type, {})
            template = _deep_merge_dict(internal_template, external_template)
            replacements = {
                "id": node.get("id", ""),
                "text": node.get("text", ""),
                "action": node.get("action", ""),
            }
            expanded = _replace_placeholders(template, replacements)
            if isinstance(node.get("style"), dict):
                expanded_style = expanded.setdefault("style", {})
                expanded_style.update(node.get("style", {}))
            for passthrough_key in ("plugin_hook", "on_click", "action", "src"):
                if passthrough_key in node:
                    expanded[passthrough_key] = node[passthrough_key]
            return expand_component_templates(expanded)

        expanded_node = {}
        for key, value in node.items():
            if key == "children" and isinstance(value, list):
                expanded_node[key] = [expand_component_templates(child) for child in value]
            else:
                expanded_node[key] = expand_component_templates(value)
        return expanded_node

    if isinstance(node, list):
        return [expand_component_templates(item) for item in node]

    return node


class SaikoRenderer:
    def __init__(self, screen, asset_base_dir=""):
        self.screen = screen
        self.font = pygame.font.SysFont(None, 28)
        self.clickable_areas = []
        self.spacing = 10
        self.base_spacing = 10
        self.base_font_size = 28
        self.scale_x = 1.0
        self.scale_y = 1.0
        self.scale_factor = 1.0
        self.font_multiplier = 1.0
        self.asset_base_dir = asset_base_dir
        self.image_cache = {}
        self.scaled_image_cache = {}

    def set_scale(self, scale_x, scale_y):
        self.scale_x = max(0.001, float(scale_x))
        self.scale_y = max(0.001, float(scale_y))
        width = max(1, int(self.screen.get_width()))
        self.scale_factor = max(0.45, min(2.5, width / 1920.0))
        self.spacing = max(6, int(round(self.base_spacing * self.scale_factor)))
        self.font = pygame.font.SysFont(
            None,
            max(12, int(round(self.base_font_size * self.scale_factor * self.font_multiplier))),
        )

    def set_font_multiplier(self, multiplier):
        self.font_multiplier = max(0.7, min(2.0, float(multiplier)))
        self.font = pygame.font.SysFont(
            None,
            max(12, int(round(self.base_font_size * self.scale_factor * self.font_multiplier))),
        )

    def _scale_fixed(self, value, minimum=1):
        return max(minimum, int(round(float(value) * self.scale_factor)))

    def _scale_x(self, value):
        return int(round(float(value) * self.scale_x))

    def _scale_y(self, value):
        return int(round(float(value) * self.scale_y))

    def _unscale_x(self, value):
        return float(value) / self.scale_x

    def _unscale_y(self, value):
        return float(value) / self.scale_y

    def _resolve_axis_value(self, value, axis, fallback):
        if isinstance(value, str):
            raw = value.strip()
            if raw.endswith("%"):
                try:
                    ratio = float(raw[:-1]) / 100.0
                except ValueError:
                    return int(fallback)
                reference = self.screen.get_width() if axis in ("x", "w") else self.screen.get_height()
                pixel_value = int(round(reference * ratio))
                if axis in ("x", "w"):
                    return int(round(self._unscale_x(pixel_value)))
                return int(round(self._unscale_y(pixel_value)))
            try:
                return int(float(raw))
            except ValueError:
                return int(fallback)

        if isinstance(value, (int, float)):
            return int(round(value))

        return int(fallback)

    def _anchor_offset_pixels(self, anchor, width_px, height_px):
        mapping = {
            "top-left": (0, 0),
            "top": (-width_px // 2, 0),
            "top-right": (-width_px, 0),
            "left": (0, -height_px // 2),
            "center": (-width_px // 2, -height_px // 2),
            "right": (-width_px, -height_px // 2),
            "bottom-left": (0, -height_px),
            "bottom": (-width_px // 2, -height_px),
            "bottom-right": (-width_px, -height_px),
        }
        return mapping.get(str(anchor or "top-left").lower(), (0, 0))

    def _is_percent_string(self, value):
        return isinstance(value, str) and value.strip().endswith("%")

    def _apply_safe_margin_for_percent(self, draw_x, draw_y, draw_width, draw_height, style):
        if not isinstance(style, dict):
            return draw_x, draw_y

        if self._is_percent_string(style.get("x")):
            min_x = SAFE_MARGIN
            max_x = max(min_x, self.screen.get_width() - SAFE_MARGIN - draw_width)
            draw_x = max(min_x, min(draw_x, max_x))

        if self._is_percent_string(style.get("y")):
            min_y = SAFE_TOP_MARGIN
            max_y = max(min_y, self.screen.get_height() - SAFE_MARGIN - draw_height)
            draw_y = max(min_y, min(draw_y, max_y))

        return draw_x, draw_y

    def _draw_dashed_rect(self, rect, color, width=1, dash_length=6, gap_length=4):
        # Draw dashes along all four edges of rect.
        x, y, w, h = rect

        def draw_dashed_line(start_pos, end_pos):
            x1, y1 = start_pos
            x2, y2 = end_pos
            is_horizontal = y1 == y2
            total = abs((x2 - x1) if is_horizontal else (y2 - y1))
            step = dash_length + gap_length
            direction = 1 if (x2 - x1 >= 0 and y2 - y1 >= 0) else -1

            for offset in range(0, total + 1, step):
                dash_end = min(offset + dash_length, total)
                if is_horizontal:
                    sx = x1 + direction * offset
                    ex = x1 + direction * dash_end
                    pygame.draw.line(self.screen, color, (sx, y1), (ex, y1), width)
                else:
                    sy = y1 + direction * offset
                    ey = y1 + direction * dash_end
                    pygame.draw.line(self.screen, color, (x1, sy), (x1, ey), width)

        draw_dashed_line((x, y), (x + w, y))
        draw_dashed_line((x, y + h), (x + w, y + h))
        draw_dashed_line((x, y), (x, y + h))
        draw_dashed_line((x + w, y), (x + w, y + h))

    def _resolve_theme_color(self, theme, color_key, fallback):
        if color_key is None:
            return fallback

        canonical_key = THEME_KEY_ALIASES.get(color_key, color_key)
        return theme.get(canonical_key, fallback)

    def _brighten_color(self, color, factor=1.1):
        return tuple(min(255, int(channel * factor)) for channel in color)

    def _resolve_node_scale(self, style, node_id, scale_states):
        base_scale = float(style.get("scale", 1.0))
        anim_scale = 1.0
        if scale_states and node_id:
            state = scale_states.get(str(node_id), {})
            anim_scale = float(state.get("current_scale", 1.0))
        return max(0.1, base_scale * anim_scale)

    def _resolve_text_template(self, text, data_context):
        if not isinstance(text, str):
            return str(text)
        if "{{" not in text or "}}" not in text:
            return text

        class _SafeDict(dict):
            def __missing__(self, key):
                return "{" + key + "}"

        converted = re.sub(r"\{\{\s*([^{}]+?)\s*\}\}", r"{\1}", text)
        return converted.format_map(_SafeDict(data_context or {}))

    def _resolve_asset_path(self, src):
        if os.path.isabs(src):
            return src
        return os.path.join(self.asset_base_dir, src)

    def _get_scaled_image(self, src, width, height):
        if not src:
            return None

        resolved_src = self._resolve_asset_path(str(src))
        if resolved_src not in self.image_cache:
            if not os.path.exists(resolved_src):
                return None
            loaded = pygame.image.load(resolved_src)
            self.image_cache[resolved_src] = loaded.convert_alpha() if loaded.get_alpha() is not None else loaded.convert()

        key = (resolved_src, int(width), int(height))
        if key not in self.scaled_image_cache:
            base_image = self.image_cache[resolved_src]
            self.scaled_image_cache[key] = pygame.transform.smoothscale(base_image, (int(width), int(height)))

        return self.scaled_image_cache[key]

    def render_tree(
        self,
        node,
        x,
        y,
        focused_id=None,
        current_theme="light",
        edit_mode=False,
        hovered_id=None,
        selected_id=None,
        data_context=None,
        scale_states=None,
        clear_clickables=True,
    ):
        if clear_clickables:
            self.clickable_areas.clear()

        theme = THEMES.get(current_theme, THEMES["light"])

        node_type = node.get("type")
        style = node.get("style", {})
        children = node.get("children", [])

        if node_type == "Column":
            current_y = y
            max_width = 0

            for child in children:
                child_style = child.get("style", {})
                detached = "x" in child_style and "y" in child_style
                child_x = self._resolve_axis_value(child_style.get("x", x), "x", x) if detached else x
                child_y = self._resolve_axis_value(child_style.get("y", current_y), "y", current_y) if detached else current_y

                child_width, child_height = self.render_tree(
                    child,
                    child_x,
                    child_y,
                    focused_id=focused_id,
                    current_theme=current_theme,
                    edit_mode=edit_mode,
                    hovered_id=hovered_id,
                    selected_id=selected_id,
                    data_context=data_context,
                    scale_states=scale_states,
                    clear_clickables=False,
                )

                if not detached:
                    current_y += child_height + self.spacing
                max_width = max(max_width, child_width)

            if children:
                current_y -= self.spacing

            return max_width, max(0, current_y - y)

        if node_type == "Row":
            current_x = x
            total_width = 0
            max_height = 0

            for index, child in enumerate(children):
                child_style = child.get("style", {})
                detached = "x" in child_style and "y" in child_style
                child_x = self._resolve_axis_value(child_style.get("x", current_x), "x", current_x) if detached else current_x
                child_y = self._resolve_axis_value(child_style.get("y", y), "y", y) if detached else y

                child_width, child_height = self.render_tree(
                    child,
                    child_x,
                    child_y,
                    focused_id=focused_id,
                    current_theme=current_theme,
                    edit_mode=edit_mode,
                    hovered_id=hovered_id,
                    selected_id=selected_id,
                    data_context=data_context,
                    scale_states=scale_states,
                    clear_clickables=False,
                )

                if not detached:
                    current_x += child_width
                    total_width += child_width
                max_height = max(max_height, child_height)

                if not detached and index < len(children) - 1:
                    current_x += self.spacing
                    total_width += self.spacing

            return total_width, max_height

        if node_type == "Text":
            value = self._resolve_text_template(str(node.get("text", "")), data_context)
            text_color = self._resolve_theme_color(
                theme,
                style.get("text_color_type", style.get("color_type", "text")),
                (0, 0, 0),
            )
            node_scale = self._resolve_node_scale(style, node.get("id"), scale_states)
            font_size = int(style.get("font_size", 28))
            draw_font_size = max(12, int(round(font_size * self.scale_factor * self.font_multiplier * node_scale)))
            text_font = pygame.font.SysFont(None, draw_font_size)
            text_surface = text_font.render(value, True, text_color)
            draw_x = self._scale_x(x)
            draw_y = self._scale_y(y)
            anchor_dx, anchor_dy = self._anchor_offset_pixels(
                style.get("anchor", "top-left"),
                text_surface.get_width(),
                text_surface.get_height(),
            )
            draw_x += anchor_dx
            draw_y += anchor_dy
            draw_x, draw_y = self._apply_safe_margin_for_percent(
                draw_x,
                draw_y,
                text_surface.get_width(),
                text_surface.get_height(),
                style,
            )
            self.screen.blit(text_surface, (draw_x, draw_y))
            return int(round(self._unscale_x(text_surface.get_width()))), int(
                round(self._unscale_y(text_surface.get_height()))
            )

        if node_type == "Container":
            width = self._resolve_axis_value(style.get("width", 120), "w", 120)
            height = self._resolve_axis_value(style.get("height", 40), "h", 40)
            border_radius = self._scale_fixed(style.get("border_radius", 0), minimum=0)
            draw_x = self._scale_x(x)
            draw_y = self._scale_y(y)
            draw_width = max(1, self._scale_x(width))
            draw_height = max(1, self._scale_y(height))
            node_scale = self._resolve_node_scale(style, node.get("id"), scale_states)
            scaled_width = max(1, int(round(draw_width * node_scale)))
            scaled_height = max(1, int(round(draw_height * node_scale)))
            draw_x += (draw_width - scaled_width) // 2
            draw_y += (draw_height - scaled_height) // 2
            draw_width = scaled_width
            draw_height = scaled_height
            anchor_dx, anchor_dy = self._anchor_offset_pixels(style.get("anchor", "top-left"), draw_width, draw_height)
            draw_x += anchor_dx
            draw_y += anchor_dy
            draw_x, draw_y = self._apply_safe_margin_for_percent(draw_x, draw_y, draw_width, draw_height, style)
            rect = pygame.Rect(draw_x, draw_y, draw_width, draw_height)
            fill_color = self._resolve_theme_color(
                theme,
                style.get("background_color_type", style.get("color_type", "text")),
                (0, 0, 0),
            )
            pygame.draw.rect(self.screen, fill_color, rect, border_radius=border_radius)
            return width, height

        if node_type == "Image":
            width = self._resolve_axis_value(style.get("width", 100), "w", 100)
            height = self._resolve_axis_value(style.get("height", 100), "h", 100)
            draw_x = self._scale_x(x)
            draw_y = self._scale_y(y)
            draw_width = max(1, self._scale_x(width))
            draw_height = max(1, self._scale_y(height))
            node_scale = self._resolve_node_scale(style, node.get("id"), scale_states)
            scaled_width = max(1, int(round(draw_width * node_scale)))
            scaled_height = max(1, int(round(draw_height * node_scale)))
            draw_x += (draw_width - scaled_width) // 2
            draw_y += (draw_height - scaled_height) // 2
            draw_width = scaled_width
            draw_height = scaled_height
            anchor_dx, anchor_dy = self._anchor_offset_pixels(style.get("anchor", "top-left"), draw_width, draw_height)
            draw_x += anchor_dx
            draw_y += anchor_dy
            draw_x, draw_y = self._apply_safe_margin_for_percent(draw_x, draw_y, draw_width, draw_height, style)
            rect = pygame.Rect(draw_x, draw_y, draw_width, draw_height)
            border_radius = self._scale_fixed(style.get("border_radius", 0), minimum=0)

            image_surface = self._get_scaled_image(node.get("src", ""), draw_width, draw_height)
            if image_surface is not None:
                self.screen.blit(image_surface, (draw_x, draw_y))
            else:
                placeholder = self._resolve_theme_color(theme, "button", (200, 200, 200))
                pygame.draw.rect(self.screen, placeholder, rect, border_radius=border_radius)
                line_width = self._scale_fixed(2)
                pygame.draw.line(self.screen, (120, 120, 120), rect.topleft, rect.bottomright, line_width)
                pygame.draw.line(self.screen, (120, 120, 120), rect.topright, rect.bottomleft, line_width)

            if edit_mode and node.get("id"):
                accent = theme.get("accent", (0, 120, 215))
                if node.get("id") == hovered_id and node.get("id") != selected_id:
                    self._draw_dashed_rect(rect, accent, width=2)
                if node.get("id") == selected_id:
                    self._draw_dashed_rect(rect.inflate(6, 6), (0, 255, 255), width=2)

            return width, height

        if node_type == "VirtualJoystick":
            size = self._resolve_axis_value(style.get("size", 140), "w", 140)
            width = self._resolve_axis_value(style.get("width", size), "w", size)
            height = self._resolve_axis_value(style.get("height", size), "h", size)
            draw_x = self._scale_x(x)
            draw_y = self._scale_y(y)
            draw_width = max(1, self._scale_x(width))
            draw_height = max(1, self._scale_y(height))
            anchor_dx, anchor_dy = self._anchor_offset_pixels(style.get("anchor", "top-left"), draw_width, draw_height)
            draw_x += anchor_dx
            draw_y += anchor_dy
            draw_x, draw_y = self._apply_safe_margin_for_percent(draw_x, draw_y, draw_width, draw_height, style)
            rect = pygame.Rect(draw_x, draw_y, draw_width, draw_height)
            center = rect.center
            radius = min(draw_width, draw_height) // 2

            base_color = self._resolve_theme_color(theme, style.get("base_color_type", "button"), (80, 90, 110))
            knob_color = self._resolve_theme_color(theme, style.get("knob_color_type", "accent"), (0, 220, 255))
            ring_color = self._resolve_theme_color(theme, style.get("ring_color_type", "text"), (220, 220, 220))

            pygame.draw.circle(self.screen, base_color, center, radius)
            pygame.draw.circle(self.screen, ring_color, center, max(2, radius // 8), width=self._scale_fixed(2))
            pygame.draw.circle(self.screen, knob_color, center, max(8, int(radius * 0.38)))

            node_id = node.get("id")
            if edit_mode and node_id:
                if node_id == hovered_id and node_id != selected_id:
                    self._draw_dashed_rect(rect.inflate(6, 6), theme.get("accent", (0, 120, 215)), width=2)
                if node_id == selected_id:
                    self._draw_dashed_rect(rect.inflate(8, 8), (0, 255, 255), width=2)

            self.clickable_areas.append(
                {
                    "rect": rect,
                    "id": node_id,
                    "type": "joystick",
                    "on_click": node.get("on_click"),
                    "action": node.get("action"),
                    "plugin_hook": node.get("plugin_hook"),
                    "node": node,
                }
            )
            return width, height

        if node_type == "Button":
            width = self._resolve_axis_value(style.get("width", 160), "w", 160)
            height = self._resolve_axis_value(style.get("height", 44), "h", 44)
            draw_x = self._scale_x(x)
            draw_y = self._scale_y(y)
            draw_width = max(1, self._scale_x(width))
            draw_height = max(1, self._scale_y(height))
            node_id = node.get("id")

            node_scale = self._resolve_node_scale(style, node_id, scale_states)
            scaled_w = max(1, int(round(draw_width * node_scale)))
            scaled_h = max(1, int(round(draw_height * node_scale)))
            draw_x += (draw_width - scaled_w) // 2
            draw_y += (draw_height - scaled_h) // 2
            draw_width = scaled_w
            draw_height = scaled_h
            anchor_dx, anchor_dy = self._anchor_offset_pixels(style.get("anchor", "top-left"), draw_width, draw_height)
            draw_x += anchor_dx
            draw_y += anchor_dy
            draw_x, draw_y = self._apply_safe_margin_for_percent(draw_x, draw_y, draw_width, draw_height, style)

            rect = pygame.Rect(draw_x, draw_y, draw_width, draw_height)
            button_color = self._resolve_theme_color(
                theme,
                style.get("background_color_type", "button"),
                (225, 225, 225),
            )
            border_color = self._resolve_theme_color(
                theme,
                style.get("border_color_type", "text"),
                (0, 0, 0),
            )
            text_color = self._resolve_theme_color(
                theme,
                style.get("text_color_type", style.get("color_type", "text")),
                (0, 0, 0),
            )
            border_radius = self._scale_fixed(style.get("border_radius", 0), minimum=0)

            if node_id and node_id == hovered_id:
                button_color = self._brighten_color(button_color, factor=1.1)
                glow_color = self._brighten_color(border_color, factor=1.25)
                glow_rect = rect.inflate(10, 10)
                pygame.draw.rect(self.screen, glow_color, glow_rect, width=self._scale_fixed(2), border_radius=border_radius + self._scale_fixed(4))

            pygame.draw.rect(self.screen, button_color, rect, border_radius=border_radius)
            pygame.draw.rect(self.screen, border_color, rect, width=self._scale_fixed(2), border_radius=border_radius)

            label = self._resolve_text_template(str(node.get("text", "Button")), data_context)
            label_surface = self.font.render(label, True, text_color)
            label_x = draw_x + (draw_width - label_surface.get_width()) // 2
            label_y = draw_y + (draw_height - label_surface.get_height()) // 2
            self.screen.blit(label_surface, (label_x, label_y))

            on_click = node.get("on_click")
            action = node.get("action")
            if on_click or action:
                self.clickable_areas.append(
                    {
                        "rect": rect,
                        "id": node_id,
                        "type": "button",
                        "on_click": on_click,
                        "action": action,
                        "plugin_hook": node.get("plugin_hook"),
                        "node": node,
                    }
                )

            if edit_mode and node_id:
                accent = theme.get("accent", (0, 120, 215))
                if node_id == hovered_id and node_id != selected_id:
                    self._draw_dashed_rect(rect, accent, width=2)
                if node_id == selected_id:
                    self._draw_dashed_rect(rect.inflate(6, 6), (0, 255, 255), width=2)

            return width, height

        if node_type == "TextInput":
            width = self._resolve_axis_value(style.get("width", 200), "w", 200)
            height = self._resolve_axis_value(style.get("height", 40), "h", 40)
            node_id = node.get("id")
            is_focused = node_id == focused_id

            draw_x = self._scale_x(x)
            draw_y = self._scale_y(y)
            draw_width = max(1, self._scale_x(width))
            draw_height = max(1, self._scale_y(height))
            node_scale = self._resolve_node_scale(style, node_id, scale_states)
            scaled_width = max(1, int(round(draw_width * node_scale)))
            scaled_height = max(1, int(round(draw_height * node_scale)))
            draw_x += (draw_width - scaled_width) // 2
            draw_y += (draw_height - scaled_height) // 2
            draw_width = scaled_width
            draw_height = scaled_height
            anchor_dx, anchor_dy = self._anchor_offset_pixels(style.get("anchor", "top-left"), draw_width, draw_height)
            draw_x += anchor_dx
            draw_y += anchor_dy
            draw_x, draw_y = self._apply_safe_margin_for_percent(draw_x, draw_y, draw_width, draw_height, style)
            rect = pygame.Rect(draw_x, draw_y, draw_width, draw_height)
            input_fill = self._resolve_theme_color(
                theme,
                style.get("background_color_type", "background"),
                (255, 255, 255),
            )
            text_color = self._resolve_theme_color(
                theme,
                style.get("text_color_type", "text"),
                (0, 0, 0),
            )
            focus_border_color = self._resolve_theme_color(
                theme,
                style.get("focus_border_color_type", "accent"),
                (30, 110, 220),
            )
            blur_border_color = self._resolve_theme_color(
                theme,
                style.get("blur_border_color_type", "text"),
                (0, 0, 0),
            )
            border_radius = self._scale_fixed(style.get("border_radius", 6), minimum=0)

            pygame.draw.rect(self.screen, input_fill, rect, border_radius=border_radius)

            border_color = focus_border_color if is_focused else blur_border_color
            border_width = self._scale_fixed(3 if is_focused else 1)
            pygame.draw.rect(self.screen, border_color, rect, width=border_width, border_radius=border_radius)

            text_value = str(node.get("text", ""))
            text_surface = self.font.render(text_value, True, text_color)
            text_x = draw_x + 8
            text_y = draw_y + (draw_height - text_surface.get_height()) // 2
            self.screen.blit(text_surface, (text_x, text_y))

            if is_focused:
                cursor_x = text_x + text_surface.get_width() + 2
                cursor_top = draw_y + 8
                cursor_bottom = draw_y + draw_height - 8
                pygame.draw.line(
                    self.screen,
                    text_color,
                    (cursor_x, cursor_top),
                    (cursor_x, cursor_bottom),
                    2,
                )

            self.clickable_areas.append(
                {
                    "rect": rect,
                    "type": "textinput",
                    "id": node_id,
                    "plugin_hook": node.get("plugin_hook"),
                    "node": node,
                }
            )

            if edit_mode and node_id:
                accent = theme.get("accent", (0, 120, 215))
                if node_id == hovered_id and node_id != selected_id:
                    self._draw_dashed_rect(rect, accent, width=2)
                if node_id == selected_id:
                    self._draw_dashed_rect(rect.inflate(6, 6), (0, 255, 255), width=2)

            return width, height

        return 0, 0


class Inspector:
    SESSION_PATH = ("__inspector", "session")

    def __init__(self):
        self.panel_rect = pygame.Rect(0, 0, 0, 0)
        self.font = pygame.font.SysFont(None, 22)
        self.small_font = pygame.font.SysFont(None, 18)
        self.interactives = []
        self.active_text_path = None
        self.session_id = ""
        self.connection_status = "Not connected"

    def set_layout(self, width, height):
        panel_width = max(260, int(width * 0.2))
        self.panel_rect = pygame.Rect(width - panel_width, 0, panel_width, height)

    def _get_by_path(self, node, path):
        current = node
        for key in path:
            if not isinstance(current, dict):
                return None
            current = current.get(key)
        return current

    def _set_by_path(self, node, path, value):
        if not path:
            return
        current = node
        for key in path[:-1]:
            next_obj = current.get(key)
            if not isinstance(next_obj, dict):
                next_obj = {}
                current[key] = next_obj
            current = next_obj
        current[path[-1]] = value

    def _collect_properties(self, selected_node):
        properties = []
        if not isinstance(selected_node, dict):
            return properties

        if "text" in selected_node:
            properties.append({"label": "text", "path": ("text",), "kind": "text"})
        if "src" in selected_node:
            properties.append({"label": "src", "path": ("src",), "kind": "text"})

        style = selected_node.get("style", {})
        if isinstance(style, dict):
            for key, value in style.items():
                path = ("style", key)
                if isinstance(value, (int, float)):
                    properties.append({"label": f"style.{key}", "path": path, "kind": "number"})
                elif isinstance(value, (list, tuple)) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value):
                    properties.append({"label": f"style.{key}", "path": path, "kind": "color"})

        return properties

    def handle_mouse_down(self, pos, selected_node, on_save, on_change, on_connect):
        if not self.panel_rect.collidepoint(pos):
            self.active_text_path = None
            return False

        for item in self.interactives:
            if not item["rect"].collidepoint(pos):
                continue

            kind = item["kind"]
            path = item.get("path")

            if kind == "save":
                on_save()
                return True

            if kind == "connect":
                result = on_connect(self.session_id)
                if isinstance(result, str) and result:
                    self.connection_status = result
                return True

            if kind == "session_text":
                self.active_text_path = self.SESSION_PATH
                return True

            if selected_node is None:
                return True

            if kind == "text":
                self.active_text_path = path
                return True

            if kind == "number_inc":
                value = self._get_by_path(selected_node, path)
                if isinstance(value, (int, float)):
                    self._set_by_path(selected_node, path, value + 1)
                    on_change()
                return True

            if kind == "number_dec":
                value = self._get_by_path(selected_node, path)
                if isinstance(value, (int, float)):
                    self._set_by_path(selected_node, path, value - 1)
                    on_change()
                return True

            if kind == "color_slider":
                value = self._get_by_path(selected_node, path)
                if isinstance(value, (list, tuple)) and len(value) == 3:
                    rect = item["rect"]
                    ratio = (pos[0] - rect.left) / max(1, rect.width)
                    ratio = max(0.0, min(1.0, ratio))
                    channel = item["channel"]
                    updated = [int(v) for v in value]
                    updated[channel] = int(round(ratio * 255))
                    self._set_by_path(selected_node, path, updated)
                    on_change()
                return True

        self.active_text_path = None
        return True

    def handle_text_input(self, event, selected_node, on_change):
        if self.active_text_path is None:
            return False

        if self.active_text_path == self.SESSION_PATH:
            if event.key == pygame.K_RETURN or event.key == pygame.K_ESCAPE:
                self.active_text_path = None
                return True

            if event.key == pygame.K_BACKSPACE:
                self.session_id = self.session_id[:-1]
                return True

            if event.unicode:
                self.session_id += event.unicode
                return True

            return False

        if selected_node is None:
            return False

        current = self._get_by_path(selected_node, self.active_text_path)
        if current is None:
            current = ""

        if event.key == pygame.K_RETURN or event.key == pygame.K_ESCAPE:
            self.active_text_path = None
            return True

        if event.key == pygame.K_BACKSPACE:
            self._set_by_path(selected_node, self.active_text_path, str(current)[:-1])
            on_change()
            return True

        if event.unicode:
            self._set_by_path(selected_node, self.active_text_path, str(current) + event.unicode)
            on_change()
            return True

        return False

    def draw(self, surface, selected_node, edit_mode, active_theme):
        self.interactives = []
        if not edit_mode:
            self.active_text_path = None
            return

        panel_bg = (20, 26, 38)
        panel_border = (0, 255, 255)
        pygame.draw.rect(surface, panel_bg, self.panel_rect)
        pygame.draw.rect(surface, panel_border, self.panel_rect, width=2)

        title = self.font.render("Property Inspector", True, (200, 250, 255))
        surface.blit(title, (self.panel_rect.x + 12, self.panel_rect.y + 10))

        if selected_node is None:
            hint = self.small_font.render("Select an element in Edit Mode", True, (170, 190, 210))
            surface.blit(hint, (self.panel_rect.x + 12, self.panel_rect.y + 40))
        else:
            y = self.panel_rect.y + 40
            properties = self._collect_properties(selected_node)
            for prop in properties:
                if y > self.panel_rect.bottom - 140:
                    break

                label_surface = self.small_font.render(prop["label"], True, (180, 220, 240))
                surface.blit(label_surface, (self.panel_rect.x + 12, y))
                y += 18

                path = prop["path"]
                kind = prop["kind"]
                value = self._get_by_path(selected_node, path)

                if kind == "text":
                    box_rect = pygame.Rect(self.panel_rect.x + 12, y, self.panel_rect.width - 24, 28)
                    pygame.draw.rect(surface, (40, 55, 76), box_rect, border_radius=6)
                    border_color = (0, 255, 255) if self.active_text_path == path else (90, 120, 150)
                    pygame.draw.rect(surface, border_color, box_rect, width=1, border_radius=6)
                    value_surface = self.small_font.render(str(value), True, (230, 240, 250))
                    surface.blit(value_surface, (box_rect.x + 8, box_rect.y + 6))
                    self.interactives.append({"kind": "text", "path": path, "rect": box_rect})
                    y += 36

                elif kind == "number":
                    minus_rect = pygame.Rect(self.panel_rect.x + 12, y, 28, 26)
                    plus_rect = pygame.Rect(self.panel_rect.right - 40, y, 28, 26)
                    value_rect = pygame.Rect(minus_rect.right + 8, y, self.panel_rect.width - 96, 26)

                    pygame.draw.rect(surface, (55, 72, 92), minus_rect, border_radius=5)
                    pygame.draw.rect(surface, (55, 72, 92), plus_rect, border_radius=5)
                    pygame.draw.rect(surface, (40, 55, 76), value_rect, border_radius=5)

                    surface.blit(self.small_font.render("-", True, (230, 240, 250)), (minus_rect.x + 10, minus_rect.y + 5))
                    surface.blit(self.small_font.render("+", True, (230, 240, 250)), (plus_rect.x + 9, plus_rect.y + 5))
                    surface.blit(self.small_font.render(str(value), True, (230, 240, 250)), (value_rect.x + 8, value_rect.y + 5))

                    self.interactives.append({"kind": "number_dec", "path": path, "rect": minus_rect})
                    self.interactives.append({"kind": "number_inc", "path": path, "rect": plus_rect})
                    y += 34

                elif kind == "color":
                    channels = ["R", "G", "B"]
                    color_value = [int(v) for v in value]
                    for channel_index, channel_name in enumerate(channels):
                        channel_y = y + channel_index * 20
                        label = self.small_font.render(channel_name, True, (210, 230, 245))
                        surface.blit(label, (self.panel_rect.x + 12, channel_y + 2))
                        slider_rect = pygame.Rect(self.panel_rect.x + 30, channel_y + 4, self.panel_rect.width - 42, 10)
                        pygame.draw.rect(surface, (50, 65, 85), slider_rect, border_radius=4)
                        knob_x = slider_rect.x + int((color_value[channel_index] / 255.0) * slider_rect.width)
                        pygame.draw.circle(surface, (0, 255, 255), (knob_x, slider_rect.y + slider_rect.height // 2), 4)
                        self.interactives.append(
                            {
                                "kind": "color_slider",
                                "path": path,
                                "channel": channel_index,
                                "rect": slider_rect,
                            }
                        )
                    y += 66

        footer_top = self.panel_rect.bottom - 126

        session_rect = pygame.Rect(self.panel_rect.x + 12, footer_top, self.panel_rect.width - 24, 28)
        pygame.draw.rect(surface, (40, 55, 76), session_rect, border_radius=6)
        session_border = (0, 255, 255) if self.active_text_path == self.SESSION_PATH else (90, 120, 150)
        pygame.draw.rect(surface, session_border, session_rect, width=1, border_radius=6)
        session_value = self.session_id if self.session_id else "session-id"
        session_color = (230, 240, 250) if self.session_id else (140, 165, 190)
        session_surface = self.small_font.render(session_value, True, session_color)
        surface.blit(session_surface, (session_rect.x + 8, session_rect.y + 6))
        self.interactives.append({"kind": "session_text", "rect": session_rect})

        connect_rect = pygame.Rect(self.panel_rect.x + 12, footer_top + 34, self.panel_rect.width - 24, 28)
        pygame.draw.rect(surface, (60, 90, 120), connect_rect, border_radius=6)
        connect_text = self.small_font.render("Connect Live Share", True, (220, 245, 255))
        surface.blit(connect_text, (connect_rect.centerx - connect_text.get_width() // 2, connect_rect.y + 6))
        self.interactives.append({"kind": "connect", "rect": connect_rect})

        status_surface = self.small_font.render(str(self.connection_status), True, (120, 210, 220))
        surface.blit(status_surface, (self.panel_rect.x + 12, footer_top + 66))

        save_rect = pygame.Rect(self.panel_rect.x + 12, self.panel_rect.bottom - 32, self.panel_rect.width - 24, 24)
        save_color = active_theme.get("accent", (0, 180, 255))
        pygame.draw.rect(surface, save_color, save_rect, border_radius=8)
        save_text = self.font.render("Save", True, (10, 16, 28))
        surface.blit(save_text, (save_rect.centerx - save_text.get_width() // 2, save_rect.y + 2))
        self.interactives.append({"kind": "save", "rect": save_rect})


def main():
    pygame.init()
    pygame.font.init()

    screen = pygame.display.set_mode((1200, 760), pygame.RESIZABLE)
    info = pygame.display.Info()
    screen_width = min(1200, max(900, info.current_w - 120))
    screen_height = min(760, max(640, info.current_h - 160))
    pygame.display.set_caption("SAIKO Native Renderer")

    focused_id = State(None)
    edit_mode = State(False)
    selected_element = State(None)
    selected_id = State(None)
    hovered_id = State(None)
    current_screen = State("home")
    state = type("EngineState", (), {})()
    state.current_screen = current_screen
    app_dir = os.path.dirname(os.path.abspath(__file__))
    design_path = os.path.join(app_dir, "design.json")
    screens_dir = os.path.join(app_dir, "screens")
    status_message = State("")
    status_until = State(0.0)
    touch_long_press_seconds = 1.0
    long_press_move_threshold = 10
    plugin_module = None
    creator_console_id = "ai_creator_prompt"

    GLOBAL_STORE = {
        "counter": 0,
        "counter_value": 0,
        "input_text": "Type here...",
        "theme": "light",
        "current_screen": "home",
        "scene": "main_menu",
        "is_mobile": False,
        "font_scale_multiplier": 1.0,
        "cpu": 0,
        "ram": 0,
        "time": "--:--:--",
        "ai_prompt_input": "",
    }

    try:
        plugin_module = importlib.import_module("plugins")
    except Exception:
        plugin_module = None
    input_manager = getattr(plugin_module, "INPUT_MANAGER", None) if plugin_module else None
    if input_manager is None and plugin_module is not None:
        input_manager = getattr(plugin_module, "INPUT_BRIDGE", None)
    router = getattr(plugin_module, "ROUTER", None) if plugin_module else None

    def increment_counter():
        GLOBAL_STORE["counter"] = int(GLOBAL_STORE.get("counter", 0)) + 1
        GLOBAL_STORE["counter_value"] = GLOBAL_STORE["counter"]

    def decrement_counter():
        GLOBAL_STORE["counter"] = int(GLOBAL_STORE.get("counter", 0)) - 1
        GLOBAL_STORE["counter_value"] = GLOBAL_STORE["counter"]

    def reset_counter():
        GLOBAL_STORE["counter"] = 0
        GLOBAL_STORE["counter_value"] = 0

    def toggle_theme():
        if GLOBAL_STORE.get("theme", "light") == "light":
            GLOBAL_STORE["theme"] = "dark"
        else:
            GLOBAL_STORE["theme"] = "light"

    def start_designing():
        nonlocal current_ui
        if isinstance(current_ui, dict) and find_node_by_id(current_ui, "start_design_btn") is not None:
            current_ui = deepcopy(INITIAL_UI)
            build_runtime_tree()
        edit_mode.set_value(True)
        selected_id.set_value(None)
        hovered_id.set_value(None)

    def launch_browser():
        os.system("start msedge")

    def launch_notepad():
        os.system("start notepad")

    callbacks = {
        "increment_counter": increment_counter,
        "decrement_counter": decrement_counter,
        "reset_counter": reset_counter,
        "toggle_theme": toggle_theme,
        "start_designing": start_designing,
        "launch_browser": launch_browser,
        "launch_notepad": launch_notepad,
    }

    renderer = SaikoRenderer(screen, asset_base_dir=app_dir)
    GLOBAL_STORE["is_mobile"] = bool(screen.get_width() <= 900)
    renderer.set_font_multiplier(GLOBAL_STORE.get("font_scale_multiplier", 1.0))
    inspector = Inspector()
    clock = pygame.time.Clock()
    mode_font = pygame.font.SysFont(None, 24)
    current_ui = {}
    json_tree = {}
    design_scenes = {}
    active_scene_name = ""
    design_width = screen_width
    design_height = screen_height
    drag_offset = (0, 0)
    settings_rect = pygame.Rect(0, 0, 0, 0)
    last_stats_sync = 0.0
    ai_busy = False
    ai_result_queue = queue.Queue()
    scale_states = {}
    previous_frame_time = time.time()
    profiler_visible = False
    profiler_font = pygame.font.SysFont(None, 20)
    finger_pressed = False
    touch_mode = False
    app_paused = False
    app_event_will_bg = getattr(pygame, "APP_WILLENTERBACKGROUND", None)
    app_event_will_fg = getattr(pygame, "APP_WILLENTERFOREGROUND", None)
    app_event_did_fg = getattr(pygame, "APP_DIDENTERFOREGROUND", None)
    scene_fade_duration = 0.5
    scene_fade_until = 0.0
    process_info = psutil.Process(os.getpid()) if psutil else None
    active_press = {
        "active": False,
        "area": None,
        "start_time": 0.0,
        "start_pos": (0, 0),
        "moved": False,
        "consumed": False,
    }

    def find_node_by_id(node, target_id):
        if not isinstance(node, dict):
            return None
        if node.get("id") == target_id:
            return node

        for child in node.get("children", []):
            found = find_node_by_id(child, target_id)
            if found is not None:
                return found
        return None

    def set_node_position(node_id, x, y):
        target = find_node_by_id(current_ui, node_id)
        if target is None:
            return
        style = target.setdefault("style", {})
        style["x"] = int(x)
        style["y"] = int(y)

    def refresh_selected_element():
        if selected_id.value is None:
            selected_element.set_value(None)
            return
        selected_element.set_value(find_node_by_id(current_ui, selected_id.value))

    def set_node_text(node_id, value):
        target = find_node_by_id(current_ui, node_id)
        if target is None:
            return
        target["text"] = value

    def call_plugin_hook(hook_name, interaction, node=None):
        if not hook_name or plugin_module is None:
            return

        hook_fn = getattr(plugin_module, str(hook_name), None)
        if not callable(hook_fn):
            return

        plugin_state = {
            "store": GLOBAL_STORE,
            "interaction": interaction,
            "node": node or {},
            "current_screen": state.current_screen.value,
        }

        try:
            hook_fn(plugin_state)
        except Exception as exc:
            set_status(f"Plugin error: {exc}")

    def invoke_dynamic_action(action_name):
        if not action_name or plugin_module is None:
            return

        if str(action_name) == "success":
            return

        action_fn = getattr(plugin_module, str(action_name), None)
        if not callable(action_fn):
            set_status(f"Action not found: {action_name}")
            return

        try:
            action_fn(GLOBAL_STORE)
        except Exception as exc:
            set_status(f"Action error: {exc}")

    def emit_success_particles(mouse_x, mouse_y):
        if plugin_module is None:
            return
        emitter = getattr(plugin_module, "emit_sparkles", None)
        if callable(emitter):
            accent = THEMES.get(str(GLOBAL_STORE.get("theme", "light")), THEMES["light"]).get("accent", (255, 255, 255))
            emitter(mouse_x, mouse_y, accent)

    def ensure_scale_state(node_id):
        key = str(node_id)
        if key not in scale_states:
            scale_states[key] = {
                "current_scale": 1.0,
                "target_scale": 1.0,
                "velocity": 0.0,
                "release_at": 0.0,
            }
        return scale_states[key]

    def update_scale_spring_states(delta_time):
        now_local = time.time()
        for state in scale_states.values():
            if now_local >= float(state.get("release_at", 0.0)) and float(state.get("target_scale", 1.0)) < 1.0:
                state["target_scale"] = 1.0

            current = float(state.get("current_scale", 1.0))
            target = float(state.get("target_scale", 1.0))
            velocity = float(state.get("velocity", 0.0))

            spring_strength = 28.0
            damping = 0.78
            acceleration = (target - current) * spring_strength
            velocity = (velocity + acceleration * delta_time) * damping
            current += velocity * delta_time

            state["velocity"] = velocity
            state["current_scale"] = max(0.7, min(1.2, current))

    def dispatch_action(action, source_node=None):
        if isinstance(action, dict):
            action_type = str(action.get("type", "")).upper()
            if action_type == "NAVIGATE":
                target = str(action.get("target", "")).strip()
                if target:
                    load_screen(target)
                return

            if action_type == "CALLBACK":
                callback_name = action.get("name")
                callback = callbacks.get(callback_name)
                if callable(callback):
                    callback()
                return

        if isinstance(action, str):
            callback = callbacks.get(action)
            if callable(callback):
                callback()

    def start_scene_fade():
        nonlocal scene_fade_until
        scene_fade_until = time.time() + scene_fade_duration

    def _extract_scene_payload(loaded):
        if isinstance(loaded, dict) and isinstance(loaded.get("scenes"), dict):
            scenes = loaded.get("scenes", {})
            first_scene = next(iter(scenes.keys()), "")
            selected = str(loaded.get("active_scene", first_scene)).strip() or first_scene
            scene_tree = scenes.get(selected)
            if isinstance(scene_tree, dict) and "type" in scene_tree:
                return scenes, selected, scene_tree
        return None, "", loaded

    def switch_scene(name):
        nonlocal current_ui, active_scene_name
        scene_name = str(name or "").strip()
        if not scene_name:
            return {"ok": False, "error": "Scene name required"}
        if not isinstance(design_scenes, dict) or scene_name not in design_scenes:
            set_status(f"Scene not found: {scene_name}")
            return {"ok": False, "error": "Scene not found"}

        scene_tree = design_scenes.get(scene_name)
        if not isinstance(scene_tree, dict) or "type" not in scene_tree:
            return {"ok": False, "error": "Invalid scene payload"}

        current_ui = scene_tree
        active_scene_name = scene_name
        GLOBAL_STORE["scene"] = scene_name
        build_runtime_tree()
        start_scene_fade()
        set_status(f"Scene: {scene_name}")
        return {"ok": True, "scene": scene_name}

    def route_action_event(event_payload):
        kind = str(event_payload.get("kind", "")).strip()
        name = event_payload.get("name")

        if kind == "callback":
            if isinstance(name, dict) and str(name.get("type", "")).upper() == "SCENE":
                switch_scene(str(name.get("scene", "")))
                return
            dispatch_action(name, source_node=event_payload.get("source_node"))
            return

        if kind == "dynamic":
            invoke_dynamic_action(name)
            if name == "success":
                emit_success_particles(
                    int(event_payload.get("x", 0)),
                    int(event_payload.get("y", 0)),
                )
            return

        if kind == "scene":
            switch_scene(str(event_payload.get("scene", name)))
            return

    if router is not None:
        configure_fn = getattr(router, "configure", None)
        if callable(configure_fn):
            configure_fn(GLOBAL_STORE, dispatch_handler=route_action_event, scene_handler=switch_scene)

    def get_screen_path(screen_name):
        return os.path.join(screens_dir, f"{screen_name}.json")

    def reload_current_layout():
        if os.path.exists(get_screen_path(state.current_screen.value)):
            load_screen(state.current_screen.value)
        else:
            load_design(design_path)

    def submit_ai_design_prompt(prompt_text):
        nonlocal ai_busy

        cleaned_prompt = str(prompt_text or "").strip()
        if not cleaned_prompt:
            set_status("Enter a prompt before pressing Enter")
            return

        if plugin_module is None:
            set_status("Plugin module not loaded")
            return

        ai_fn = getattr(plugin_module, "ask_ai_to_design", None)
        if not callable(ai_fn):
            set_status("ask_ai_to_design() not found in plugins.py")
            return

        if ai_busy:
            set_status("AI is already architecting")
            return

        ai_busy = True
        set_status("AI request started")

        def _worker():
            try:
                result = ai_fn(cleaned_prompt, design_path=design_path)
            except Exception as exc:  # pragma: no cover
                result = {"ok": False, "error": str(exc)}
            ai_result_queue.put(result)

        threading.Thread(target=_worker, daemon=True).start()

    def build_runtime_tree():
        nonlocal json_tree
        json_tree = expand_component_templates(deepcopy(current_ui))

    def set_status(message, ttl_seconds=1.8):
        status_message.set_value(message)
        status_until.set_value(time.time() + ttl_seconds)

    def _extract_design_size(tree):
        metadata = tree.get("_saiko_meta", {}) if isinstance(tree, dict) else {}
        loaded_width = int(
            metadata.get(
                "design_width",
                metadata.get("original_width", tree.get("original_width", screen_width)),
            )
        )
        loaded_height = int(
            metadata.get(
                "design_height",
                metadata.get("original_height", tree.get("original_height", screen_height)),
            )
        )
        return max(1, loaded_width), max(1, loaded_height)

    def load_design(path=design_path):
        nonlocal current_ui, design_width, design_height, design_scenes, active_scene_name
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if not isinstance(loaded, dict):
                    loaded = deepcopy(EMPTY_PROJECT_UI)
            except (OSError, json.JSONDecodeError):
                loaded = deepcopy(EMPTY_PROJECT_UI)
        else:
            loaded = deepcopy(EMPTY_PROJECT_UI)

        scenes, scene_name, scene_tree = _extract_scene_payload(loaded)
        if scenes is not None:
            design_scenes = scenes
            active_scene_name = scene_name
            current_ui = scene_tree
        else:
            design_scenes = {}
            active_scene_name = ""
            current_ui = loaded

        design_width, design_height = _extract_design_size(loaded)
        build_runtime_tree()
        if active_scene_name:
            GLOBAL_STORE["scene"] = active_scene_name
            start_scene_fade()
        set_status("Reloaded design.json")

    def load_screen(screen_name):
        nonlocal current_ui, design_width, design_height
        screen_path = get_screen_path(screen_name)

        if not os.path.exists(screen_path):
            set_status(f"Screen not found: {screen_name}")
            return

        try:
            with open(screen_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
        except (OSError, json.JSONDecodeError):
            set_status(f"Invalid screen JSON: {screen_name}")
            return

        if not isinstance(loaded, dict) or "type" not in loaded:
            set_status(f"Invalid screen tree: {screen_name}")
            return

        design_width, design_height = _extract_design_size(loaded)
        current_ui = loaded
        state.current_screen.set_value(screen_name)
        GLOBAL_STORE["current_screen"] = screen_name
        build_runtime_tree()
        start_scene_fade()
        set_status(f"Loaded screen: {screen_name}")

    def save_design(path=design_path):
        snapshot_fn = getattr(plugin_module, "save_snapshot", None) if plugin_module else None
        if callable(snapshot_fn):
            snapshot_result = snapshot_fn(path)
            if not snapshot_result.get("ok"):
                set_status(f"Snapshot failed: {snapshot_result.get('error', 'unknown')}" )
                return

        if isinstance(design_scenes, dict) and design_scenes:
            payload = {
                "scenes": deepcopy(design_scenes),
                "active_scene": str(active_scene_name or next(iter(design_scenes.keys()), "")),
            }
        else:
            payload = deepcopy(current_ui)
        metadata = payload.setdefault("_saiko_meta", {})
        metadata["design_width"] = int(design_width)
        metadata["design_height"] = int(design_height)
        payload_text = json.dumps(payload, indent=2)

        with open(path, "w", encoding="utf-8") as f:
            f.write(payload_text)

        live_share_fn = getattr(plugin_module, "live_share_send", None) if plugin_module else None
        if callable(live_share_fn):
            sync_result = live_share_fn(payload_text)
            if isinstance(sync_result, dict) and sync_result.get("ok"):
                set_status("Saved and synced")
                return

        set_status("Saved design.json")

    def connect_live_share(session_id):
        connector = getattr(plugin_module, "live_share_connect", None) if plugin_module else None
        if not callable(connector):
            return "Live Share unavailable"

        result = connector(str(session_id or "").strip())
        if isinstance(result, dict) and result.get("ok"):
            set_status("Live Share connected")
            return f"Connected: {result.get('session_id', '')}"

        error_text = "connect failed"
        if isinstance(result, dict):
            error_text = str(result.get("error", error_text))
        set_status(f"Live Share: {error_text}")
        return f"Error: {error_text}"

    def draw_edit_grid(surface, width, height):
        dot_color = (210, 210, 210)
        spacing = 24
        start = spacing // 2
        for y in range(start, height, spacing):
            for x in range(start, width, spacing):
                pygame.draw.circle(surface, dot_color, (x, y), 1)

    def restore_latest_snapshot():
        history_dir = os.path.join(app_dir, "history")
        if not os.path.exists(history_dir):
            set_status("No history found")
            return

        history_files = [
            name for name in os.listdir(history_dir) if name.startswith("design_") and name.endswith(".json")
        ]
        if not history_files:
            set_status("No snapshots available")
            return

        history_files.sort(reverse=True)
        latest_snapshot = os.path.join(history_dir, history_files[0])

        try:
            with open(latest_snapshot, "r", encoding="utf-8") as source:
                snapshot_payload = source.read()
            with open(design_path, "w", encoding="utf-8") as target:
                target.write(snapshot_payload)
        except OSError as exc:
            set_status(f"Undo failed: {exc}")
            return

        load_design(design_path)
        set_status(f"Undo restored: {history_files[0]}")

    def recalculate_all_elements(width, height):
        renderer.set_scale(width / design_width, height / design_height)
        inspector.set_layout(width, height)
        build_runtime_tree()

    def toggle_edit_mode():
        edit_mode.set_value(not edit_mode.value)
        if not edit_mode.value:
            selected_id.set_value(None)
            selected_element.set_value(None)
            hovered_id.set_value(None)
            set_status("Edit mode disabled")
        else:
            set_status("Edit mode enabled")

    def find_clickable_area_at(mouse_x, mouse_y):
        for area in renderer.clickable_areas:
            if area["rect"].collidepoint(mouse_x, mouse_y):
                return area
        return None

    def draw_settings_gear(surface, width, edit_enabled):
        gear_size = 28
        margin = 16
        center_x = width - margin - (gear_size // 2)
        center_y = margin + (gear_size // 2)
        ring_color = (70, 70, 70) if not edit_enabled else (220, 70, 70)
        pygame.draw.circle(surface, ring_color, (center_x, center_y), gear_size // 2, 2)
        pygame.draw.circle(surface, ring_color, (center_x, center_y), 4)

        for angle in range(0, 360, 45):
            radians = angle * 3.14159265 / 180.0
            inner = 10
            outer = 14
            x1 = int(center_x + inner * pygame.math.Vector2(1, 0).rotate(angle).x)
            y1 = int(center_y + inner * pygame.math.Vector2(1, 0).rotate(angle).y)
            x2 = int(center_x + outer * pygame.math.Vector2(1, 0).rotate(angle).x)
            y2 = int(center_y + outer * pygame.math.Vector2(1, 0).rotate(angle).y)
            pygame.draw.line(surface, ring_color, (x1, y1), (x2, y2), 2)

        return pygame.Rect(center_x - gear_size // 2, center_y - gear_size // 2, gear_size, gear_size)

    def draw_profiler(surface, fps, memory_mb):
        if not profiler_visible:
            return

        panel = pygame.Rect(10, 64, 205, 52)
        pygame.draw.rect(surface, (18, 26, 40), panel, border_radius=8)
        pygame.draw.rect(surface, (0, 220, 255), panel, width=1, border_radius=8)
        fps_text = profiler_font.render(f"FPS: {fps:.1f}", True, (210, 238, 255))
        mem_text = profiler_font.render(f"MEM: {memory_mb:.1f} MB", True, (210, 238, 255))
        surface.blit(fps_text, (panel.x + 10, panel.y + 8))
        surface.blit(mem_text, (panel.x + 10, panel.y + 28))

    def process_pointer_down(mouse_x, mouse_y, source="mouse"):
        nonlocal drag_offset, active_press

        if settings_rect.collidepoint(mouse_x, mouse_y):
            toggle_edit_mode()
            return

        if edit_mode.value and inspector.handle_mouse_down(
            (mouse_x, mouse_y),
            selected_element.value,
            lambda: save_design(design_path),
            lambda: build_runtime_tree(),
            lambda sid: connect_live_share(sid),
        ):
            return

        clicked_any = False
        area = find_clickable_area_at(mouse_x, mouse_y)
        if area is not None:
            clicked_any = True

            if area.get("id"):
                scale_state = ensure_scale_state(area.get("id"))
                scale_state["target_scale"] = 0.9
                scale_state["release_at"] = time.time() + 0.1

            if edit_mode.value:
                selected_id.set_value(area.get("id"))
                refresh_selected_element()
                if area.get("id"):
                    drag_offset = (
                        mouse_x - area["rect"].x,
                        mouse_y - area["rect"].y,
                    )

            if area.get("type") == "textinput":
                focused_target = area.get("id")
                focused_id.set_value(focused_target)
                if focused_target == "main_input":
                    input_node = find_node_by_id(current_ui, "main_input")
                    if input_node is not None:
                        GLOBAL_STORE["input_text"] = str(input_node.get("text", ""))
                call_plugin_hook(area.get("plugin_hook"), "focus", area.get("node"))
            elif not edit_mode.value:
                focused_id.set_value(None)
                active_press = {
                    "active": True,
                    "area": area,
                    "start_time": time.time(),
                    "start_pos": (mouse_x, mouse_y),
                    "moved": False,
                    "consumed": False,
                }

        if not clicked_any and focused_id.value is not None:
            focused_id.set_value(None)

        if edit_mode.value and not clicked_any:
            selected_id.set_value(None)
            selected_element.set_value(None)

    def process_pointer_up(mouse_x, mouse_y, source="mouse"):
        nonlocal active_press
        if active_press["active"]:
            press_area = active_press["area"]
            still_inside = press_area["rect"].collidepoint(mouse_x, mouse_y)
            if not active_press["consumed"] and not active_press["moved"] and still_inside:
                callback_name = press_area.get("on_click")
                dynamic_name = press_area.get("action")

                if router is not None and hasattr(router, "handle_event"):
                    if callback_name:
                        router.handle_event(
                            {
                                "kind": "callback",
                                "name": callback_name,
                                "source": source,
                                "node_id": press_area.get("id"),
                                "source_node": press_area.get("node"),
                                "x": mouse_x,
                                "y": mouse_y,
                            }
                        )
                    if dynamic_name:
                        router.handle_event(
                            {
                                "kind": "dynamic",
                                "name": dynamic_name,
                                "source": source,
                                "node_id": press_area.get("id"),
                                "source_node": press_area.get("node"),
                                "x": mouse_x,
                                "y": mouse_y,
                            }
                        )
                else:
                    dispatch_action(callback_name, source_node=press_area.get("node"))
                    invoke_dynamic_action(dynamic_name)
                    if dynamic_name == "success":
                        emit_success_particles(mouse_x, mouse_y)

                call_plugin_hook(press_area.get("plugin_hook"), "click", press_area.get("node"))
                build_runtime_tree()

        active_press = {
            "active": False,
            "area": None,
            "start_time": 0.0,
            "start_pos": (0, 0),
            "moved": False,
            "consumed": False,
        }

    def process_pointer_motion(mouse_x, mouse_y, is_pressed, source="mouse"):
        if touch_mode or source == "touch":
            hovered_id.set_value(None)
            for area in renderer.clickable_areas:
                area_id = area.get("id")
                if area.get("type") not in ("button", "joystick") or not area_id:
                    continue
                scale_state = ensure_scale_state(area_id)
                if time.time() >= float(scale_state.get("release_at", 0.0)):
                    scale_state["target_scale"] = 1.0
        else:
            next_hover = None
            for area in renderer.clickable_areas:
                if area["rect"].collidepoint(mouse_x, mouse_y) and area.get("type") in ("button", "joystick"):
                    next_hover = area.get("id")
                    break
            hovered_id.set_value(next_hover)

            for area in renderer.clickable_areas:
                area_id = area.get("id")
                if area.get("type") not in ("button", "joystick") or not area_id:
                    continue
                scale_state = ensure_scale_state(area_id)
                if area_id == next_hover and time.time() >= float(scale_state.get("release_at", 0.0)):
                    scale_state["target_scale"] = 1.05
                elif area_id != next_hover and time.time() >= float(scale_state.get("release_at", 0.0)):
                    scale_state["target_scale"] = 1.0

        if active_press["active"] and not active_press["moved"]:
            start_x, start_y = active_press["start_pos"]
            if abs(mouse_x - start_x) > long_press_move_threshold or abs(mouse_y - start_y) > long_press_move_threshold:
                active_press["moved"] = True

        if edit_mode.value and selected_id.value is not None and is_pressed:
            drag_x = renderer._unscale_x(mouse_x - drag_offset[0])
            drag_y = renderer._unscale_y(mouse_y - drag_offset[1])
            set_node_position(
                selected_id.value,
                drag_x,
                drag_y,
            )
            build_runtime_tree()
            refresh_selected_element()

    if os.path.exists(get_screen_path(state.current_screen.value)):
        load_screen(state.current_screen.value)
    else:
        load_design()

    recalculate_all_elements(*screen.get_size())

    while True:
        current_width, current_height = screen.get_size()
        renderer.set_scale(current_width / design_width, current_height / design_height)
        renderer.set_font_multiplier(GLOBAL_STORE.get("font_scale_multiplier", 1.0))
        inspector.set_layout(current_width, current_height)
        if router is not None and hasattr(router, "observe_store"):
            router.observe_store()
        delta_time = 0.0
        if not app_paused:
            current_time = time.time()
            delta_time = max(0.001, min(0.05, current_time - previous_frame_time))
            previous_frame_time = current_time
            update_scale_spring_states(delta_time)

            if ai_busy:
                try:
                    ai_result = ai_result_queue.get_nowait()
                except queue.Empty:
                    ai_result = None

                if ai_result is not None:
                    ai_busy = False
                    if ai_result.get("ok"):
                        load_design(design_path)
                        state.current_screen.set_value("design")
                        GLOBAL_STORE["current_screen"] = "design"
                        set_status("AI design applied")
                        GLOBAL_STORE["ai_prompt_input"] = ""
                    else:
                        set_status(f"AI error: {ai_result.get('error', 'unknown failure')}")

            now = time.time()
            if plugin_module is not None and (now - last_stats_sync) >= 1.0:
                stats_fn = getattr(plugin_module, "get_system_stats", None)
                if callable(stats_fn):
                    try:
                        stats = stats_fn()
                        if isinstance(stats, dict):
                            GLOBAL_STORE["cpu"] = stats.get("cpu", GLOBAL_STORE.get("cpu", 0))
                            GLOBAL_STORE["ram"] = stats.get("ram", GLOBAL_STORE.get("ram", 0))
                            GLOBAL_STORE["time"] = stats.get("time", GLOBAL_STORE.get("time", "--:--:--"))
                    except Exception as exc:
                        set_status(f"Stats error: {exc}")
                last_stats_sync = now

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return

            if app_event_will_bg is not None and event.type == app_event_will_bg:
                app_paused = True
                set_status("App paused in background")
                continue

            if (app_event_will_fg is not None and event.type == app_event_will_fg) or (
                app_event_did_fg is not None and event.type == app_event_did_fg
            ):
                app_paused = False
                previous_frame_time = time.time()
                set_status("App resumed")
                continue

            if event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode((max(640, event.w), max(480, event.h)), pygame.RESIZABLE)
                recalculate_all_elements(*screen.get_size())
                continue

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                touch_mode = False
                process_pointer_down(event.pos[0], event.pos[1], source="mouse")

            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                touch_mode = False
                process_pointer_up(event.pos[0], event.pos[1], source="mouse")

            if event.type == pygame.MOUSEMOTION:
                touch_mode = False
                process_pointer_motion(event.pos[0], event.pos[1], bool(event.buttons[0]), source="mouse")

            if event.type == pygame.FINGERDOWN:
                finger_pressed = True
                touch_mode = True
                GLOBAL_STORE["is_mobile"] = True
                touch_x = int(event.x * current_width)
                touch_y = int(event.y * current_height)
                if input_manager and hasattr(input_manager, "normalize_event"):
                    mapped = input_manager.normalize_event(event, current_width, current_height)
                    if isinstance(mapped, dict):
                        touch_x = int(mapped.get("x", touch_x))
                        touch_y = int(mapped.get("y", touch_y))
                process_pointer_down(touch_x, touch_y, source="touch")

            if event.type == pygame.FINGERUP:
                finger_pressed = False
                touch_mode = True
                GLOBAL_STORE["is_mobile"] = True
                touch_x = int(event.x * current_width)
                touch_y = int(event.y * current_height)
                if input_manager and hasattr(input_manager, "normalize_event"):
                    mapped = input_manager.normalize_event(event, current_width, current_height)
                    if isinstance(mapped, dict):
                        touch_x = int(mapped.get("x", touch_x))
                        touch_y = int(mapped.get("y", touch_y))
                process_pointer_up(touch_x, touch_y, source="touch")

            if event.type == pygame.FINGERMOTION:
                touch_mode = True
                GLOBAL_STORE["is_mobile"] = True
                touch_x = int(event.x * current_width)
                touch_y = int(event.y * current_height)
                if input_manager and hasattr(input_manager, "normalize_event"):
                    mapped = input_manager.normalize_event(event, current_width, current_height)
                    if isinstance(mapped, dict):
                        touch_x = int(mapped.get("x", touch_x))
                        touch_y = int(mapped.get("y", touch_y))
                process_pointer_motion(touch_x, touch_y, finger_pressed, source="touch")

            if event.type == pygame.KEYDOWN:
                if edit_mode.value and inspector.handle_text_input(event, selected_element.value, lambda: build_runtime_tree()):
                    continue

                mods = pygame.key.get_mods()
                ctrl_pressed = (mods & pygame.KMOD_CTRL) != 0

                if event.key == pygame.K_ESCAPE or (ctrl_pressed and event.key == pygame.K_q):
                    pygame.quit()
                    return

                if ctrl_pressed and event.key == pygame.K_e:
                    toggle_edit_mode()

                if ctrl_pressed and event.key == pygame.K_s:
                    save_design(design_path)

                if ctrl_pressed and event.key == pygame.K_r:
                    reload_current_layout()

                if ctrl_pressed and event.key == pygame.K_z:
                    restore_latest_snapshot()

                if event.key == pygame.K_F3:
                    profiler_visible = not profiler_visible

            if event.type == pygame.KEYDOWN and focused_id.value == creator_console_id and edit_mode.value:
                current_prompt = str(GLOBAL_STORE.get("ai_prompt_input", ""))
                if event.key == pygame.K_RETURN:
                    submit_ai_design_prompt(current_prompt)
                elif event.key == pygame.K_BACKSPACE:
                    GLOBAL_STORE["ai_prompt_input"] = current_prompt[:-1]
                elif event.unicode and event.key != pygame.K_RETURN:
                    GLOBAL_STORE["ai_prompt_input"] = current_prompt + event.unicode

            if event.type == pygame.KEYDOWN and focused_id.value is not None and not edit_mode.value:
                if focused_id.value == "main_input":
                    current_text = str(GLOBAL_STORE.get("input_text", ""))
                    if event.key == pygame.K_BACKSPACE:
                        GLOBAL_STORE["input_text"] = current_text[:-1]
                        set_node_text("main_input", GLOBAL_STORE["input_text"])
                        build_runtime_tree()
                    elif event.unicode:
                        GLOBAL_STORE["input_text"] = current_text + event.unicode
                        set_node_text("main_input", GLOBAL_STORE["input_text"])
                        build_runtime_tree()

        if active_press["active"] and not active_press["moved"] and not active_press["consumed"]:
            elapsed = time.time() - active_press["start_time"]
            if elapsed >= touch_long_press_seconds:
                active_press["consumed"] = True
                pressed_id = active_press["area"].get("id") if active_press["area"] else None
                if not edit_mode.value:
                    edit_mode.set_value(True)
                if pressed_id:
                    selected_id.set_value(pressed_id)
                set_status("Long press: selection mode")
                call_plugin_hook(active_press["area"].get("plugin_hook") if active_press["area"] else None, "long_press", active_press["area"].get("node") if active_press["area"] else None)

        if app_paused:
            clock.tick(5)
            continue

        active_theme = THEMES.get(str(GLOBAL_STORE.get("theme", "light")), THEMES["light"])
        background_override = GLOBAL_STORE.get("background_override")
        active_background = tuple(background_override) if isinstance(background_override, (list, tuple)) and len(background_override) == 3 else active_theme["background"]
        state_context = {
            "counter": GLOBAL_STORE.get("counter", 0),
            "counter_value": GLOBAL_STORE.get("counter_value", GLOBAL_STORE.get("counter", 0)),
            "input_text": GLOBAL_STORE.get("input_text", ""),
            "theme": GLOBAL_STORE.get("theme", "light"),
            "current_screen": state.current_screen.value,
            "cpu": GLOBAL_STORE.get("cpu", 0),
            "ram": GLOBAL_STORE.get("ram", 0),
            "time": GLOBAL_STORE.get("time", "--:--:--"),
        }
        screen.fill(active_background)
        if edit_mode.value:
            draw_edit_grid(screen, current_width, current_height)

        # Measure in design-space, then convert to screen-space for centering.
        ui_width, _ui_height = renderer.render_tree(
            json_tree,
            x=0,
            y=0,
            focused_id=focused_id.value,
            current_theme=str(GLOBAL_STORE.get("theme", "light")),
            edit_mode=edit_mode.value,
            hovered_id=hovered_id.value,
            selected_id=selected_id.value,
            data_context=state_context,
            scale_states=scale_states,
        )
        screen.fill(active_background)
        if edit_mode.value:
            draw_edit_grid(screen, current_width, current_height)

        ui_width_scaled = renderer._scale_x(ui_width)
        safe_left = SAFE_MARGIN
        safe_top = SAFE_TOP_MARGIN
        safe_right = current_width - SAFE_MARGIN
        safe_bottom = current_height - SAFE_MARGIN
        if edit_mode.value:
            safe_right = min(safe_right, inspector.panel_rect.left - SAFE_MARGIN)

        safe_width = max(1, safe_right - safe_left)
        ui_start_x_pixels = safe_left + max(0, (safe_width - ui_width_scaled) // 2)
        ui_start_x_pixels = max(safe_left, min(ui_start_x_pixels, safe_right - max(1, ui_width_scaled)))
        ui_start_y_pixels = max(safe_top, current_height // 20)
        ui_start_y_pixels = min(ui_start_y_pixels, safe_bottom)
        ui_start_x = renderer._unscale_x(ui_start_x_pixels)
        ui_start_y = renderer._unscale_y(ui_start_y_pixels)

        renderer.render_tree(
            json_tree,
            x=ui_start_x,
            y=ui_start_y,
            focused_id=focused_id.value,
            current_theme=str(GLOBAL_STORE.get("theme", "light")),
            edit_mode=edit_mode.value,
            hovered_id=hovered_id.value,
            selected_id=selected_id.value,
            data_context=state_context,
            scale_states=scale_states,
        )

        particle_system = getattr(plugin_module, "PARTICLE_SYSTEM", None) if plugin_module else None
        if particle_system is not None:
            update_fn = getattr(particle_system, "update", None)
            draw_fn = getattr(particle_system, "draw", None)
            if callable(update_fn):
                update_fn(delta_time)
            if callable(draw_fn):
                draw_fn(screen)

        if edit_mode.value:
            creator_width_px = max(320, current_width - 48)
            creator_x = renderer._unscale_x(24)
            creator_y = renderer._unscale_y(current_height - 62)
            creator_width = renderer._unscale_x(creator_width_px)
            creator_height = renderer._unscale_y(40)
            creator_node = {
                "type": "TextInput",
                "id": creator_console_id,
                "text": str(GLOBAL_STORE.get("ai_prompt_input", "")),
                "style": {
                    "width": int(creator_width),
                    "height": int(creator_height),
                    "border_radius": 10,
                    "background_color_type": "button",
                    "focus_border_color_type": "accent",
                    "blur_border_color_type": "text",
                    "text_color_type": "text",
                },
                "children": [],
            }
            renderer.render_tree(
                creator_node,
                x=creator_x,
                y=creator_y,
                focused_id=focused_id.value,
                current_theme=str(GLOBAL_STORE.get("theme", "light")),
                edit_mode=edit_mode.value,
                hovered_id=hovered_id.value,
                selected_id=selected_id.value,
                data_context=state_context,
                scale_states=scale_states,
                clear_clickables=False,
            )

            hint_surface = mode_font.render("Creator Console: type a prompt and press Enter", True, active_theme["accent"])
            hint_surface.set_alpha(170)
            screen.blit(hint_surface, (28, current_height - 88))

        if ai_busy:
            pulse = 135 + int(80 * (0.5 + 0.5 * math.sin(time.time() * 5.0)))
            mode_text = "AI IS ARCHITECTING..."
            mode_color = (255, 90, 140)
        else:
            pulse = 185
            mode_text = "MODE: DESIGN" if edit_mode.value else "MODE: VIEW"
            mode_color = (220, 50, 50) if edit_mode.value else (50, 180, 50)

        mode_surface = mode_font.render(mode_text, True, mode_color)
        mode_surface.set_alpha(pulse)
        screen.blit(mode_surface, (12, 12))
        settings_rect = draw_settings_gear(screen, current_width, edit_mode.value)
        inspector.draw(screen, selected_element.value, edit_mode.value, active_theme)

        if time.time() < status_until.value and status_message.value:
            status_color = (70, 70, 70)
            status_surface = mode_font.render(str(status_message.value), True, status_color)
            status_surface.set_alpha(180)
            screen.blit(status_surface, (12, 36))

        if time.time() < scene_fade_until:
            remaining = scene_fade_until - time.time()
            alpha_ratio = max(0.0, min(1.0, remaining / scene_fade_duration))
            fade_alpha = int(255 * alpha_ratio)
            fade_layer = pygame.Surface((current_width, current_height), pygame.SRCALPHA)
            fade_layer.fill((0, 0, 0, fade_alpha))
            screen.blit(fade_layer, (0, 0))

        memory_mb = 0.0
        if process_info is not None:
            try:
                memory_mb = float(process_info.memory_info().rss) / (1024.0 * 1024.0)
            except Exception:
                memory_mb = 0.0
        draw_profiler(screen, clock.get_fps(), memory_mb)

        pygame.display.flip()
        clock.tick(60)


if __name__ == "__main__":
    main()