"""The address this machine's traffic leaves from.

By itself, without the broker's libraries: the desk asks it too (app/server_address.py), and taking it from
engine/broker.py loaded pandas into the desk's service for good: 50 MB, on a server that may have 1 GB in all.
"""

from __future__ import annotations

import urllib.request


def real_public_ip(timeout: float = 5.0) -> str | None:
    """The address this machine's traffic actually leaves from, or None."""
    for url in ("https://api.ipify.org", "https://checkip.amazonaws.com"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "meridian"})
            with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310 - https pinned
                ip = r.read().decode().strip()
            if ip and len(ip) <= 45:
                return ip
        except Exception:
            continue
    return None
