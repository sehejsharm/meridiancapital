"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { apiGet } from "@/lib/client-api";
import { singleFlight } from "@/lib/singleFlight";
import { stableKey, statusChanged } from "@/lib/liveStatus";
import { ReconnectBudget, type RetryState } from "@/lib/reconnectBudget";
import type { EventRow, Snapshot, SystemStatus } from "@/lib/types";

export type ConnectionState = "connecting" | "live" | "polling" | "offline";

const MAX_EVENTS = 400;
// While the socket is down the desk reads the snapshot directly this often (the
// journal every fourth read), so the screen never goes stale while the socket
// reconnects. Only while visible; nothing reads it in the background.
export const POLL_MS = 1500;
const EVENTS_EVERY = 4;
// Reconnect quickly: every second the socket is down the desk falls back to
// slower reads. First retry after a quarter second, then doubling, never more
// than 5s apart, so a restarted server is picked up within 5s of coming back;
// past a budget of retries (a long outage) one every 30s. The direct reads go on
// every POLL_MS whatever the budget (lib/reconnectBudget.ts).
// A socket can die without closing (a phone back from the background, a
// network hand-over). The server heartbeats every quiet second and says so in
// its hello; this many heartbeats of silence means the socket is dead. A
// server that does not announce one heartbeats every 20s.
const SILENT_HEARTBEATS = 5;
const MIN_SILENCE_MS = 5000;
const LEGACY_SILENCE_MS = 45_000;
// A handshake to a server that has vanished (no refusal, just silence) can
// hang for minutes in the browser; give up on it and try again after this.
const HANDSHAKE_TIMEOUT_MS = 8000;
// The ticket comes from the dashboard's own server, which gives the control plane 10 s.
const TICKET_TIMEOUT_MS = 12_000;

interface Message {
  type: "hello" | "snapshot" | "status" | "events" | "ping";
  data?: unknown;
  heartbeat?: number;
}

/** The feed's data. Changes only when something on it changes. */
export interface Live {
  snapshot: Snapshot | null;
  status: SystemStatus | null;
  events: EventRow[];
  connection: ConnectionState;
  refresh: () => void;
}

/**
 * When the feed last said anything. Changes with every message, the once-a-second
 * heartbeat included, so it is kept apart from the data: only the staleness
 * indicators read it, and a heartbeat no longer re-renders the whole page.
 */
export interface LiveClock {
  lastUpdate: number | null;
  /** Until this time (ms) the link is (re)establishing: a brief gap is expected
   *  and is not worth an alarm. Set on open and whenever the app comes back to
   *  the foreground. */
  settlingUntil: number;
  /** While the socket is down: when the next reconnect is due and how much of the retry
   *  budget is used (lib/reconnectBudget.ts). Null while the socket is open. */
  retry: RetryState | null;
}

/** How long a fresh open, or a return from the background, may take to connect
 *  before the desk says anything about it. */
const SETTLE_MS = 4000;

/**
 * Subscribes to the control plane's live feed, falling back to polling when the
 * socket cannot be held open. A trading dashboard that silently stops updating
 * is worse than one that is visibly degraded, so the connection state is part of
 * what this returns rather than hidden.
 */
export function useLive(): { live: Live; clock: LiveClock } {
  const [snapshot, setSnapshotState] = useState<Snapshot | null>(null);
  const [status, setStatusState] = useState<SystemStatus | null>(null);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const [lastUpdate, setLastUpdate] = useState<number | null>(null);
  const [settlingUntil, setSettlingUntil] = useState(() => Date.now() + SETTLE_MS);
  const [retry, setRetry] = useState<RetryState | null>(null);

  const socketRef = useRef<WebSocket | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const retryRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const budgetRef = useRef(new ReconnectBudget());
  const closedRef = useRef(false);
  const settleRef = useRef(settlingUntil);

  const settle = useCallback(() => {
    settleRef.current = Date.now() + SETTLE_MS;
    setSettlingUntil(settleRef.current);
  }, []);

  // A status whose only difference is the server's clock, or a snapshot identical
  // to the one held, is not stored again: storing it re-rendered the whole page
  // (see lib/liveStatus.ts).
  const statusHeld = useRef<{ key: string | null; at: number }>({ key: null, at: 0 });
  const setStatus = useCallback((next: SystemStatus | null | undefined) => {
    // The feed's own process has no status until the API first publishes one (backend app/feed.py):
    // an empty one never replaces the status on screen.
    if (!next) return;
    const key = stableKey(next);
    const now = Date.now();
    if (!statusChanged(statusHeld.current.key, key, statusHeld.current.at, now)) return;
    statusHeld.current = { key, at: now };
    setStatusState(next);
  }, []);
  const snapshotHeld = useRef<string | null>(null);
  const setSnapshot = useCallback((next: Snapshot | null) => {
    const key = JSON.stringify(next);
    if (key === snapshotHeld.current) return;
    snapshotHeld.current = key;
    setSnapshotState(next);
  }, []);

  const mergeEvents = useCallback((incoming: EventRow[]) => {
    if (!incoming.length) return;
    setEvents((prev) => {
      const byId = new Map(prev.map((e) => [e.id, e]));
      // Nothing new (a poll returning the lines already held): keep the same list.
      if (incoming.every((e) => byId.has(e.id))) return prev;
      for (const e of incoming) byId.set(e.id, e);
      return Array.from(byId.values())
        .sort((a, b) => b.id - a.id)
        .slice(0, MAX_EVENTS);
    });
  }, []);

  const pollCount = useRef(0);
  // One direct read at a time (lib/singleFlight.ts). The interval, a return to
  // the foreground, the first paint and a socket that failed to open all ask for
  // one; on a slow link they used to pile up behind each other. An explicit
  // refresh after a control action still gets a read that starts after it.
  const pollOnce = useMemo(
    () =>
      singleFlight(async () => {
        try {
          const withEvents = pollCount.current++ % EVENTS_EVERY === 0;
          const [snap, evts] = await Promise.all([
            apiGet<{ snapshot: Snapshot | null; status: SystemStatus }>("/snapshot"),
            withEvents ? apiGet<{ events: EventRow[] }>("/events?limit=80") : Promise.resolve({ events: [] as EventRow[] }),
          ]);
          setSnapshot(snap.snapshot);
          setStatus(snap.status);
          mergeEvents(evts.events);
          setLastUpdate(Date.now());
          // Reads are landing but the socket is not: once the grace is over that is
          // slow data, not a connection still being set up.
          const settling = Date.now() < settleRef.current;
          setConnection((c) => (c === "live" || (c === "connecting" && settling) ? c : "polling"));
        } catch {
          setConnection((c) => (c === "live" ? c : "offline"));
        }
      }),
    [mergeEvents, setSnapshot, setStatus],
  );

  const startPolling = useCallback(() => {
    if (pollRef.current) return;
    void pollOnce();
    // Not while hidden: nobody is reading it, and coming back reads at once (below).
    pollRef.current = setInterval(() => {
      if (document.visibilityState === "visible") void pollOnce();
    }, POLL_MS);
  }, [pollOnce]);

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  // The next reconnect, from the retry budget; its time and the budget used are shown (ReconnectNotice).
  const connectRef = useRef<() => Promise<void>>(async () => undefined);
  const scheduleRetry = useCallback(() => {
    const { delay, state } = budgetRef.current.next(Date.now());
    setRetry(state);
    // One pending retry at a time: a second one left behind would open a second socket later.
    if (retryRef.current) clearTimeout(retryRef.current);
    retryRef.current = setTimeout(() => void connectRef.current(), delay);
  }, []);

  const connect = useCallback(async () => {
    if (closedRef.current) return;
    try {
      // Bounded: a ticket request left hanging (a VM that stopped answering) used to stall this
      // whole path, so the desk neither reconnected nor fell back to reading directly.
      const res = await fetch("/api/ws-ticket", { method: "POST", cache: "no-store", signal: AbortSignal.timeout(TICKET_TIMEOUT_MS) });
      if (!res.ok) throw new Error("ticket refused");
      const { url } = (await res.json()) as { url: string };

      if (closedRef.current) return;
      const socket = new WebSocket(url);
      // A socket replaced by a newer one hands over quietly: its close is not
      // a drop, so it must not schedule a reconnect of its own.
      const previous = socketRef.current;
      socketRef.current = socket;
      previous?.close();
      let opened = false;
      let heard = Date.now();
      let silenceLimit = LEGACY_SILENCE_MS;

      socket.onopen = () => {
        opened = true;
        budgetRef.current.opened();
        setRetry(null);
        stopPolling();
        setConnection("live");
        setLastUpdate(Date.now());
      };

      socket.onmessage = (event) => {
        let message: Message;
        try {
          message = JSON.parse(event.data as string) as Message;
        } catch {
          return;
        }
        heard = Date.now();
        switch (message.type) {
          case "hello": {
            if (typeof message.heartbeat === "number" && message.heartbeat > 0) {
              silenceLimit = Math.max(MIN_SILENCE_MS, message.heartbeat * 1000 * SILENT_HEARTBEATS);
            }
            const payload = message.data as {
              snapshot: Snapshot | null;
              status: SystemStatus;
              events: EventRow[];
            };
            setSnapshot(payload.snapshot);
            setStatus(payload.status);
            mergeEvents(payload.events ?? []);
            break;
          }
          case "snapshot":
            setSnapshot(message.data as Snapshot);
            break;
          case "status":
            setStatus(message.data as SystemStatus);
            break;
          case "events":
            mergeEvents(message.data as EventRow[]);
            break;
          case "ping":
            break;
        }
        setLastUpdate(Date.now());
      };

      const watchdog = setInterval(() => {
        if (socketRef.current !== socket) {
          clearInterval(watchdog);
          return;
        }
        const silent = Date.now() - heard;
        const stuck = socket.readyState === WebSocket.CONNECTING && silent > HANDSHAKE_TIMEOUT_MS;
        const dead = socket.readyState === WebSocket.OPEN && silent > silenceLimit;
        if (!stuck && !dead) return;
        // Dead without having said so, or a handshake that will not finish.
        // Closing such a socket can take the browser a long while to confirm,
        // so the reconnect does not wait for it.
        socket.onclose = null;
        socket.close();
        reconnect(false);
      }, 1000);

      const reconnect = (grace: boolean) => {
        clearInterval(watchdog);
        if (socketRef.current !== socket) return;
        socketRef.current = null;
        if (closedRef.current) return;
        // A live socket that closed gets a short grace before the desk says so,
        // so a phone's network hand-over that recovers in a second or two
        // raises no alarm. It is given once per drop, not per failed retry, or
        // a real outage would stay hidden behind it; and not to a socket the
        // watchdog ended, whose data is already stale.
        if (opened) {
          setConnection("connecting");
          if (grace) settle();
        }
        // Keep the screen fed by direct reads, and try again soon.
        startPolling();
        scheduleRetry();
      };

      socket.onclose = () => reconnect(true);
      socket.onerror = () => socket.close();
    } catch {
      // Two connects can overlap (back from the background fires visibilitychange, pageshow and
      // online together). If another one already holds a socket, that socket's own handlers own
      // the reconnect; this failure must not start polling beside a live feed or replace it.
      if (closedRef.current || socketRef.current) return;
      startPolling();
      scheduleRetry();
    }
  }, [mergeEvents, setSnapshot, setStatus, settle, startPolling, stopPolling, scheduleRetry]);

  useEffect(() => {
    connectRef.current = connect;
  }, [connect]);

  // A phone suspends sockets in the background and does not always say so. On
  // return, reconnect at once instead of waiting out a backoff, and read the
  // current state straight away so the screen is right before the socket is.
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== "visible" || closedRef.current) return;
      const open = socketRef.current?.readyState === WebSocket.OPEN;
      void pollOnce();
      // A socket that still reads as open may have died while the app was
      // suspended; if so the watchdog ends it within a second of silence
      // running out, under this grace.
      settle();
      if (!open) {
        if (retryRef.current) clearTimeout(retryRef.current);
        budgetRef.current.opened();
        const stale = socketRef.current;
        socketRef.current = null;
        stale?.close();
        void connect();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("pageshow", onVisible);
    window.addEventListener("online", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pageshow", onVisible);
      window.removeEventListener("online", onVisible);
    };
  }, [connect, pollOnce, settle]);

  useEffect(() => {
    closedRef.current = false;
    // Paint from a direct read while the socket is still being set up: the
    // ticket and the handshake take a round trip each, the read takes one.
    void pollOnce();
    void connect();
    return () => {
      closedRef.current = true;
      if (retryRef.current) clearTimeout(retryRef.current);
      stopPolling();
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [connect, stopPolling]);

  const refresh = useCallback(() => void pollOnce(true), [pollOnce]);
  const live = useMemo<Live>(
    () => ({ snapshot, status, events, connection, refresh }),
    [snapshot, status, events, connection, refresh],
  );
  const clock = useMemo<LiveClock>(() => ({ lastUpdate, settlingUntil, retry }), [lastUpdate, settlingUntil, retry]);
  return { live, clock };
}
