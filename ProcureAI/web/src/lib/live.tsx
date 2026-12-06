"use client";

/** One poller for the signed-in user's assistant thread and the simulated clock.
 *  Quotations, negotiation results and delivery follow-ups arrive on the server's clock,
 *  so the UI keeps polling and shows new proactive messages without a page refresh. */
import * as React from "react";
import { useAuth } from "./auth";
import { kaya, type Actor, type ChatView, type Clock, ApiError } from "./kaya";

interface Live {
  actor: Actor | null;
  chat: ChatView | null;
  clock: Clock | null;
  error: string | null;
  busy: boolean;
  /** bumps whenever the server state may have changed; pages refetch on it */
  version: number;
  refresh: () => Promise<void>;
  send: (text: string, site?: string | null, attachments?: string[]) => Promise<void>;
  decide: (gateId: string, decision: "approve" | "reject", data?: Record<string, unknown>) => Promise<void>;
  setClock: (body: { advance_days?: number; one_day_real_seconds?: number; paused?: boolean }) => Promise<void>;
  /** clears the chat window only; the history is kept */
  clearChat: () => Promise<void>;
  restoreChat: () => Promise<void>;
}

const Ctx = React.createContext<Live | null>(null);

export function LiveProvider({ children, interval = 3000 }: { children: React.ReactNode; interval?: number }) {
  const { user } = useAuth();
  const actor = React.useMemo<Actor | null>(() => (user ? { name: user.name, role: user.role, email: user.email } : null), [user]);
  const [chat, setChat] = React.useState<ChatView | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [version, setVersion] = React.useState(0);
  const lastSig = React.useRef("");

  const accept = React.useCallback((v: ChatView) => {
    setChat(v);
    setError(null);
    const last = v.messages[v.messages.length - 1];
    const sig = `${v.messages.length}:${last?.id}:${Object.values(v.gates).map((g) => g.status).join("")}:${v.clock.now.slice(0, 13)}`;
    if (sig !== lastSig.current) {
      lastSig.current = sig;
      setVersion((x) => x + 1);
    }
  }, []);

  const refresh = React.useCallback(async () => {
    if (!actor) return;
    try {
      accept(await kaya.thread(actor.email));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [actor, accept]);

  React.useEffect(() => {
    if (!actor) return;
    refresh();
    const t = setInterval(() => {
      if (document.visibilityState === "visible") refresh();
    }, interval);
    return () => clearInterval(t);
  }, [actor, refresh, interval]);

  const wrap = async (fn: () => Promise<ChatView | unknown>) => {
    setBusy(true);
    try {
      const v = await fn();
      if (v && typeof v === "object" && "messages" in (v as object)) accept(v as ChatView);
      else await refresh();
    } catch (e) {
      // 403 on an approval: the server already explained it in the chat
      if (e instanceof ApiError && e.status === 403) await refresh();
      else {
        setError((e as Error).message);
        throw e;
      }
    } finally {
      setBusy(false);
    }
  };

  const value: Live = {
    actor,
    chat,
    clock: chat?.clock ?? null,
    error,
    busy,
    version,
    refresh,
    send: (text, site, attachments) => wrap(() => kaya.send(actor!, text, site, attachments ?? [])),
    decide: (gateId, decision, data) => wrap(() => kaya.decide(actor!, gateId, decision, data ?? {})),
    clearChat: () => wrap(async () => {
      await kaya.clearChat(actor!.email);
      return null;
    }),
    restoreChat: () => wrap(async () => {
      await kaya.restoreChat(actor!.email);
      return null;
    }),
    setClock: (body) => wrap(async () => {
      await kaya.setClock(actor!, body);
      return null;
    }),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLive() {
  const c = React.useContext(Ctx);
  if (!c) throw new Error("useLive outside LiveProvider");
  return c;
}

/** Fetch something and refetch whenever live state changes. */
export function useLiveQuery<T>(fn: () => Promise<T>, deps: React.DependencyList = []) {
  const { version } = useLive();
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  React.useEffect(() => {
    let alive = true;
    fn()
      .then((d) => alive && (setData(d), setError(null)))
      .catch((e) => alive && setError((e as Error).message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, ...deps]);
  return { data, error, loading };
}
