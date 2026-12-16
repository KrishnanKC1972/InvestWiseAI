"""LangSmith observability helpers.

LangSmith tracing is optional. When ``LANGSMITH_API_KEY`` / ``LANGCHAIN_API_KEY``
is configured, agent runs, node executions, tool calls, LLM calls, AgenticRAG
retrieval/synthesis and evaluation experiments are sent to LangSmith. When no key
is configured, every helper is a safe no-op so local tests and deterministic mode
work unchanged.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from ..config import settings

logger = logging.getLogger("investwise.observability")

_CLIENT_LOCK = threading.Lock()
_CLIENT: Any = None


def langsmith_enabled() -> bool:
    return bool(settings.langsmith_api_key)


def get_langsmith_client() -> Any:
    """Return a cached LangSmith Client, or None when not configured/unavailable."""
    global _CLIENT
    if not langsmith_enabled():
        return None
    if _CLIENT is None:
        with _CLIENT_LOCK:
            if _CLIENT is None:
                try:
                    from langsmith import Client

                    # Standard LangChain/LangSmith environment variables for automatic
                    # runnable tracing in addition to the explicit spans below.
                    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
                    os.environ.setdefault("LANGCHAIN_API_KEY", settings.langsmith_api_key)
                    os.environ.setdefault("LANGSMITH_API_KEY", settings.langsmith_api_key)
                    os.environ.setdefault("LANGCHAIN_PROJECT", settings.langsmith_project)
                    os.environ.setdefault("LANGSMITH_PROJECT", settings.langsmith_project)
                    os.environ.setdefault("LANGCHAIN_ENDPOINT", settings.langsmith_endpoint)
                    os.environ.setdefault("LANGSMITH_ENDPOINT", settings.langsmith_endpoint)
                    _CLIENT = Client(
                        api_key=settings.langsmith_api_key,
                        api_url=settings.langsmith_endpoint,
                    )
                except Exception as exc:  # pragma: no cover - depends on optional service
                    logger.warning("langsmith_client_unavailable: %s", type(exc).__name__)
                    return None
    return _CLIENT


@dataclass
class TraceSpan:
    """Small wrapper around a LangSmith run, usable as a no-op when disabled."""

    _run: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)
    _outputs: dict[str, Any] | None = None
    _error: str | None = None

    @property
    def run_id(self) -> str | None:
        if self._run is None:
            return None
        value = getattr(self._run, "id", None)
        return str(value) if value is not None else None

    @property
    def url(self) -> str | None:
        if self._run is None:
            return None
        try:
            return self._run.get_url()
        except Exception:
            return None

    def add_metadata(self, **values: Any) -> None:
        self.metadata.update(values)
        if self._run is not None:
            try:
                self._run.metadata.update(values)
            except Exception:
                pass

    def add_outputs(self, outputs: dict[str, Any]) -> None:
        self._outputs = {**(self._outputs or {}), **outputs}

    def end(self, outputs: dict[str, Any] | None = None, error: str | None = None) -> None:
        if outputs is not None:
            self.add_outputs(outputs)
        if error is not None:
            self._error = error


def _finish_run(span: TraceSpan, run: Any, cm: Any, exc: BaseException | None) -> None:
    if run is None:
        return
    try:
        if span.metadata:
            run.metadata.update(span.metadata)
        if exc is not None:
            run.end(error=f"{type(exc).__name__}: {exc}")
        elif span._outputs is not None or span._error is not None:
            run.end(outputs=span._outputs, error=span._error)
    except Exception as finish_exc:  # pragma: no cover - optional service
        logger.warning("langsmith_run_finish_failed: %s", type(finish_exc).__name__)
    if cm is not None:
        try:
            if exc is None:
                cm.__exit__(None, None, None)
            else:
                cm.__exit__(type(exc), exc, exc.__traceback__)
        except Exception as exit_exc:  # pragma: no cover
            logger.warning("langsmith_run_exit_failed: %s", type(exit_exc).__name__)


@contextmanager
def trace_run(
    name: str,
    run_type: str = "chain",
    *,
    inputs: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    project_name: str | None = None,
    reference_example_id: str | None = None,
) -> Iterator[TraceSpan]:
    """Trace a unit of work in LangSmith; no-op when LangSmith is not configured."""
    span = TraceSpan(metadata=dict(metadata or {}))
    run = None
    cm = None
    client = get_langsmith_client()
    if client is not None:
        try:
            from langsmith import trace

            cm = trace(
                name,
                run_type=run_type,
                inputs=inputs or {},
                metadata=metadata or {},
                tags=tags or [],
                client=client,
                project_name=project_name or settings.langsmith_project,
                reference_example_id=reference_example_id,
            )
            run = cm.__enter__()
            span._run = run
        except Exception as exc:  # pragma: no cover - never break the app on tracing
            logger.warning("langsmith_trace_start_failed run=%s error=%s", name, type(exc).__name__)
            run = None
            cm = None
            span._run = None

    exc: BaseException | None = None
    try:
        yield span
    except BaseException as caught:
        exc = caught
        span.end(error=f"{type(caught).__name__}: {caught}")
        raise
    finally:
        span.end() if exc is None else None
        _finish_run(span, run, cm, exc)
