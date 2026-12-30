#!/usr/bin/env python3
"""Secret scanning for this public repository, in CI and by hand. Standard library only.

    python backend/scripts/secret_scan.py                  # every tracked file, as it is now
    python backend/scripts/secret_scan.py --range A..B     # every line added by the commits in A..B
    python backend/scripts/secret_scan.py --history        # every line ever added, whole history

A credential committed and deleted again in the same push is still published (it is in
the history), which is why CI also scans the lines each push adds. The patterns are the
shapes real secrets take: private keys, bot and cloud tokens, a broker credential or a
dashboard secret given a value, a password hash. Findings name the file, line or commit
and the kind: never the value. Exit status 1 when anything is found.

tests/test_repo_secrets.py runs the tree scan in the test suite and checks the patterns.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent

PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Telegram bot token": re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b"),
    "AWS access key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b"),
    "Slack token": re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "AI provider API key": re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}"),
    "broker credential with a value": re.compile(
        r"""\bANGEL_(?:API_KEY|CLIENT_ID|PASSWORD|TOTP_SECRET)(?:__\w+)?[ \t]*[:=][ \t]*["']?[A-Za-z0-9]{4,}"""),
    "dashboard secret with a value": re.compile(
        r"""\bMERIDIAN_(?:JWT_SECRET|PASSWORD_HASH|RELAY_SECRET|SESSION_SECRET|BACKUP_PASSPHRASE|TELEGRAM_BOT_TOKEN"""
        r"""|DATA_KEY)[ \t]*[:=][ \t]*["']?(?!\$|<|\{|/)[A-Za-z0-9+/=_.$-]{16,}"""),
    "PBKDF2 password hash": re.compile(r"pbkdf2_sha256\$\d+\$[A-Za-z0-9+/=]{16,}\$[A-Za-z0-9+/=]{32,}"),
}

# Files whose job is to hold made-up credentials (they test the redaction, the
# credential-setting script and this scanner), and this file, which holds the patterns.
FIXTURES = {
    "backend/tests/test_code_redact.py",
    "backend/tests/test_set_angel_credentials.py",
    "backend/tests/test_repo_secrets.py",
    "backend/scripts/secret_scan.py",
}
# Never committed at all, whatever they hold.
FORBIDDEN_NAMES = re.compile(r"(^|/)(\.env(\.[^/]*)?|[^/]*\.(pem|key|p12|pfx)|id_(rsa|ed25519|ecdsa)|meridian\.env)$")
ALLOWED_NAMES = {"frontend/.env.example", "backend/deploy/meridian.env.example"}
MAX_BYTES = 2_000_000
# Old commits whose matches were reviewed and are test-only values, never real credentials
# (a CI run's throwaway relay value; the RFC 4648 example "Hello!" seed in a test; the relay
# value of the local test copy that SECURITY.md describes). They stay
# in the history; listing them keeps the full-history scan meaningful for everything else.
REVIEWED = {
    "515121fac3b6 .github/workflows/ci.yml (dashboard secret with a value)",
    "a6a874379f2c backend/tests/test_fortress.py (broker credential with a value)",
    "d1f9b5ed3e7d SECURITY.md (dashboard secret with a value)",
}


def _git(*args: str, repo: Path = REPO) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True).stdout.decode("utf-8", "replace")


def tracked_files(repo: Path = REPO) -> list[str]:
    return [p for p in _git("ls-files", "-z", repo=repo).split("\0") if p]


def scan_text(text: str) -> list[tuple[int, str]]:
    """(line, kind) for every match: never the matched text."""
    out = []
    for kind, rx in PATTERNS.items():
        for m in rx.finditer(text):
            out.append((text.count("\n", 0, m.start()) + 1, kind))
    return out


def scan_tree(repo: Path = REPO) -> list[str]:
    found = []
    for rel in tracked_files(repo):
        if FORBIDDEN_NAMES.search(rel) and rel not in ALLOWED_NAMES:
            found.append(f"{rel} (a file that must never be committed)")
        if rel in FIXTURES:
            continue
        path = repo / rel
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue          # binary: icons and the like
        found += [f"{rel}:{line} ({kind})" for line, kind in scan_text(text)]
    return found


def scan_added_lines(rev_args: list[str], repo: Path = REPO) -> list[str]:
    """Every line added by the given commits (``git log -p``), outside the fixtures."""
    log = _git("log", "-p", "--no-color", "--no-renames", "--format=@@commit %H", *rev_args, repo=repo)
    found, commit, path = [], "?", None
    for line in log.splitlines():
        if line.startswith("@@commit "):
            commit = line.split(" ", 1)[1][:12]
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and not line.startswith("+++") and path:
            if path in FIXTURES:
                continue
            if FORBIDDEN_NAMES.search(path) and path not in ALLOWED_NAMES:
                found.append(f"{commit} {path} (a file that must never be committed)")
                path = None
                continue
            for _, kind in scan_text(line[1:]):
                found.append(f"{commit} {path} ({kind})")
    return sorted(set(found) - REVIEWED)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--range", help="scan the lines added by these commits, e.g. origin/main..HEAD")
    g.add_argument("--history", action="store_true", help="scan every line ever added on this branch")
    args = ap.parse_args(argv)
    if args.history:
        found, what = scan_added_lines(["HEAD"]), "the whole history"
    elif args.range:
        found, what = scan_added_lines([args.range]), f"the commits in {args.range}"
    else:
        found, what = scan_tree(), "every tracked file"
    if found:
        print(f"credential-shaped text in {what}:")
        for f in found:
            print(f"  {f}")
        print("Rotate the credential first (it is published), then remove it.")
        return 1
    print(f"no credential-shaped text in {what}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
