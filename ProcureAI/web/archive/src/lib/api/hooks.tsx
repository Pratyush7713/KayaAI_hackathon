"use client";

import * as React from "react";
import { api, ApiError } from "./client";
import type { PipelineResult } from "./types";
import snapshot from "@/lib/snapshot/pipeline-snapshot.json";

export interface AsyncState<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

export function useApi<T>(fn: () => Promise<T>, deps: React.DependencyList = []): AsyncState<T> {
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [n, setN] = React.useState(0);
  React.useEffect(() => {
    let alive = true;
    setLoading(true);
    fn()
      .then((d) => alive && (setData(d), setError(null)))
      .catch((e) => alive && setError(e instanceof ApiError ? e : new ApiError(String(e), 0, "network")))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, n]);
  return { data, error, loading, reload: () => setN((x) => x + 1) };
}

/**
 * Source of the agent analysis shown in the UI:
 *  - "live": latest run stored by the backend (/pipeline/latest)
 *  - "snapshot": backend unreachable — the bundled JSON recorded from a real backend run
 *  - "none": backend reachable but nothing has been run yet
 */
export type PipelineSource = "live" | "snapshot" | "none";

interface PipelineCtx {
  data: PipelineResult | null;
  source: PipelineSource;
  loading: boolean;
  running: boolean;
  error: ApiError | null;
  runSample: () => Promise<void>;
  runCustom: (body: Parameters<typeof api.runPipeline>[0]) => Promise<void>;
  reload: () => void;
}

const Ctx = React.createContext<PipelineCtx | null>(null);

export function PipelineProvider({ children }: { children: React.ReactNode }) {
  const [data, setData] = React.useState<PipelineResult | null>(null);
  const [source, setSource] = React.useState<PipelineSource>("none");
  const [loading, setLoading] = React.useState(true);
  const [running, setRunning] = React.useState(false);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      const d = await api.latestPipeline();
      setData(d);
      setSource("live");
      setError(null);
    } catch (e) {
      const err = e as ApiError;
      setError(err);
      if (err.kind === "network") {
        setData(snapshot as unknown as PipelineResult);
        setSource("snapshot");
      } else {
        setData(null);
        setSource("none");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    load();
  }, [load]);

  const runSample = React.useCallback(async () => {
    setRunning(true);
    try {
      const d = await api.runSampleScenario();
      setData(d);
      setSource("live");
      setError(null);
    } catch (e) {
      setError(e as ApiError);
      throw e;
    } finally {
      setRunning(false);
    }
  }, []);

  const runCustom = React.useCallback(async (body: Parameters<typeof api.runPipeline>[0]) => {
    setRunning(true);
    try {
      const d = await api.runPipeline(body);
      setData(d);
      setSource("live");
      setError(null);
    } catch (e) {
      setError(e as ApiError);
      throw e;
    } finally {
      setRunning(false);
    }
  }, []);

  return (
    <Ctx.Provider value={{ data, source, loading, running, error, runSample, runCustom, reload: load }}>{children}</Ctx.Provider>
  );
}

export function usePipeline() {
  const c = React.useContext(Ctx);
  if (!c) throw new Error("usePipeline must be used inside PipelineProvider");
  return c;
}
