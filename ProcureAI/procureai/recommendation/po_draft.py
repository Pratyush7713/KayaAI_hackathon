"""Purchase order draft generator — always requires human authorization before issue."""

from __future__ import annotations

from typing import Any, Optional

from procureai.schemas.common import new_id, utc_now
from procureai.schemas.leveling import Quotation
from procureai.schemas.requirement import ProcurementRequirement


def draft_purchase_order(
    requirement: ProcurementRequirement,
    quotation: Quotation,
    *,
    approved_by: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "po_id": new_id("PO"),
        "status": "DRAFT_PENDING_AUTHORIZATION",
        "created_at": utc_now().isoformat(),
        "authorized": False,
        "approved_by": approved_by,
        "buyer_project": requirement.project_name,
        "requirement_id": requirement.requirement_id,
        "supplier": {
            "vendor_id": quotation.vendor_id,
            "vendor_name": quotation.vendor_name,
        },
        "line": {
            "product": requirement.product,
            "model": quotation.product_model,
            "quantity": quotation.quantity or requirement.quantity,
            "unit": requirement.unit,
            "unit_price": quotation.unit_price,
            "currency": quotation.currency,
            "base_total": quotation.base_total,
            "taxes": quotation.taxes,
        },
        "delivery": {
            "location": requirement.delivery_location,
            "delivery_days": quotation.delivery_days,
            "required_deadline_days": requirement.delivery_deadline_days,
        },
        "commercial": {
            "payment_terms": quotation.payment_terms,
            "warranty_months": quotation.warranty_months,
            "quotation_id": quotation.quotation_id,
        },
        "notes": "Draft only. Official issuance requires authorized human approval.",
    }
