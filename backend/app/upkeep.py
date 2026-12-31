"""The desk's housekeeping, run on a clock beside the scheduler.

* **Outside heartbeat** — every minute the API fetches ``MERIDIAN_HEARTBEAT_URL``.
  A monitor outside the VM (healthchecks.io, Better Stack, UptimeRobot: any
  "tell me when the pings stop" service) raises the alarm when they stop, which
  is the one failure the desk cannot report about itself: the VM or the API
  being down. Nothing is sent unless the address is set.
* **After-close check** — once, from 15:35 on a trading day (``close_check``).
* **Early signs** — once a day after the close: one that has just appeared is sent once (``early_signs``).
* **Weekly summary** — after the close on the week's last trading day.
* **Journal retention** — once a day after the session (``retention``).
* **Machine warnings** — disk, memory or load over its threshold, once a day.
* **Server address** — each trading day from 08:30, and again if the server restarts: is it still at the
  address Angel knows (``server_address``)? Angel refuses every order from another.
* **Restore-test report** — each new monthly restore-test result (pass or fail, with
  how long the restore took) goes to the alert channel within a tick of the script
  writing it (``backups.restore_report``).
* **Restart report** — the service is back after an end nobody ordered, or during a session
  (``last_run``): said on the phone once.
* **Trade paths** — each closed trade's price path, stored from what was recorded
  (``trade_paths``), past trades backfilled a batch at a time.

Each job is independent: one failing is written to the journal and the others
still run. None of them can start, stop or change an algorithm.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import urllib.request
from datetime import date

from app import (backups, close_check, early_signs, health, journal, last_run, late, notify, retention, server_address,
                 telemetry, weekly)
from engine.clock import now_ist
from shared.market_calendar import is_trading_day

TICK_SECONDS = 20.0
HEARTBEAT_EVERY_SEC = 60.0
HEARTBEAT_TIMEOUT_SEC = 8.0
RETENTION_AFTER = (16, 0)
MACHINE_EVERY_SEC = 600.0
ADDRESS_FROM, ADDRESS_UNTIL = (8, 30), (15, 30)
ADDRESS_EVERY_SEC = 300.0        # between tries, while the address cannot be read
K_DONE = "upkeep:done"
K_SIGNS = "upkeep:early_signs"           # {sign: the last day it was there}
SIGN_AGAIN_DAYS = 10                     # one that comes and goes (VIX around 12) is not sent again sooner
K_RESTORE_REPORTED = "upkeep:restore_reported"
# Why the last backup could not be made, as last sent: the hourly ones fail for the same reason each hour.
K_BACKUP_FAILED = "upkeep:backup_failed"
log = logging.getLogger("meridian.upkeep")


def heartbeat_url() -> str:
    return os.environ.get("MERIDIAN_HEARTBEAT_URL", "").strip()


def _fetch(url: str) -> None:
    if not url.lower().startswith("https://"):
        raise ValueError("the heartbeat address must start with https://")
    req = urllib.request.Request(url, headers={"User-Agent": "meridian-heartbeat"})
    with urllib.request.urlopen(req, timeout=HEARTBEAT_TIMEOUT_SEC) as resp:  # noqa: S310 - https only, operator's own
        resp.read(64)


class Upkeep:
    def __init__(self, db, fleet=None, sender=notify.send, fetch=_fetch, angel=close_check.ask_angel,
                 dashboard: str = "", address=server_address.look_up):
        self.db = db
        self.fleet = fleet
        self.sender = sender
        self.fetch = fetch
        self.angel = angel
        self.dashboard = dashboard
        self.address = address
        self._task: asyncio.Task | None = None
        self.heartbeat = {"configured": bool(heartbeat_url()), "last_ok": None, "last_try": None,
                          "last_error": None, "sent": 0, "failed": 0}
        self._beat_at = 0.0
        self._machine_at = 0.0
        self._machine_said = ""
        self._address_at = float("-inf")
        self._paths = None
        self._journal_typed = False

    # ── what has been done today ─────────────────────────────────────────────
    def _done(self) -> dict:
        return dict(self.db.kv_get(K_DONE, None) or {})

    def _mark(self, job: str, value: str) -> None:
        done = self._done()
        done[job] = value
        self.db.kv_set(K_DONE, done)

    def _holidays(self) -> set[str]:
        return {h["day"] for h in self.db.holidays()}

    def _running(self) -> bool:
        if self.fleet is None:
            return False
        try:
            self.fleet.refresh()
            return any(s.state.running for s in self.fleet.all().values())
        except Exception:
            return True   # unknown is treated as running: Angel is not asked

    # ── jobs ─────────────────────────────────────────────────────────────────
    def beat(self, now=None) -> bool | None:
        """Ping the outside monitor. None when no address is set."""
        url = heartbeat_url()
        self.heartbeat["configured"] = bool(url)
        if not url:
            return None
        now = now or now_ist()
        stamp = now.isoformat(timespec="seconds")
        self.heartbeat["last_try"] = stamp
        try:
            self.fetch(url)
        except Exception as e:  # the address is never logged: it is the monitor's secret
            was_ok = self.heartbeat["last_error"] is None
            self.heartbeat["last_error"] = type(e).__name__
            self.heartbeat["failed"] += 1
            if was_ok:
                self.db.add_event("warn", f"the outside heartbeat could not be sent ({type(e).__name__}); "
                                          f"the monitor will raise its alarm if this continues", source="api")
            return False
        if self.heartbeat["last_error"] is not None:
            self.db.add_event("info", "the outside heartbeat is being sent again", source="api")
        self.heartbeat.update(last_ok=stamp, last_error=None)
        self.heartbeat["sent"] += 1
        return True

    def after_close(self, now) -> dict | None:
        """The after-close check, once per trading day from 15:35."""
        day = now.date().isoformat()
        if not is_trading_day(now.date(), self._holidays()) or (now.hour, now.minute) < close_check.RUN_AFTER:
            return None
        if self._done().get("close_check") == day:
            return None
        running = self._running()
        if running and (now.hour, now.minute) < (16, 30):
            return None   # wait for the last program to stop; after 16:30 check the records anyway
        result = close_check.run(self.db, day, running=running, angel=self.angel)
        self._mark("close_check", day)
        line = close_check.headline(result)
        level = {"ok": "ok", "check": "warn", "problem": "critical"}[result["status"]]
        self.db.add_event(level, line, source="api")
        for f in result["findings"][:8]:
            self.db.add_event("critical" if f["level"] == "critical" else "warn",
                              f"after-close check: {f['text']}", source="api")
        if result["status"] != "ok" or result["trades"]:
            body = line if result["status"] == "ok" else "\n".join(f["text"] for f in result["findings"][:6])
            self.sender("After-close check" if result["status"] == "ok" else "AFTER-CLOSE CHECK: ACTION NEEDED",
                        f"{day}\n{body}", "close_check", "critical" if result["status"] == "problem"
                        else ("warn" if result["status"] == "check" else "info"))
        return result

    def early_signs(self, now) -> list[str] | None:
        """Look for the early signs once a trading day, after the close; say so when one appears."""
        day = now.date().isoformat()
        if not is_trading_day(now.date(), self._holidays()) or (now.hour, now.minute) < close_check.RUN_AFTER \
                or self._done().get("early_signs") == day:
            return None
        self._mark("early_signs", day)
        here = [s for s in early_signs.build(self.db, now=now)["signs"]
                if s["state"] == "watch" and s["key"] not in early_signs.ALREADY_SAID]
        seen = dict(self.db.kv_get(K_SIGNS, None) or {})
        new = [s for s in here if s["key"] not in seen
               or (now.date() - date.fromisoformat(seen[s["key"]])).days > SIGN_AGAIN_DAYS]
        self.db.kv_set(K_SIGNS, {**seen, **{s["key"]: day for s in here}})
        for s in new:
            self.db.add_event("warn", f"early sign: {s['label'].lower()}. {s['text']}", source="api")
        if new:
            self.sender("Early sign" if len(new) == 1 else "Early signs",
                        "\n".join(f"{s['label']}: {s['text']}" for s in new) + "\nNothing was changed.",
                        "early_sign", "warn")
        return [s["key"] for s in new]

    def weekly_summary(self, now) -> dict | None:
        if not weekly.due(now, self._holidays()):
            return None
        wk = weekly.week_key(now.date())
        if self._done().get("weekly") == wk:
            return None
        s = weekly.summary(self.db, now.date())
        self._mark("weekly", wk)
        went = self.sender("Week in review", weekly.text(s, self.dashboard), "weekly", "info")
        sent = any(v is True for v in (went or {}).values())
        self.db.add_event("info", f"week in review: {s['trades']} real-money trade(s), net Rs {s['net']:,.2f}"
                          + ("" if sent else " (no alert channel is set up, so it was not sent to a phone)"),
                          source="api")
        return s

    def journal_retention(self, now) -> dict | None:
        day = now.date().isoformat()
        if (now.hour, now.minute) < RETENTION_AFTER or self._done().get("retention") == day:
            return None
        self._mark("retention", day)
        out = retention.run(self.db, now.date())
        # The audit log keeps everything unless the owner set a retention (D7); the chain stays verifiable.
        try:
            from app import audit as audit_log

            pruned = audit_log.apply_retention(self.db, now.date())
            if pruned:
                self.db.add_event("info", f"audit retention: {pruned:,} entries older than "
                                          f"{audit_log.retention_days(self.db)} days removed (chain anchored)",
                                  source="api")
        except Exception:
            log.exception("audit retention failed; nothing removed")
        if out["archived"]:
            self.db.add_event("info", f"journal retention: {out['archived']:,} lines older than "
                                      f"{out['keep_days']} days archived to {', '.join(out['files'])} and removed",
                              source="api")
        self.db.keep_searches()
        return out

    def machine_warnings(self, now) -> list[dict]:
        """Disk, memory or load over its threshold: said once a day, and once more if it becomes critical."""
        day = now.date().isoformat()
        said = {self._machine_said, str(self._done().get("machine") or "")}         # "<day> warn", "<day> critical"
        if f"{day} critical" in said or time.time() - self._machine_at < MACHINE_EVERY_SEC:
            return []
        self._machine_at = time.time()
        warnings = health.host(self.db)["warnings"]
        critical = any(w["level"] == "critical" for w in warnings)
        if not warnings or (not critical and any(s.startswith(day) for s in said)):
            return []
        # Sent before anything is written down: when it is the disk that is full, nothing can be, and the one
        # message that says so used to be the one that never went out.
        level = "critical" if critical else "warn"
        self._machine_said = f"{day} {level}"
        self.sender("Server needs attention", "\n".join(w["text"] for w in warnings), "machine", level)
        late.event(self.db, level, "machine: " + "; ".join(w["text"] for w in warnings), source="api")
        self._mark("machine", self._machine_said)
        return warnings

    def address_check(self, now) -> dict | None:
        """Once each trading day from 08:30, and again after a restart of the server: is this still the address
        Angel knows? One that cannot be read is asked again; the program makes its own check at the start."""
        if (not ADDRESS_FROM <= (now.hour, now.minute) < ADDRESS_UNTIL
                or not is_trading_day(now.date(), self._holidays())):
            return None
        once = f"{now.date().isoformat()}|{server_address.boot_id()}"
        if self._done().get("address") == once or time.monotonic() - self._address_at < ADDRESS_EVERY_SEC:
            return None
        self._address_at = time.monotonic()
        real = self.address()
        if real is None:
            return None
        self._mark("address", once)
        found = server_address.compare(self.db, real, now.date().isoformat())
        said = server_address.text(found)
        if said:
            level = "critical" if found["live"] else "warn"
            late.event(self.db, level, f"address: {said}", source="api")
            self.sender("WRONG SERVER ADDRESS", said, "address", level)
        return found

    def backup_watch(self, now) -> list[dict]:
        """A missed backup, a failed off-machine copy or a failed restore test: once a day, from 09:00."""
        day = now.date().isoformat()
        if now.hour < 9 or self._done().get("backups") == day:
            return []
        self._mark("backups", day)
        problems = backups.alerts(self.db)
        if not problems:
            return []
        critical = any(p["level"] == "critical" for p in problems)
        self.db.add_event("critical" if critical else "warn",
                          "backups: " + "; ".join(p["text"] for p in problems), source="api")
        self.sender("Backups need attention", "\n".join(p["text"] for p in problems), "backups",
                    "critical" if critical else "warn")
        return problems

    def backup_failure(self, now) -> dict | None:
        """A backup that could not be made, as soon as it is known: once for each reason, until one is made again."""
        failed, said = backups.last_failure(self.db), self.db.kv_get(K_BACKUP_FAILED, None)
        # The figures in it change from hour to hour; what is wrong does not.
        reason = "".join(c for c in str(failed.get("why")) if not c.isdigit()) if failed else None
        if reason == said:
            return None
        if failed:
            self.sender("NO BACKUP COULD BE MADE", str(failed.get("why")), "backups", "critical")
            late.event(self.db, "critical", f"backups: none could be made. {failed.get('why')}", source="api")
        self.db.kv_set(K_BACKUP_FAILED, reason)
        return failed

    def restore_report(self, now) -> dict | None:
        """Send each new restore-test result once: pass (info) or fail (critical), with its duration."""
        found = backups.unreported_restore(self.db, self.db.kv_get(K_RESTORE_REPORTED, None))
        if not found:
            return None
        self.db.kv_set(K_RESTORE_REPORTED, found.get("ts"))
        if found.get("stale"):
            return None
        title, text, level = backups.restore_report(found)
        went = self.sender(title, text, "restore_test", level)
        sent = any(v is True for v in (went or {}).values())
        self.db.add_event("info" if found.get("ok") else "critical",
                          f"restore test {'passed' if found.get('ok') else 'FAILED'}: "
                          f"{backups.duration_text(found.get('duration_sec'))}"
                          + ("" if sent else " (no alert channel is set up, so it was not sent)"), source="api")
        return found

    def restart_report(self, now) -> dict | None:
        """The service came back after an end nobody ordered, or in the middle of a session (app/last_run.py)."""
        found = last_run.to_say()
        if found:
            self.sender(last_run.title(found), last_run.text(found), "restarted", found["level"])
        return found

    def feed_sample(self, now) -> bool | None:
        """One feed-freshness sample for the SLO section, in market hours (app/telemetry.py)."""
        return telemetry.sample_feed(self.db, self.fleet, now)

    def option_flow(self, now) -> bool:
        """Keep a minute snapshot of a fresh chain for the option-flow view, with or without a viewer."""
        from app import chain_flow, market

        chain = self.db.kv_get(market.K_CHAIN, None)
        if not chain or market._age(chain.get("ts")) is None or market._age(chain.get("ts")) > market.CHAIN_STALE_SEC:
            return False
        return chain_flow.record(self.db, chain)

    def trade_paths(self, now) -> dict:
        """Store each closed trade's price path (and backfill past ones) from what was recorded."""
        from app import trade_paths

        if self._paths is None:
            self._paths = trade_paths.Keeper(self.db)
        return self._paths.tick(time.time())

    def journal_types(self, now) -> int:
        """Give lines from before the event taxonomy their type, a batch a tick, until none is left."""
        if self._journal_typed:
            return 0
        n = journal.backfill(self.db)
        if n == 0:
            self._journal_typed = True
        return n

    # ── the clock ────────────────────────────────────────────────────────────
    def tick(self, now=None) -> None:
        now = now or now_ist()
        if time.time() - self._beat_at >= HEARTBEAT_EVERY_SEC:
            self._beat_at = time.time()
            self._guard("heartbeat", lambda: self.beat(now))
        for name, job in (("restart report", self.restart_report),
                          ("after-close check", self.after_close), ("early signs", self.early_signs),
                          ("weekly summary", self.weekly_summary),
                          ("journal retention", self.journal_retention), ("machine check", self.machine_warnings),
                          ("server address", self.address_check),
                          ("backup watch", self.backup_watch), ("failed backup", self.backup_failure),
                          ("restore report", self.restore_report),
                          ("feed sample", self.feed_sample), ("option flow", self.option_flow),
                          ("trade paths", self.trade_paths), ("journal types", self.journal_types)):
            self._guard(name, lambda job=job: job(now))

    def _guard(self, name: str, job) -> None:
        try:
            job()
        except Exception as e:  # housekeeping must never take the API down, nor end because it cannot say so
            late.event(self.db, "warn", f"{name} failed: {type(e).__name__}: {str(e)[:160]}", source="api")

    def status(self) -> dict:
        return {"heartbeat": dict(self.heartbeat), "done": self._done(),
                "close_check": self.db.kv_get(close_check.K_LATEST, None),
                "angel": {"configured": close_check.angel_configured(), "enabled": close_check.angel_enabled()},
                "journal_keep_days": retention.keep_days(),
                "backups": backups.status(self.db)}

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="meridian-upkeep")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.tick)
            except Exception:                  # every job guards itself; this is for what is around them
                log.exception("a housekeeping round failed")
            await asyncio.sleep(TICK_SECONDS)
