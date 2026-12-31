"""API settings. Every secret comes from the environment — nothing is defaulted
to a usable value, so a misconfigured deploy fails loudly instead of running open.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from engine.config import DB_PATH


def _csv_env(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [x.strip() for x in raw.split(",") if x.strip()]


def _angel_line(value: str) -> str:
    """A word it does not know was meant to change something: then the way it always was, not the quicker one."""
    value = value.strip().lower()
    return "on" if value in ("", "on", "1", "true", "yes") else "paper" if value == "paper" else "off"


@dataclass
class Settings:
    # auth
    jwt_secret: str = field(default_factory=lambda: os.environ.get("MERIDIAN_JWT_SECRET", ""))
    password_hash: str = field(default_factory=lambda: os.environ.get("MERIDIAN_PASSWORD_HASH", ""))
    operator: str = field(default_factory=lambda: os.environ.get("MERIDIAN_OPERATOR", "sehej"))
    # WebAuthn binds a credential to the origin the browser is on. That is the
    # dashboard's domain (Vercel), not this API's — they are different hosts, so
    # it cannot be inferred here and has to be configured.
    rp_id: str = field(default_factory=lambda: os.environ.get("MERIDIAN_RP_ID", ""))
    rp_origin: str = field(default_factory=lambda: os.environ.get("MERIDIAN_RP_ORIGIN", ""))
    token_ttl_min: int = int(os.environ.get("MERIDIAN_TOKEN_TTL_MIN", "720"))
    ws_ticket_ttl_sec: int = int(os.environ.get("MERIDIAN_WS_TICKET_TTL_SEC", "60"))

    # Shared with the dashboard's relay so it can say who is really signing in.
    # Empty disables the feature; see security.client_ip.
    relay_secret: str = field(default_factory=lambda: os.environ.get("MERIDIAN_RELAY_SECRET", "").strip())
    # Refuse a change that arrives without the session's CSRF token (app/security.py). The
    # dashboard's relay always requires it; this makes the API require it as well.
    csrf_required: bool = field(
        default_factory=lambda: os.environ.get("MERIDIAN_CSRF_REQUIRED", "0").strip().lower() in ("1", "true", "yes")
    )
    # In-process rate limits (app/ratelimit.py): "burst/seconds" per address and account.
    # Generous on purpose: a person never meets them, a script hammering the API does.
    rate_auth: str = field(default_factory=lambda: os.environ.get("MERIDIAN_RATE_AUTH", "20/60").strip())
    rate_write: str = field(default_factory=lambda: os.environ.get("MERIDIAN_RATE_WRITE", "120/60").strip())

    # network
    cors_origins: list[str] = field(
        default_factory=lambda: _csv_env("MERIDIAN_CORS_ORIGINS", "http://localhost:3000")
    )

    # engine supervision
    python_bin: str = field(default_factory=lambda: os.environ.get("MERIDIAN_PYTHON", ""))
    backend_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent)
    default_mode: str = field(default_factory=lambda: os.environ.get("MERIDIAN_TRADING_MODE", "paper"))
    autostart_enabled: bool = field(
        default_factory=lambda: os.environ.get("MERIDIAN_AUTOSTART", "1") not in ("0", "false", "no")
    )
    # A staging copy of the desk (a second VM for trying an update or a new
    # version): everything works, and nothing can be started on real money.
    staging: bool = field(
        default_factory=lambda: os.environ.get("MERIDIAN_STAGING", "0").strip().lower() in ("1", "true", "yes")
    )
    # Which programs' requests to Angel go the quicker way (angel_line/): "on" for all of them, "paper" for those on
    # paper, "off" for none. Read at a program's start.
    angel_line: str = field(default_factory=lambda: _angel_line(os.environ.get("MERIDIAN_ANGEL_LINE", "")))
    # Whether an armed program that ended with an error is started again by itself: restart_backoff_sec after each
    # such end, max_restarts_per_session times a day at most. 0: it stays down, the next mornings too, until somebody
    # presses Start.
    restart_after_crash: bool = field(
        default_factory=lambda: os.environ.get("MERIDIAN_RESTART_AFTER_CRASH", "1").strip().lower() in ("1", "true", "yes")
    )
    restart_backoff_sec: int = int(os.environ.get("MERIDIAN_RESTART_BACKOFF_SEC", "30"))
    max_restarts_per_session: int = int(os.environ.get("MERIDIAN_MAX_RESTARTS", "5"))

    db_path: Path = field(default_factory=lambda: DB_PATH)

    def validate(self) -> list[str]:
        problems = []
        if not self.jwt_secret or len(self.jwt_secret) < 32:
            problems.append("MERIDIAN_JWT_SECRET must be set to at least 32 random characters")
        if not self.password_hash:
            problems.append(
                "MERIDIAN_PASSWORD_HASH must be set — run scripts/bootstrap_secrets.py --write"
            )
        if self.default_mode not in ("paper", "live"):
            problems.append("MERIDIAN_TRADING_MODE must be 'paper' or 'live'")
        return problems


settings = Settings()


def generate_secret() -> str:
    return secrets.token_urlsafe(48)
