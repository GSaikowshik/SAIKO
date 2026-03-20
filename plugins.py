from __future__ import annotations

from typing import Any
from datetime import datetime
import json
import os
import time
import random
import urllib.request
import urllib.error
import pygame
import threading

try:
    import psutil  # type: ignore
except Exception:
    psutil = None


class ParticleSystem:
    def __init__(self) -> None:
        self.particles: list[dict[str, Any]] = []

    def emit_sparkles(self, x: float, y: float, color: tuple[int, int, int], count: int = 15) -> None:
        for _ in range(count):
            self.particles.append(
                {
                    "x": float(x),
                    "y": float(y),
                    "vx": random.uniform(-140.0, 140.0),
                    "vy": random.uniform(-170.0, -40.0),
                    "lifetime": random.uniform(0.35, 0.8),
                    "max_lifetime": 0.8,
                    "size": random.randint(2, 5),
                    "color": tuple(color),
                }
            )

    def update(self, dt: float) -> None:
        alive: list[dict[str, Any]] = []
        gravity = 320.0
        for particle in self.particles:
            particle["lifetime"] -= dt
            if particle["lifetime"] <= 0:
                continue

            particle["vy"] += gravity * dt
            particle["x"] += particle["vx"] * dt
            particle["y"] += particle["vy"] * dt
            alive.append(particle)

        self.particles = alive

    def draw(self, surface: pygame.Surface) -> None:
        for particle in self.particles:
            life_ratio = max(0.0, min(1.0, particle["lifetime"] / particle["max_lifetime"]))
            color = tuple(max(0, min(255, int(channel * life_ratio))) for channel in particle["color"])
            pygame.draw.circle(surface, color, (int(particle["x"]), int(particle["y"])), int(particle["size"]))


PARTICLE_SYSTEM = ParticleSystem()


class LiveShareClient:
    def __init__(self) -> None:
        self._ws = None
        self._session_id = ""
        self._relay_url = "wss://echo.websocket.events"
        self._lock = threading.Lock()

    def connect(self, session_id: str, relay_url: str | None = None) -> dict[str, Any]:
        cleaned_session = str(session_id or "").strip()
        if not cleaned_session:
            return {"ok": False, "error": "Session ID is required"}

        target_url = str(relay_url or self._relay_url).strip()
        if not target_url:
            return {"ok": False, "error": "Relay URL is required"}

        try:
            import websocket  # type: ignore
        except Exception:
            return {
                "ok": False,
                "error": "Install websocket-client to enable Live Share",
            }

        with self._lock:
            try:
                if self._ws is not None:
                    try:
                        self._ws.close()
                    except Exception:
                        pass
                self._ws = websocket.create_connection(target_url, timeout=5)
                self._session_id = cleaned_session
                self._relay_url = target_url
            except Exception as exc:
                self._ws = None
                self._session_id = ""
                return {"ok": False, "error": str(exc)}

        return {
            "ok": True,
            "session_id": self._session_id,
            "relay_url": self._relay_url,
        }

    def send_json(self, design_json: str) -> dict[str, Any]:
        payload = str(design_json or "")
        if not payload:
            return {"ok": False, "error": "Empty payload"}

        with self._lock:
            if self._ws is None or not self._session_id:
                return {"ok": False, "error": "Not connected"}

            message = {
                "type": "design_sync",
                "session_id": self._session_id,
                "timestamp": datetime.now().isoformat(),
                "design": payload,
            }

            try:
                self._ws.send(json.dumps(message))
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        return {"ok": True}


LIVE_SHARE = LiveShareClient()


class InputManager:
    def normalize_event(self, event: Any, screen_width: int, screen_height: int) -> dict[str, Any] | None:
        event_type = getattr(event, "type", None)

        if event_type == pygame.FINGERDOWN:
            return {
                "kind": "pointer_down",
                "source": "touch",
                "x": int(float(getattr(event, "x", 0.0)) * int(screen_width)),
                "y": int(float(getattr(event, "y", 0.0)) * int(screen_height)),
            }

        if event_type == pygame.FINGERUP:
            return {
                "kind": "pointer_up",
                "source": "touch",
                "x": int(float(getattr(event, "x", 0.0)) * int(screen_width)),
                "y": int(float(getattr(event, "y", 0.0)) * int(screen_height)),
            }

        if event_type == pygame.FINGERMOTION:
            return {
                "kind": "pointer_motion",
                "source": "touch",
                "x": int(float(getattr(event, "x", 0.0)) * int(screen_width)),
                "y": int(float(getattr(event, "y", 0.0)) * int(screen_height)),
            }

        if event_type == pygame.MOUSEBUTTONDOWN and getattr(event, "button", 0) == 1:
            return {
                "kind": "pointer_down",
                "source": "mouse",
                "x": int(getattr(event, "pos", (0, 0))[0]),
                "y": int(getattr(event, "pos", (0, 0))[1]),
            }

        if event_type == pygame.MOUSEBUTTONUP and getattr(event, "button", 0) == 1:
            return {
                "kind": "pointer_up",
                "source": "mouse",
                "x": int(getattr(event, "pos", (0, 0))[0]),
                "y": int(getattr(event, "pos", (0, 0))[1]),
            }

        if event_type == pygame.MOUSEMOTION:
            pos = getattr(event, "pos", (0, 0))
            return {
                "kind": "pointer_motion",
                "source": "mouse",
                "x": int(pos[0]),
                "y": int(pos[1]),
            }

        return None


INPUT_MANAGER = InputManager()
InputBridge = InputManager
INPUT_BRIDGE = INPUT_MANAGER


class Router:
    def __init__(self) -> None:
        self.max_history = 50
        self.history: list[dict[str, Any]] = []
        self._store: dict[str, Any] = {}
        self._subscriptions: dict[str, list[Any]] = {}
        self._last_values: dict[str, Any] = {}
        self._dispatch_handler = None
        self._scene_handler = None

    def configure(self, store: dict[str, Any], dispatch_handler=None, scene_handler=None) -> None:
        self._store = store if isinstance(store, dict) else {}
        self._dispatch_handler = dispatch_handler
        self._scene_handler = scene_handler

        self.subscribe("is_mobile", self._mobile_observer)
        self.observe_store()

    def _record(self, event: dict[str, Any]) -> None:
        stamped = dict(event)
        stamped["ts"] = datetime.now().isoformat(timespec="seconds")
        self.history.append(stamped)
        if len(self.history) > self.max_history:
            self.history = self.history[-self.max_history :]

    def get_history(self) -> list[dict[str, Any]]:
        return list(self.history)

    def subscribe(self, key: str, callback) -> None:
        if not key or not callable(callback):
            return
        callbacks = self._subscriptions.setdefault(str(key), [])
        if callback not in callbacks:
            callbacks.append(callback)

    def observe_store(self) -> None:
        for key, callbacks in self._subscriptions.items():
            current = self._store.get(key)
            previous = self._last_values.get(key, object())
            if current == previous:
                continue
            self._last_values[key] = current
            for callback in callbacks:
                try:
                    callback(key, current, self._store)
                except Exception:
                    continue

    def _mobile_observer(self, key: str, value: Any, store: dict[str, Any]) -> None:
        store["font_scale_multiplier"] = 1.2 if bool(value) else 1.0

    def switch_scene(self, name: str) -> dict[str, Any]:
        scene_name = str(name or "").strip()
        if not scene_name:
            return {"ok": False, "error": "Scene name required"}

        self._record({"type": "switch_scene", "scene": scene_name})
        if callable(self._scene_handler):
            try:
                return self._scene_handler(scene_name)
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        return {"ok": False, "error": "Scene handler missing"}

    def handle_event(self, action_data: dict[str, Any] | None) -> dict[str, Any]:
        payload = action_data if isinstance(action_data, dict) else {}
        event_kind = str(payload.get("kind", "unknown"))
        event_name = str(payload.get("name", ""))
        self._record(
            {
                "type": "event",
                "kind": event_kind,
                "name": event_name,
                "source": payload.get("source", "unknown"),
                "node_id": payload.get("node_id", ""),
            }
        )

        self.observe_store()

        if event_kind == "scene" or str(payload.get("type", "")).upper() == "SCENE":
            return self.switch_scene(str(payload.get("scene", event_name)))

        if callable(self._dispatch_handler):
            try:
                self._dispatch_handler(payload)
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        self.observe_store()
        return {"ok": True}


ROUTER = Router()


def emit_sparkles(x: float, y: float, color: tuple[int, int, int]) -> None:
    PARTICLE_SYSTEM.emit_sparkles(x, y, color)


def live_share_connect(session_id: str, relay_url: str | None = None) -> dict[str, Any]:
    relay = relay_url or os.getenv("SAIKO_LIVE_SHARE_URL", "wss://echo.websocket.events")
    return LIVE_SHARE.connect(session_id=session_id, relay_url=relay)


def live_share_send(design_json: str) -> dict[str, Any]:
    return LIVE_SHARE.send_json(design_json)


def get_system_stats() -> dict[str, Any]:
    try:
        if psutil is None:
            raise RuntimeError("psutil unavailable")

        cpu = float(psutil.cpu_percent(interval=0.1))
        ram = float(psutil.virtual_memory().percent)
        return {
            "cpu": int(round(cpu)),
            "ram": int(round(ram)),
            "time": datetime.now().strftime("%H:%M:%S"),
        }
    except Exception:
        return {
            "cpu": "N/A",
            "ram": "N/A",
            "time": "Mobile Mode",
        }


def on_button_click(state: dict[str, Any]) -> None:
    store = state.get("store", {})
    interactions = store.setdefault("_interactions", 0)
    store["_interactions"] = interactions + 1


def on_dark_mode_toggle(state: dict[str, Any]) -> None:
    store = state.get("store", {})
    store["_last_theme_toggle_event"] = state.get("interaction", "click")


def save_snapshot(design_path: str = "design.json") -> dict[str, Any]:
    try:
        if not os.path.exists(design_path):
            return {"ok": False, "error": f"Design file not found: {design_path}"}

        history_dir = os.path.join(os.path.dirname(os.path.abspath(design_path)), "history")
        os.makedirs(history_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        snapshot_name = f"design_{timestamp}.json"
        snapshot_path = os.path.join(history_dir, snapshot_name)

        suffix = 1
        while os.path.exists(snapshot_path):
            snapshot_name = f"design_{timestamp}_{suffix}.json"
            snapshot_path = os.path.join(history_dir, snapshot_name)
            suffix += 1

        with open(design_path, "r", encoding="utf-8") as source:
            payload = source.read()
        with open(snapshot_path, "w", encoding="utf-8") as target:
            target.write(payload)

        return {"ok": True, "path": snapshot_path}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def cycle_theme(store: dict[str, Any]) -> None:
    palette = [
        (0, 0, 0),        # Black
        (0, 0, 128),      # Navy
        (64, 64, 64),     # DarkGrey
        (128, 0, 0),      # Maroon
    ]
    names = ["Black", "Navy", "DarkGrey", "Maroon"]

    current_index = int(store.get("theme_cycle_index", -1))
    next_index = (current_index + 1) % len(palette)
    store["theme_cycle_index"] = next_index
    store["background_override"] = list(palette[next_index])
    store["theme_cycle_name"] = names[next_index]


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("LLM returned empty response")

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    first = text.find("{")
    last = text.rfind("}")
    if first == -1 or last == -1 or last <= first:
        raise ValueError("No valid JSON object found in AI response")

    snippet = text[first : last + 1]
    parsed = json.loads(snippet)
    if not isinstance(parsed, dict):
        raise ValueError("AI response JSON must be an object")
    return parsed


def _openai_chat(prompt_text: str, current_design: str) -> str:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")

    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    system_instruction = (
        "You are a Senior UI Designer. Return ONLY a valid JSON string that follows the "
        "SAIKO schema. Do not include markdown or explanations."
    )
    user_prompt = (
        "Design request:\n"
        f"{prompt_text}\n\n"
        "Current design.json:\n"
        f"{current_design}\n"
    )

    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_prompt},
        ],
    }

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=60) as response:
        raw = response.read().decode("utf-8")
    parsed = json.loads(raw)
    return str(parsed["choices"][0]["message"]["content"])


def _gemini_generate(prompt_text: str, current_design: str) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")

    configured_model = os.getenv("GEMINI_MODEL", "").strip()
    candidate_models = [
        configured_model,
        "gemini-2.0-flash",
        "gemini-1.5-flash",
        "gemini-1.5-pro",
    ]
    candidate_models = [m for m in candidate_models if m]
    system_instruction = (
        "You are a Senior UI Designer. Return ONLY a valid JSON string that follows the "
        "SAIKO schema. Do not include markdown or explanations."
    )
    prompt = (
        f"{system_instruction}\n\n"
        "Design request:\n"
        f"{prompt_text}\n\n"
        "Current design.json:\n"
        f"{current_design}\n"
    )

    payload = {
        "contents": [
            {
                "parts": [{"text": prompt}],
            }
        ]
    }

    last_error = None
    for model in candidate_models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                raw = response.read().decode("utf-8")
            parsed = json.loads(raw)
            return str(parsed["candidates"][0]["content"]["parts"][0]["text"])
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                last_error = f"Model not found: {model}"
                continue

            details = ""
            try:
                details = exc.read().decode("utf-8")
            except Exception:
                details = str(exc)
            raise RuntimeError(f"Gemini API error ({exc.code}): {details}") from exc

    raise RuntimeError(last_error or "No compatible Gemini model found")


def ask_ai_to_design(prompt_text: str, design_path: str = "design.json") -> dict[str, Any]:
    try:
        with open(design_path, "r", encoding="utf-8") as f:
            current_design = f.read()
    except OSError as exc:
        return {"ok": False, "error": f"Failed to read design: {exc}"}

    retries = 3
    delay_seconds = 5

    def _is_retryable_quota_error(exc: Exception) -> bool:
        if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
            return True

        text = str(exc).upper()
        return "429" in text or "RESOURCE_EXHAUSTED" in text or "QUOTA" in text

    try:
        llm_output = None
        for attempt in range(retries):
            try:
                if os.getenv("OPENAI_API_KEY", "").strip():
                    llm_output = _openai_chat(prompt_text, current_design)
                elif os.getenv("GEMINI_API_KEY", "").strip():
                    llm_output = _gemini_generate(prompt_text, current_design)
                else:
                    return {
                        "ok": False,
                        "error": "No API key found. Set OPENAI_API_KEY or GEMINI_API_KEY.",
                    }
                break
            except Exception as exc:
                if attempt < retries - 1 and _is_retryable_quota_error(exc):
                    time.sleep(delay_seconds)
                    delay_seconds *= 2
                    continue
                raise

        if llm_output is None:
            return {"ok": False, "error": "AI generation failed after retries"}

        new_design = _extract_json_object(llm_output)
        if "type" not in new_design:
            return {"ok": False, "error": "AI returned JSON without root type"}

        snapshot_result = save_snapshot(design_path)
        if not snapshot_result.get("ok"):
            return {
                "ok": False,
                "error": f"Snapshot failed: {snapshot_result.get('error', 'unknown')}",
            }

        with open(design_path, "w", encoding="utf-8") as f:
            json.dump(new_design, f, indent=2)

        return {"ok": True, "path": design_path}

    except (urllib.error.URLError, urllib.error.HTTPError) as exc:
        return {"ok": False, "error": f"Network/API error: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
