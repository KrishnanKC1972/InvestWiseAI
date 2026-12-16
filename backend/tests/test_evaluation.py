from __future__ import annotations

import runpy
from pathlib import Path


def test_golden_evaluation_passes():
    path = Path(__file__).resolve().parent.parent / "evaluation" / "run_eval.py"
    namespace = runpy.run_path(str(path))
    assert namespace["main"]() == 0
