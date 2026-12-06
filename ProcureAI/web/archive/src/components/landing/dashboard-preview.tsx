import { Scale, ShieldCheck, CalendarClock, Sparkles, Radar, CheckCircle2, AlertTriangle, Clock } from "lucide-react";

/** Static product preview for the landing page. Values mirror the bundled sample scenario. */
export function DashboardPreview() {
  const bars = [
    { v: "Nexus", total: 610, ok: true },
    { v: "GridSafe", total: 631.6, ok: true },
    { v: "Aether", total: 618.2, ok: false },
    { v: "VoltEdge", total: 594.6, ok: false, partial: true },
  ];
  const max = 700;
  return (
    <div className="relative rounded-2xl border border-line bg-surface p-2 shadow-[0_30px_80px_-30px_rgba(16,24,40,0.35)]">
      <div className="flex items-center gap-1.5 px-3 py-2">
        <span className="h-2.5 w-2.5 rounded-full bg-ink-900/10" />
        <span className="h-2.5 w-2.5 rounded-full bg-ink-900/10" />
        <span className="h-2.5 w-2.5 rounded-full bg-ink-900/10" />
        <span className="ml-3 text-[11px] text-ink-400">kivi.local/app · REQ-DC-SW-100</span>
      </div>
      <div className="grid gap-2 rounded-xl bg-canvas p-3 md:grid-cols-[1.4fr_1fr]">
        <div className="space-y-2">
          <div className="grid grid-cols-4 gap-2">
            {[
              ["Active projects", "3"],
              ["Open requests", "6"],
              ["Vendors", "5"],
              ["Approvals", "2"],
            ].map(([k, v]) => (
              <div key={k} className="rounded-lg border border-line bg-surface p-2.5">
                <p className="text-[10px] text-ink-500">{k}</p>
                <p className="mt-0.5 text-lg font-semibold tabular text-ink-950">{v}</p>
              </div>
            ))}
          </div>
          <div className="rounded-lg border border-line bg-surface p-3">
            <div className="mb-2 flex items-center justify-between">
              <p className="flex items-center gap-1.5 text-[12px] font-semibold"><Scale className="h-3.5 w-3.5 text-brand-600" /> Leveled bids (₹ thousands)</p>
              <span className="text-[10px] text-ink-400">comparable total</span>
            </div>
            <div className="space-y-1.5">
              {bars.map((b) => (
                <div key={b.v} className="flex items-center gap-2 text-[11px]">
                  <span className="w-16 text-ink-700">{b.v}</span>
                  <div className="h-4 flex-1 rounded bg-canvas">
                    <div
                      className={`h-4 rounded ${b.ok ? "bg-brand-500" : b.partial ? "bg-amber-300 [background-image:repeating-linear-gradient(45deg,transparent,transparent_4px,rgba(255,255,255,.5)_4px,rgba(255,255,255,.5)_8px)]" : "bg-red-300"}`}
                      style={{ width: `${(b.total / max) * 100}%` }}
                    />
                  </div>
                  <span className="w-12 text-right tabular text-ink-500">{b.total}{b.partial ? "+" : ""}</span>
                </div>
              ))}
            </div>
            <p className="mt-2 text-[10px] text-ink-400">VoltEdge excludes installation, so its total is incomplete. Aether fails Icu (18 kA &lt; 25 kA).</p>
          </div>
          <div className="rounded-lg border border-line bg-surface p-3">
            <p className="mb-2 text-[12px] font-semibold">Procurement pipeline</p>
            <div className="flex items-center gap-1">
              {["Req", "Disc.", "Prequal", "RFQ", "Quotes", "Analysis", "Approval", "PO", "Delivery"].map((s, i) => (
                <div key={s} className="flex-1">
                  <div className={`h-1.5 rounded-full ${i < 5 ? "bg-brand-500" : i === 5 ? "bg-brand-200" : "bg-ink-900/10"}`} />
                  <p className="mt-1 truncate text-[9px] text-ink-500">{s}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div className="space-y-2">
          <div className="rounded-lg border border-line bg-surface p-3">
            <p className="mb-2 flex items-center gap-1.5 text-[12px] font-semibold"><Sparkles className="h-3.5 w-3.5 text-brand-600" /> Agent activity</p>
            {[
              [Radar, "Discovery", "3 equivalent, 1 partial match", CheckCircle2, "text-emerald-600"],
              [Scale, "Bid Leveling", "7 commercial deviations", AlertTriangle, "text-amber-600"],
              [ShieldCheck, "Compliance", "Aether: Icu 18 kA < 25 kA · p.2", AlertTriangle, "text-red-600"],
              [CalendarClock, "Delivery Risk", "VoltEdge critical: 45 d vs 30 d", Clock, "text-red-600"],
            ].map(([I, a, t, S, c], i) => {
              const Icon = I as typeof Radar;
              const St = S as typeof Radar;
              return (
                <div key={i} className="flex items-start gap-2 border-b border-line py-1.5 last:border-0">
                  <Icon className="mt-0.5 h-3.5 w-3.5 text-ink-400" />
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px] font-medium text-ink-900">{a as string}</p>
                    <p className="truncate text-[10px] text-ink-500">{t as string}</p>
                  </div>
                  <St className={`h-3.5 w-3.5 ${c}`} />
                </div>
              );
            })}
          </div>
          <div className="rounded-lg border border-line bg-surface p-3">
            <p className="mb-2 text-[12px] font-semibold">Pending approvals</p>
            <div className="space-y-1.5 text-[11px]">
              <div className="flex items-center justify-between rounded-md bg-violet-50 px-2 py-1.5 text-violet-700"><span>Award · Switches × 100</span><span>Review</span></div>
              <div className="flex items-center justify-between rounded-md bg-violet-50 px-2 py-1.5 text-violet-700"><span>Technical sign-off</span><span>Review</span></div>
            </div>
          </div>
        </div>
      </div>
      <p className="px-3 pb-1 pt-2 text-right text-[10px] text-ink-400">Product preview · values from the bundled synthetic sample scenario</p>
    </div>
  );
}
