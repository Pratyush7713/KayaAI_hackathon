# KayaAI web app

Next.js 15 (App Router), TypeScript, Tailwind v4. See the [project README](../README.md) for the full picture.

```bash
npm install
npm run dev        # http://localhost:3000, expects the API at http://localhost:8000
npm run build && npm start
```

`NEXT_PUBLIC_API_URL` sets the API address as the *browser* sees it (build-time).

| Folder | Contents |
|---|---|
| `src/app/` | `/` (redirect), auth pages, `/app/*` internal pages: overview, assistant, inquiries, orders, vendors, activity, settings. No vendor-facing pages. |
| `src/components/kaya/` | Chat cards (shortlist + RFQ gate, live status, plan, orders, trust), vendor drawer (quotation, negotiation, authenticity), tags |
| `src/components/ui/` | Design-system primitives (button, card, table, tabs, dialog, toast, form) |
| `src/components/app/` | Shell (sidebar, sim clock, notifications), page header, deployment status |
| `src/lib/kaya.ts` | Typed API client, response types, formatting (₹, dates) |
| `src/lib/live.tsx` | One poller for chat, clock and approvals; pages refetch when the server state changes |
| `src/lib/roles.ts` | Internal roles; only the Procurement Manager approves |
| `src/lib/auth.tsx` | Prototype auth (localStorage). Swap for OIDC/SSO without changing callers. |
| `archive/` | The previous workspace and supplier portal, kept for reference and excluded from build and lint |
