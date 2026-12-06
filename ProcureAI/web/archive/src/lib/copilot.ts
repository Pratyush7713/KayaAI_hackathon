/**
 * Applies the Copilot's effects to the workspace, so a request, RFQ, PO or delivery
 * created in chat shows up on the same pages as one created by hand.
 */
import * as React from "react";
import type { CopilotEffect } from "./api/types";
import type { ProcurementRequest, Rfq, PurchaseOrder, Notification, Stage } from "./demo/seed";
import { useWorkspace } from "./workspace";
import { usePipeline } from "./api/hooks";
import { buildDelivery } from "./po";

export function useApplyEffects() {
  const ws = useWorkspace();
  const { reload } = usePipeline();
  return React.useCallback(
    (effects: CopilotEffect[]) => {
      for (const e of effects) {
        switch (e.type) {
          case "add_request":
            ws.addRequest(e.request as unknown as ProcurementRequest);
            break;
          case "set_stage":
            ws.setStage(e.requestId, e.stage as Stage);
            break;
          case "upsert_rfq":
            ws.upsertRfq(e.rfq as unknown as Rfq);
            break;
          case "upsert_po":
            ws.upsertPo(e.po as unknown as PurchaseOrder);
            break;
          case "issue_po": {
            const po = e.po as unknown as PurchaseOrder;
            ws.upsertPo(po);
            ws.upsertDelivery(buildDelivery(po));
            ws.setStage(po.requestId, "delivery");
            ws.notify({ kind: "approval", title: "Purchase order issued", body: `${po.id} for ${po.product} × ${po.quantity}. Please confirm the order.`, href: "/vendor/deliveries", audience: po.vendorId });
            break;
          }
          case "notify":
            ws.notify(e.notification as unknown as Omit<Notification, "id" | "at" | "read" | "demo">);
            break;
          case "reload_pipeline":
            reload();
            break;
        }
      }
    },
    [ws, reload],
  );
}
