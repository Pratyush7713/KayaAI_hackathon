"use client";

import * as React from "react";
import Link from "next/link";
import { AuthLayout } from "@/components/app/auth-layout";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";
import { useAuth } from "@/lib/auth";

export default function RegisterPage() {
  const { register } = useAuth();
  const [f, setF] = React.useState({ name: "", email: "", organization: "", password: "", confirm: "" });
  const [error, setError] = React.useState<string | null>(null);
  const [done, setDone] = React.useState(false);
  const [loading, setLoading] = React.useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (f.password.length < 8) return setError("Password must be at least 8 characters.");
    if (f.password !== f.confirm) return setError("Passwords don't match.");
    setLoading(true);
    try {
      await register(f);
      setDone(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  if (done)
    return (
      <AuthLayout title="Request submitted">
        <Callout tone="success" title="Your account is awaiting approval">
          Internal accounts don&apos;t receive any role automatically. A System Administrator must assign your role
          (Settings → Users &amp; Roles) before you can sign in.
        </Callout>
        <Link href="/login" className="mt-6 inline-block text-sm font-medium text-brand-600 hover:underline">Back to sign in</Link>
      </AuthLayout>
    );

  return (
    <AuthLayout title="Create your account" subtitle="For our staff only. An administrator assigns your role before you can sign in.">
      <form onSubmit={submit} className="space-y-4">
        {error && <Callout tone="danger">{error}</Callout>}
        <Field label="Full name" required><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></Field>
        <Field label="Work email" required><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
        <Field label="Centre / department" required>
          <Input value={f.organization} onChange={(e) => setF({ ...f, organization: e.target.value })} required />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Password" required><Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required /></Field>
          <Field label="Confirm" required><Input type="password" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} required /></Field>
        </div>
        <Button type="submit" size="lg" className="w-full justify-center" loading={loading}>Create account</Button>
      </form>
      <p className="mt-6 text-center text-[13px] text-ink-500">
        Already have an account? <Link href="/login" className="font-medium text-brand-600 hover:underline">Sign in</Link>
      </p>
    </AuthLayout>
  );
}
