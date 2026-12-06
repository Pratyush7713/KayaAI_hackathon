"use client";

import * as React from "react";
import Link from "next/link";
import { AuthLayout } from "@/components/app/auth-layout";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Callout } from "@/components/ui/misc";
import { useAuth } from "@/lib/auth";

export default function ForgotPasswordPage() {
  const { requestPasswordReset } = useAuth();
  const [email, setEmail] = React.useState("");
  const [sent, setSent] = React.useState(false);
  const [loading, setLoading] = React.useState(false);
  return (
    <AuthLayout title="Reset your password" subtitle="Enter your work email and we'll start a reset.">
      {sent ? (
        <Callout tone="info" title="Prototype: no email was sent">
          In a deployed system the identity provider would email a reset link to <b>{email}</b>. This prototype has no mail
          service connected; ask your System Administrator to reset the account.
        </Callout>
      ) : (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setLoading(true);
            await requestPasswordReset(email);
            setLoading(false);
            setSent(true);
          }}
          className="space-y-4"
        >
          <Field label="Work email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
          <Button type="submit" size="lg" className="w-full justify-center" loading={loading}>Send reset link</Button>
        </form>
      )}
      <Link href="/login" className="mt-6 inline-block text-sm font-medium text-brand-600 hover:underline">Back to sign in</Link>
    </AuthLayout>
  );
}
