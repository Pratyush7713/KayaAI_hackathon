"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { useAuth } from "@/lib/auth";

/** Internal tool: no public landing page. Signed-in staff go to the app, everyone else to sign-in. */
export default function Home() {
  const { user, ready } = useAuth();
  const router = useRouter();
  React.useEffect(() => {
    if (ready) router.replace(user ? "/app/assistant" : "/login");
  }, [ready, user, router]);
  return <div className="flex min-h-screen items-center justify-center text-ink-400"><Loader2 className="h-5 w-5 animate-spin" /></div>;
}
