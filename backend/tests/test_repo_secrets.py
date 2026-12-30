"""Nothing that looks like a live credential is ever committed.

The repository is public: anything committed is published, and stays in the
history even after it is deleted. backend/scripts/secret_scan.py scans every
tracked file (and, in CI, every line each push adds and the whole history) for
the shapes real secrets take; this runs the tree scan in the suite and checks the
scanner itself. Test fixtures that exist to exercise the redaction code are the
only exceptions.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
_spec = importlib.util.spec_from_file_location("secret_scan", REPO / "backend" / "scripts" / "secret_scan.py")
scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scan)
PATTERNS = scan.PATTERNS


def test_no_secret_file_is_tracked():
    bad = [p for p in scan.tracked_files() if scan.FORBIDDEN_NAMES.search(p) and p not in scan.ALLOWED_NAMES]
    assert not bad, f"files that must never be committed: {bad}"


def test_no_tracked_file_holds_a_live_looking_credential():
    found = scan.scan_tree()
    assert not found, "credential-shaped text is committed:\n  " + "\n  ".join(found)


def test_the_scan_would_catch_one():
    sample = "ANGEL_TOTP_SECRET=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP\nMERIDIAN_JWT_SECRET=" + "q" * 40
    assert PATTERNS["broker credential with a value"].search(sample)
    assert PATTERNS["broker credential with a value"].search("ANGEL_API_KEY__OG_REAL_3=aBcD1234")      # one program's own
    assert not PATTERNS["broker credential with a value"].search("ANGEL_API_KEY__OG_REAL_3=")
    assert PATTERNS["dashboard secret with a value"].search(sample)
    assert PATTERNS["dashboard secret with a value"].search("MERIDIAN_DATA_KEY=" + "A" * 43 + "=")
    assert not PATTERNS["dashboard secret with a value"].search("MERIDIAN_JWT_SECRET=$S")
    assert not PATTERNS["dashboard secret with a value"].search("MERIDIAN_JWT_SECRET=")
    assert not PATTERNS["dashboard secret with a value"].search("MERIDIAN_DATA_KEY= /etc/meridian/meridian.env")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=repo,
                          capture_output=True, check=True, text=True).stdout.strip()


def test_a_secret_added_and_deleted_in_one_push_is_still_caught(tmp_path, capsys):
    """The tree scan alone would miss it: the range scan reads every line each commit added."""
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("nothing here\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "notes.md").write_text("MERIDIAN_RELAY_SECRET=" + "z" * 40 + "\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "oops")
    (repo / "notes.md").write_text("gone\n")
    _git(repo, "commit", "-qam", "remove it")
    assert scan.scan_tree(repo) == []
    found = scan.scan_added_lines([f"{base}..HEAD"], repo)
    assert len(found) == 1 and found[0].endswith("notes.md (dashboard secret with a value)")
    assert "z" * 16 not in found[0]
    (repo / "server.pem").write_text("x\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "a key file")
    assert any("server.pem" in f for f in scan.scan_added_lines([f"{base}..HEAD"], repo))


def test_the_command_fails_and_never_prints_the_value(tmp_path, capsys, monkeypatch):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    value = "Q" * 40
    (repo / "x.env.sample").write_text(f"MERIDIAN_JWT_SECRET={value}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "x")
    monkeypatch.setattr(scan, "REPO", repo)
    monkeypatch.setattr(scan, "tracked_files", lambda r=repo: ["x.env.sample"])
    monkeypatch.setattr(scan, "scan_tree", lambda r=repo: [f"x.env.sample:{line} ({kind})" for line, kind in
                                                           scan.scan_text((repo / "x.env.sample").read_text())])
    assert scan.main([]) == 1
    out = capsys.readouterr().out
    assert "x.env.sample:1 (dashboard secret with a value)" in out and value not in out
