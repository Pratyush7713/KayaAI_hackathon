"use client";

import * as React from "react";

/** Small localStorage-backed state hook for prototype-only records. */
export function useLocal<T>(key: string, initial: T) {
  const [v, setV] = React.useState<T>(initial);
  React.useEffect(() => {
    try {
      const raw = localStorage.getItem(key);
      if (raw) setV(JSON.parse(raw));
    } catch {}
  }, [key]);
  const set = React.useCallback(
    (next: T | ((p: T) => T)) =>
      setV((p) => {
        const n = typeof next === "function" ? (next as (p: T) => T)(p) : next;
        localStorage.setItem(key, JSON.stringify(n));
        return n;
      }),
    [key],
  );
  return [v, set] as const;
}
