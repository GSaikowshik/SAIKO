import json


class State:
	def __init__(self, value):
		self.value = value
		self.listeners = []

	def set_value(self, new_value):
		self.value = new_value
		for listener in list(self.listeners):
			listener()


class SaikoWidget:
	def __init__(self, **style):
		self.width = style.get("width")
		self.height = style.get("height")
		self.background_color = style.get("background_color")
		self.style = dict(style)
		self.children = []

	def add_child(self, child):
		self.children.append(child)

	def remove_child(self, child):
		self.children.remove(child)

	def clear_children(self):
		self.children.clear()

	def _render_children(self):
		rendered_children = []
		for child in self.children:
			if hasattr(child, "render"):
				rendered_children.append(child.render())
			else:
				rendered_children.append(str(child))
		return rendered_children

	def render(self):
		return {
			"type": self.__class__.__name__,
			"style": self.style,
			"children": self._render_children(),
		}

	def to_json(self):
		return json.dumps(self.render(), indent=2)


class Column(SaikoWidget):
	def __init__(self, children=None, **style):
		super().__init__(**style)
		for child in children or []:
			self.add_child(child)

	def render(self):
		return {
			"type": "Column",
			"style": self.style,
			"children": self._render_children(),
		}


class Row(SaikoWidget):
	def __init__(self, children=None, **style):
		super().__init__(**style)
		for child in children or []:
			self.add_child(child)

	def render(self):
		return {
			"type": "Row",
			"style": self.style,
			"children": self._render_children(),
		}


class Container(SaikoWidget):
	def __init__(self, child=None, **style):
		super().__init__(**style)
		if child is not None:
			self.add_child(child)

	def render(self):
		return {
			"type": "Container",
			"style": self.style,
			"children": self._render_children(),
		}


class Text(SaikoWidget):
	def __init__(self, text, **style):
		super().__init__(**style)
		self.text = text
		if isinstance(text, State) and self.render not in text.listeners:
			text.listeners.append(self.render)

	def _resolved_text(self):
		if isinstance(self.text, State):
			return self.text.value
		return self.text

	def render(self):
		return {
			"type": "Text",
			"style": self.style,
			"text": self._resolved_text(),
			"children": self._render_children(),
		}

	def to_json(self):
		return json.dumps(self.render(), indent=2)


class Button(SaikoWidget):
	def __init__(self, text, on_click, **style):
		super().__init__(**style)
		self.text = text
		self.on_click = on_click

	def click(self):
		if callable(self.on_click):
			self.on_click()

	def render(self):
		callback_name = None
		if callable(self.on_click):
			callback_name = getattr(self.on_click, "__name__", "anonymous")

		return {
			"type": "Button",
			"style": self.style,
			"text": self.text,
			"on_click": callback_name,
			"children": self._render_children(),
		}

	def to_json(self):
		return json.dumps(self.render(), indent=2)
