"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AuthLayout } from "@/components/app/auth-layout";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";
import { useAuth, SEED_USERS, DEMO_PASSWORD } from "@/lib/auth";
import { ROLE_LABEL, ROLE_NOTE, type Role } from "@/lib/roles";

function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const next = useSearchParams().get("next");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);

  const submit = async (e?: React.FormEvent, creds?: { email: string; password: string }) => {
    e?.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await login(creds?.email ?? email, creds?.password ?? password);
      router.push(next && next.startsWith("/app") ? next : "/app/assistant");
    } catch (err) {
      setError((err as Error).message);
      setLoading(false);
    }
  };

  return (
    <>
      <form onSubmit={submit} className="space-y-4">
        {error && <Callout tone="danger">{error}</Callout>}
        <Field label="Work email">
          <Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required placeholder="you@company.com" />
        </Field>
        <Field label="Password">
          <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <div className="flex items-center justify-between text-[13px]">
          <span />
          <Link href="/forgot-password" className="text-brand-600 hover:underline">Forgot password?</Link>
        </div>
        <Button type="submit" className="w-full justify-center" size="lg" loading={loading}>Sign in</Button>
      </form>
      <p className="mt-6 text-center text-[13px] text-ink-500">
        New to KayaAI? <Link href="/register" className="font-medium text-brand-600 hover:underline">Create an account</Link>
      </p>

      <div className="mt-8 rounded-xl border border-dashed border-line-strong p-4">
        <p className="text-[12px] font-medium uppercase tracking-wide text-ink-500">Prototype demo accounts</p>
        <p className="mt-1 text-[12px] text-ink-400">Password for all: <code className="font-mono">{DEMO_PASSWORD}</code>. Authentication is mocked in the browser.</p>
        <div className="mt-3 grid gap-1.5">
          {SEED_USERS.map((u) => (
            <button
              key={u.id}
              onClick={() => submit(undefined, { email: u.email, password: DEMO_PASSWORD })}
              className="flex items-center justify-between rounded-lg border border-line px-3 py-2 text-left text-[13px] hover:border-brand-200 hover:bg-brand-50/50"
            >
              <span>
                <span className="block font-medium text-ink-900">{u.name} · {ROLE_LABEL[u.role as Role]}</span>
                <span className="block text-[11.5px] text-ink-500">{ROLE_NOTE[u.role as Role]}</span>
              </span>
              <span className="text-[12px] text-ink-400">{u.email}</span>
            </button>
          ))}
        </div>
      </div>
    </>
  );
}

export default function LoginPage() {
  return (
    <AuthLayout title="Sign in to KayaAI" subtitle="For staff of our centres and head office. Vendors don't sign in here.">
      <React.Suspense>
        <LoginForm />
      </React.Suspense>
    </AuthLayout>
  );
}
