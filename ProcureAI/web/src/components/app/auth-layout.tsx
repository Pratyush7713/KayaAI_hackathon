import { Logo } from "./logo";
import { ShieldCheck, FileSearch, Lock } from "lucide-react";

export function AuthLayout({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_minmax(0,560px)]">
      <div className="relative hidden overflow-hidden bg-ink-950 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="absolute inset-0 opacity-[0.07] [background-image:linear-gradient(white_1px,transparent_1px),linear-gradient(90deg,white_1px,transparent_1px)] [background-size:40px_40px]" />
        <Logo invert className="relative" />
        <div className="relative max-w-md">
          <p className="text-3xl font-semibold leading-tight tracking-tight">Tell it what you need. It does the buying, and asks before anything important.</p>
          <ul className="mt-8 space-y-4 text-[14px] text-white/70">
            <li className="flex gap-3"><FileSearch className="h-5 w-5 shrink-0 text-brand-200" />Finds trustworthy vendors in our database, drafts the RFQ and negotiates with each vendor&apos;s agent.</li>
            <li className="flex gap-3"><ShieldCheck className="h-5 w-5 shrink-0 text-brand-200" />Sending an RFQ and placing an order always need a Procurement Manager&apos;s approval.</li>
            <li className="flex gap-3"><Lock className="h-5 w-5 shrink-0 text-brand-200" />Tracks every delivery by itself and warns you when a vendor slips.</li>
          </ul>
        </div>
        <p className="relative text-xs text-white/40">Kaya AI Grand Challenge · Track 03 · Vertical Agents</p>
      </div>
      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <Logo className="mb-10 lg:hidden" />
          <h1 className="text-2xl font-semibold tracking-tight text-ink-950">{title}</h1>
          {subtitle && <p className="mt-1.5 text-sm text-ink-500">{subtitle}</p>}
          <div className="mt-8">{children}</div>
        </div>
      </div>
    </div>
  );
}
