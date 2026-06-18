"""Global lock — scheduled and manual pipelines must not run concurrently."""

from __future__ import annotations

import threading

_lock = threading.Lock()
_holder: str | None = None


def try_acquire_pipeline(holder: str) -> bool:
    """Try to start a pipeline run. Returns False if one is already active."""
    global _holder
    if not _lock.acquire(blocking=False):
        return False
    _holder = holder
    return True


def release_pipeline(holder: str) -> None:
    """Release the pipeline lock after a run finishes."""
    global _holder
    if _holder != holder:
        return
    _holder = None
    _lock.release()
    from applypilot.llm import apply_pending_reset

    apply_pending_reset()


def is_pipeline_active() -> bool:
    return _lock.locked()


def pipeline_holder() -> str | None:
    return _holder
