"""The OMS prototype stays out of trading (ADR 0001): nothing live imports it, and it
imports nothing that could reach a broker, the network or a running program."""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
OMS = BACKEND / "oms"

# What the prototype may never import: broker and network clients, and the modules that
# start, stop or signal real programs.
FORBIDDEN = ("requests", "httpx", "urllib", "http", "socket", "ssl", "aiohttp", "websocket", "websockets",
             "smartapi", "SmartApi", "pyotp", "subprocess", "multiprocessing",
             "engine", "app.supervisor", "app.fleet", "app.scheduler", "app.programs", "app.program_control",
             "app.child_env", "app.angel_after_close", "app.config", "app.main")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out.add(node.module)
    return out


def test_nothing_in_the_live_tree_imports_the_oms():
    offenders = []
    for top in ("app", "engine", "shared", "scripts", "deploy"):
        for py in (BACKEND / top).rglob("*.py"):
            if any(m == "oms" or m.startswith("oms.") for m in _imports(py)):
                offenders.append(str(py.relative_to(BACKEND)))
    assert offenders == []


def test_the_oms_imports_nothing_that_reaches_a_broker_or_a_program():
    files = list(OMS.rglob("*.py"))
    assert files
    for py in files:
        for mod in _imports(py):
            bad = [f for f in FORBIDDEN if mod == f or mod.startswith(f + ".")]
            assert not bad, f"{py.name} imports {mod}"


def test_the_oms_reads_no_credentials_or_environment():
    for py in OMS.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for needle in ("os.environ", "getenv", "meridian.env", "ANGEL_", "totp", "api_key"):
            assert needle not in text, f"{py.name} mentions {needle}"


def test_risk_limits_have_no_defaults():
    from oms.risk import RiskConfig

    assert all(f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
               for f in dataclasses.fields(RiskConfig))


def test_the_package_says_it_is_paper_only():
    import oms

    assert oms.PAPER_ONLY is True
    from oms import paper

    brokers = [n for n in dir(paper) if n.endswith("Broker")]
    assert brokers == ["PaperBroker"]
