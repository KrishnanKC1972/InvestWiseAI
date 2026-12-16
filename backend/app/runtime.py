"""Runtime dependency diagnostics.

A common failure mode is starting the backend with an incomplete virtual
environment. The app can still import (optional providers are guarded), but live
fundamentals silently fail and fall back to synthetic data. Expose the interpreter
and package availability so the UI can explain this instead of showing misleading
research labels.
"""

from __future__ import annotations

import importlib.util
import os
import sys


def module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def runtime_info() -> dict:
    dependencies = {
        "yfinance": module_available("yfinance"),
        "pandas": module_available("pandas"),
        "numpy": module_available("numpy"),
        "openpyxl": module_available("openpyxl"),
        "langgraph": module_available("langgraph"),
        "langchain_core": module_available("langchain_core"),
        "langsmith": module_available("langsmith"),
        "chromadb": module_available("chromadb"),
        "pypdf": module_available("pypdf"),
    }
    core = ("yfinance", "pandas", "numpy", "openpyxl")
    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "virtual_env": sys.prefix,
        "is_venv": sys.prefix != getattr(sys, "base_prefix", sys.prefix),
        "dependencies": dependencies,
        "missing_core": [name for name in core if not dependencies[name]],
    }
