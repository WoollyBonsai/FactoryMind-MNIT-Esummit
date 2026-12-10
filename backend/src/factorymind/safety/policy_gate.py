"""OPA-aligned Policy Enforcement Point (PEP) evaluating agent RBAC, bounds, and approval tokens."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from factorymind.config import PlantConfig


@dataclass
class PolicyDecision:
    allowed: bool
    reasons: List[str]
    autonomy_tier: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reasons": self.reasons,
            "autonomy_tier": self.autonomy_tier,
        }


class PolicyEnforcementPoint:
    """Deterministic code-based gate mirroring policies/factory_safety.rego outside AI weights."""

    READ_ACTIONS = {"read_telemetry", "search_sop", "trace_genealogy", "simulate_schedule"}
    TIER2_ACTIONS = {"soft_reserve_spare", "create_calibration_wo", "draft_maintenance_ticket"}
    TIER3_ACTIONS = {"set_speed", "reroute_order", "start_maintenance", "apply_schedule"}

    def __init__(self, config: PlantConfig) -> None:
        self.config = config

    def evaluate(
        self,
        *,
        agent: str,
        action: str,
        machine_id: str | None = None,
        requested_rpm: float | None = None,
        quantity: int = 1,
        has_human_approval_token: bool = False,
        tainted_free_text: bool = False,
    ) -> PolicyDecision:
        reasons: List[str] = []

        if tainted_free_text:
            reasons.append("PROMPT_INJECTION_TAINT_DETECTED")

        if action in self.READ_ACTIONS:
            if not reasons:
                return PolicyDecision(True, ["READ_ONLY_TIER1_ALLOWED"], "TIER_1")
            return PolicyDecision(False, reasons, "TIER_1")

        if agent == "monitoring":
            reasons.append("INSUFFICIENT_ROLE_PRIVILEGE:monitoring_is_read_only")
            return PolicyDecision(False, reasons, "TIER_1")

        if action in self.TIER2_ACTIONS:
            if action == "soft_reserve_spare" and agent not in ("inventory", "orchestrator"):
                reasons.append("INSUFFICIENT_ROLE_PRIVILEGE:only_inventory_can_reserve")
            if quantity <= 0 or quantity > 5:
                reasons.append("EXCEEDS_TIER2_RESERVE_CAP")
            return PolicyDecision(len(reasons) == 0, reasons or ["TIER2_COMPENSABLE_ALLOWED"], "TIER_2")

        if action in self.TIER3_ACTIONS:
            if agent not in ("orchestrator", "planning", "pdm"):
                reasons.append("INSUFFICIENT_ROLE_PRIVILEGE")
            if action == "set_speed" and machine_id and requested_rpm is not None:
                mcfg = self.config.machines.get(machine_id)
                if mcfg is None:
                    reasons.append("UNKNOWN_ASSET")
                elif requested_rpm > mcfg.max_safe_rpm or requested_rpm < mcfg.min_safe_rpm:
                    reasons.append(
                        f"EXCEEDS_TIER0_RPM_ENVELOPE:{requested_rpm}_not_in_[{mcfg.min_safe_rpm},{mcfg.max_safe_rpm}]"
                    )
            if not has_human_approval_token:
                reasons.append("MISSING_HUMAN_APPROVAL_TOKEN")
            return PolicyDecision(len(reasons) == 0, reasons or ["TIER3_APPROVED_ALLOWED"], "TIER_3")

        return PolicyDecision(False, ["UNLISTED_ACTION_DENY_BY_DEFAULT"], "TIER_3")
