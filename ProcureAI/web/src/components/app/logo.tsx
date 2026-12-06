import Link from "next/link";
import { cn } from "@/lib/utils";

export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn("h-7 w-7", className)} aria-hidden>
      <rect width="32" height="32" rx="8" className="fill-ink-950" />
      <path d="M10 8v16M10 16l8-8M13 13l7 11" stroke="white" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <circle cx="23" cy="9" r="2.4" className="fill-brand-500" />
    </svg>
  );
}

export function Logo({ href = "/", className, invert }: { href?: string; className?: string; invert?: boolean }) {
  return (
    <Link href={href} className={cn("inline-flex items-center gap-2", className)}>
      <LogoMark />
      <span className={cn("text-[17px] font-semibold tracking-tight", invert ? "text-white" : "text-ink-950")}>
        Kaya<span className="text-brand-600">AI</span>
      </span>
    </Link>
  );
}
