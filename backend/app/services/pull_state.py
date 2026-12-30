"""Tiny thread-safe holder for the local-model download progress (written by model_manager)."""

import threading

_lock = threading.Lock()
_state: dict = {"model": None, "percent": None, "error": None}


def update(**values) -> None:
    with _lock:
        _state.update(values)


def snapshot() -> dict:
    with _lock:
        return dict(_state)


def reset() -> None:
    with _lock:
        _state.update({"model": None, "percent": None, "error": None})
