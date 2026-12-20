"""No read endpoint does its work on the event loop.

An ``async def`` route that never awaits runs start to finish on the API's one event loop: while it
reads the database or builds a statement PDF, every other request waits, the stop button and the
emergency stop included. Forty-eight such reads (the algorithm list the desk polls every 10 s, the
option chain every 15 s, reliability over 5,000 trades, fund analytics, statement PDFs) were moved to
plain ``def`` (20 Dec 2026), which FastAPI runs on worker threads. Actions keep their own shape.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROUTERS = Path(__file__).resolve().parents[1] / "app" / "routers"

# Answer from constants or memory in microseconds: a worker thread would cost more than the work.
CHEAP = {"gate_catalogue", "passkeys_available", "slo"}


def _blocking_reads() -> list[str]:
    found = []
    for path in sorted(ROUTERS.glob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(node, ast.AsyncFunctionDef) or node.name in CHEAP:
                continue
            if not any(isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "get" for d in node.decorator_list):
                continue
            if not any(isinstance(n, (ast.Await, ast.AsyncFor, ast.AsyncWith)) for n in ast.walk(node)):
                found.append(f"{path.name}:{node.lineno} {node.name}")
    return found


def test_no_read_route_runs_its_work_on_the_event_loop():
    blocking = _blocking_reads()
    assert not blocking, (
        "these GET routes are `async def` but never await, so their work blocks every other request; "
        "make them plain `def` (or await their work in asyncio.to_thread): " + ", ".join(blocking)
    )


def test_the_check_would_catch_one(tmp_path, monkeypatch):
    (tmp_path / "x.py").write_text('@router.get("/x")\nasync def x():\n    return {"rows": db.rows()}\n')
    monkeypatch.setattr(sys.modules[__name__], "ROUTERS", tmp_path)
    assert _blocking_reads() == ["x.py:2 x"]
