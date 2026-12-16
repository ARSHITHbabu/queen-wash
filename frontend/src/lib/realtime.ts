/**
 * WebSocket live updates. Messages only carry ids/topics; the UI re-fetches the affected
 * queries (single source of truth = REST). Reconnects with back-off and refetches
 * everything after a reconnect or a "resync" so nothing is missed while offline.
 */
import { useEffect, useState } from "react";
import type { QueryClient } from "@tanstack/react-query";
import { api } from "../api/client";

export type LiveState = "connecting" | "live" | "offline";

type Listener = (topic: string, data: any) => void;
const listeners = new Set<Listener>();
export function onLiveMessage(fn: Listener) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

const TOPIC_KEYS: [string, string[][]][] = [
  ["visit.", [["visits"], ["board"], ["live"], ["visit"]]],
  ["recognition.", [["events"], ["board"], ["sources"], ["live"]]],
  ["review.", [["review"], ["live"], ["board"]]],
  ["job.", [["jobs"], ["job"]]],
  ["source.", [["sources"], ["health"]]],
  ["bill.", [["bills"], ["board"], ["visit"]]],
  ["notification.", [["notifications"], ["visit"]]],
  ["customer.", [["customers"], ["customer"]]],
  ["vehicle.", [["vehicles"], ["vehicle"]]],
  ["alert.", [["alerts"], ["live"], ["health"]]],
  ["settings.", [["settings"]]],
];

export function connectLive(qc: QueryClient, setState: (s: LiveState) => void): () => void {
  let ws: WebSocket | null = null;
  let stopped = false;
  let retry = 0;
  let pingTimer: number | undefined;
  let retryTimer: number | undefined;
  const pending = new Set<string>();
  let flushTimer: number | undefined;

  const invalidate = (keys: string[][]) => {
    keys.forEach((k) => pending.add(JSON.stringify(k)));
    if (flushTimer) return;
    flushTimer = window.setTimeout(() => {
      pending.forEach((k) => qc.invalidateQueries({ queryKey: JSON.parse(k) }));
      pending.clear();
      flushTimer = undefined;
    }, 250); // coalesce bursts (video jobs emit many events)
  };

  const open = () => {
    setState("connecting");
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/api/v1/ws`);
    ws.onopen = () => {
      if (retry > 0) qc.invalidateQueries(); // catch up after reconnect
      retry = 0;
      setState("live");
      pingTimer = window.setInterval(() => ws?.readyState === 1 && ws.send("ping"), 25000);
    };
    ws.onmessage = (m) => {
      let msg: any;
      try {
        msg = JSON.parse(m.data);
      } catch {
        return;
      }
      const topic: string = msg.topic || "";
      if (topic === "resync") return void qc.invalidateQueries();
      for (const [prefix, keys] of TOPIC_KEYS) if (topic.startsWith(prefix)) invalidate(keys);
      listeners.forEach((fn) => fn(topic, msg.data));
    };
    ws.onclose = (ev) => {
      window.clearInterval(pingTimer);
      setState("offline");
      if (ev.code === 4401) {
        // Session ended (logout elsewhere, password change, account disabled): a REST call gets the
        // 401 and the normal unauthorized handler returns the user to the sign-in page.
        void api.get("/auth/me").catch(() => undefined);
        return;
      }
      if (stopped) return;
      retry += 1;
      retryTimer = window.setTimeout(open, Math.min(15000, 500 * 2 ** Math.min(retry, 5)));
    };
  };
  open();
  return () => {
    stopped = true;
    window.clearInterval(pingTimer);
    window.clearTimeout(retryTimer);
    ws?.close();
  };
}

/** Re-render every `ms` (for elapsed-time displays). */
export function useNow(ms = 30000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), ms);
    return () => window.clearInterval(t);
  }, [ms]);
  return now;
}
