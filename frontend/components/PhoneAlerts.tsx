"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui";
import { apiGet, apiPost } from "@/lib/client-api";
import { dayLabel } from "@/lib/format";
import { alertsHere, keyBytes, phoneId, pushSupport, type PushDevice, type PushSupport } from "@/lib/phone";

interface PushStatus { public_key: string; most?: number; devices: PushDevice[] }

function deviceName(): string {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return "iPhone";
  if (/iPad/.test(ua)) return "iPad";
  if (/Android/.test(ua)) return "Android phone";
  return /Mac/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows PC" : "browser";
}

/** Hand this browser's subscription to the server, under the account that is signed in. */
function register(sub: PushSubscription): Promise<PushStatus> {
  return apiPost<PushStatus>("/push/subscribe", { endpoint: sub.endpoint, keys: sub.toJSON().keys, label: deviceName() });
}

/** The day a phone was added, in IST. */
function since(added: string | null): string {
  const t = added ? Date.parse(added) : NaN;
  return Number.isFinite(t) ? dayLabel(new Date(t + 330 * 60_000).toISOString()) : "";
}

/** Notifications on this device, sent by the desk itself: no Telegram account needed. */
export function PhoneAlerts() {
  const [support, setSupport] = useState<PushSupport | null>(null);
  const [status, setStatus] = useState<PushStatus | null>(null);
  const [here, setHere] = useState<string | null>(null);     // what the server calls this browser, if it is subscribed
  const claimed = useRef(false);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const nav = navigator as Navigator & { standalone?: boolean };
    setSupport(pushSupport({
      hasServiceWorker: "serviceWorker" in navigator,
      hasPushManager: "PushManager" in window,
      hasNotification: "Notification" in window,
      permission: "Notification" in window ? Notification.permission : null,
      isIos: /iPhone|iPad|iPod/.test(navigator.userAgent),
      standalone: nav.standalone === true || window.matchMedia("(display-mode: standalone)").matches,
    }));
    void apiGet<PushStatus>("/push").then(setStatus).catch(() => setStatus(null));
    if ("serviceWorker" in navigator) {
      void navigator.serviceWorker.ready
        .then((reg) => reg.pushManager?.getSubscription())
        .then(async (sub) => setHere(sub ? await phoneId(sub.endpoint) : null))
        .catch(() => undefined);
    }
  }, []);

  // A phone from before the server kept whose each one is: asking once more puts it under this account, so
  // that it stops with it.
  const state = alertsHere(status?.devices ?? [], here);
  useEffect(() => {
    if (state !== "claim" || claimed.current) return;
    claimed.current = true;
    void navigator.serviceWorker.ready
      .then((reg) => reg.pushManager.getSubscription())
      .then(async (sub) => { if (sub) setStatus(await register(sub)); })
      .catch(() => undefined);
  }, [state]);

  const run = async (job: () => Promise<string>) => {
    setBusy(true);
    setNote(null);
    try {
      setNote(await job());
    } catch (e) {
      setNote(e instanceof Error ? e.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  };

  const turnOn = () => run(async () => {
    if (!status) return "The server has not been updated yet.";
    if ((await Notification.requestPermission()) !== "granted") {
      setSupport("blocked");
      return "Notifications were not allowed.";
    }
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(status.public_key) as BufferSource });
    setStatus(await register(sub));
    setHere(await phoneId(sub.endpoint));
    return "On. Send a test to see it arrive.";
  });

  const turnOff = () => run(async () => {
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription();
    if (sub) {
      setStatus(await apiPost<PushStatus>("/push/unsubscribe", { endpoint: sub.endpoint }));
      await sub.unsubscribe();
    }
    setHere(null);
    return "Off on this device.";
  });

  const remove = (d: PushDevice) => run(async () => {
    setStatus(await apiPost<PushStatus>("/push/remove", { id: d.id }));
    return `${d.label} gets no more alerts.`;
  });

  const test = () => run(async () => {
    const r = await apiPost<{ ok: boolean; detail?: string | null }>("/push/test");
    return r.ok ? "Sent. It should appear within a few seconds." : (r.detail ?? "The test did not go through.");
  });

  const devices = status?.devices ?? [];
  const count = devices.length;
  // A server from before the update sends no owner, and its test goes to every device.
  const testable = devices.some((d) => d.mine ?? true);
  return (
    <div className="mt-4 border-t border-hairline pt-3">
      <h3 className="text-2xs font-semibold uppercase tracking-[0.14em] text-ink-secondary">Notifications from the desk itself</h3>
      <p className="mt-1 text-xs text-ink">
        {status === null ? "Not on this server yet: update the server to switch it on."
          : count === 0 ? "No device has asked for them."
            : `${count} device${count === 1 ? " gets" : "s get"} them${status.most ? ` (${status.most} at most)` : ""}. Each stops when its account or its device is removed.`}
      </p>
      {count > 0 && (
        <ul className="mt-2 divide-y divide-hairline text-xs">
          {devices.map((d, i) => (
            <li key={d.id ?? i} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-1.5">
              <span className="min-w-0 text-ink [overflow-wrap:anywhere]">
                {d.label}
                <span className="text-ink-muted">
                  {d.id !== undefined && ` · ${d.account ?? "account not recorded"}`}
                  {since(d.added) && ` · since ${since(d.added)}`}
                  {d.id !== undefined && d.id === here && " · this device"}
                </span>
              </span>
              {d.removable && d.id !== here && (
                <Button variant="ghost" onClick={() => void remove(d)} disabled={busy}>Remove</Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {support === "install-first" && (
        <p className="mt-2 text-2xs leading-relaxed text-ink-muted">
          On an iPhone, first add the desk to the home screen (Share, then Add to Home Screen) and open it from there. Apple does
          not allow notifications from a website in a Safari tab.
        </p>
      )}
      {support === "unsupported" && <p className="mt-2 text-2xs text-ink-muted">This browser cannot take notifications.</p>}
      {support === "blocked" && (
        <p className="mt-2 text-2xs leading-relaxed text-ink-muted">
          Notifications are blocked for this site on this device. Allow them in the device&apos;s settings, then come back.
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {support === "ready" && status && (state !== "off"
          ? <Button onClick={() => void turnOff()} disabled={busy}>Turn off on this device</Button>
          : <Button variant="primary" onClick={() => void turnOn()} disabled={busy}>Turn on on this device</Button>)}
        <Button onClick={() => void test()} disabled={busy || !testable}>Send a test to my devices</Button>
        {note && <span className="text-2xs text-ink-secondary">{note}</span>}
      </div>
    </div>
  );
}
