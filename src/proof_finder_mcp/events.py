"""Lightweight in-process event bus for proof-finder-mcp.

Allows the standalone web dashboard (SSE) or custom subscribers to observe live
proof-finder state changes without any host-specific dependency.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

PLUGIN_ID = "proof-finder"

EventCallback = Callable[[dict[str, Any]], None]

_LOCK = threading.Lock()
_SUBSCRIBERS: list[EventCallback] = []


def subscribe(callback: EventCallback) -> Callable[[], None]:
    """Register a callback to receive emitted events; returns an unsubscribe function."""
    with _LOCK:
        _SUBSCRIBERS.append(callback)

    def _unsubscribe() -> None:
        with _LOCK:
            try:
                _SUBSCRIBERS.remove(callback)
            except ValueError:
                pass

    return _unsubscribe


def emit_event(event: str, payload: Optional[dict[str, Any]] = None) -> None:
    """Broadcast a proof-finder event to any registered subscribers."""
    record = {
        "plugin": PLUGIN_ID,
        "event": event,
        "payload": payload or {},
        "timestamp": time.time(),
    }
    with _LOCK:
        subscribers = list(_SUBSCRIBERS)
    for cb in subscribers:
        try:
            cb(record)
        except Exception:
            logger.debug("proof-finder event subscriber failed for %s", event, exc_info=True)
