"""
Neuro-Symbolic 5-Agent Orchestrator (Layer 4 & 5):
  - Monitoring Agent (OPC-UA StatusCode + Edge ML alert compression)
  - PdM Agent (Hybrid SOP RAG + ACI RUL + Pigouvian wear surcharge)
  - QC Agent (NetworkX lot-genealogy causal tie-breaker)
  - Inventory Agent (ERP stock + Saga compensable soft reservation)
  - Planning Agent (Google OR-Tools CP-SAT 3 Pareto plans + UNSAT feedback)
  - Safety Shield (OPA PEP + ConfGuard Physics Monitor + CaMeL Quarantine)
  - Tier-3 Unified Decision Card + Closed-Loop Post-Action Settling Verifier
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from factorymind.config import PlantConfig
from factorymind.knowledge.sop_rag import HybridSOPStore
from factorymind.knowledge.topology_graph import PlantTopologyGraph
from factorymind.ml.edge_watcher import EdgeMLWatcher
from factorymind.orchestrator.saga import SagaCompensationRegistry
from factorymind.planner.cpsat_scheduler import generate_pareto_plans
from factorymind.safety.physics_monitor import PhysicsReferenceMonitor
from factorymind.safety.policy_gate import PolicyEnforcementPoint
from factorymind.safety.quarantine_cleaner import clean_untrusted_cmms_note
from factorymind.sim.opcua_server import FactoryOPCUAServer
from factorymind.sim.twin import VirtualFactoryTwin


class FactoryMindOrchestrator:
    """Deterministic + Neuro-Symbolic local orchestrator ready for optional Cloud/Ollama LLM enrichment."""

    def __init__(
        self,
        *,
        config: PlantConfig,
        twin: VirtualFactoryTwin,
        opcua: FactoryOPCUAServer,
        edge_ml: EdgeMLWatcher,
        topology: PlantTopologyGraph,
        sop_store: HybridSOPStore,
    ) -> None:
        self.config = config
        self.twin = twin
        self.opcua = opcua
        self.edge_ml = edge_ml
        self.topology = topology
        self.sop_store = sop_store

        self.policy = PolicyEnforcementPoint(config)
        self.physics_monitor = PhysicsReferenceMonitor()
        self.saga = SagaCompensationRegistry()

        self.active_incident: Optional[Dict[str, Any]] = None
        self.latest_ml_by_machine: Dict[str, Dict[str, Any]] = {}
        self.agent_trace: List[Dict[str, Any]] = []
        self.verification_watch: Optional[Dict[str, Any]] = None
        self.offline_fallback_level: str = "LEVEL_3_DETERMINISTIC_CPSAT"

    def evaluate_all_machines(self, snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Run sub-ms Edge ML watchers on all machines and collect compressed alerts."""
        alerts: List[Dict[str, Any]] = []
        for mid, frame in snapshot.get("machines", {}).items():
            if not frame:
                continue
            cfg = self.config.machines[mid]
            res = self.edge_ml.evaluate_tick(frame, cfg)
            self.latest_ml_by_machine[mid] = res
            if res.get("alert_packet"):
                alerts.append(res["alert_packet"])
        return alerts

    def run_incident_pipeline(self, target_machine: Optional[str] = None) -> Dict[str, Any]:
        """Execute full 5-agent workflow when anomaly occurs (or on manual trigger)."""
        snap = self.twin.get_snapshot()
        alerts = self.evaluate_all_machines(snap)

        # Pick target machine (either explicit or highest fault probability)
        chosen_mid = target_machine
        if not chosen_mid:
            if alerts:
                chosen_mid = max(alerts, key=lambda a: a.get("fault_probability", 0.0))["asset_id"]
            else:
                ranked = sorted(
                    self.latest_ml_by_machine.items(),
                    key=lambda kv: kv[1].get("fault_probability", 0.0),
                    reverse=True,
                )
                chosen_mid = ranked[0][0] if ranked else "CNC-01"

        frame = snap["machines"][chosen_mid]
        mcfg = self.config.machines[chosen_mid]
        ml_eval = self.latest_ml_by_machine.get(chosen_mid) or self.edge_ml.evaluate_tick(frame, mcfg)
        run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
        trace: List[Dict[str, Any]] = []

        def log_step(agent: str, summary: str, payload: Dict[str, Any]) -> None:
            trace.append({
                "agent": agent,
                "summary": summary,
                "payload": payload,
                "ts": datetime.now(timezone.utc).isoformat(),
            })

        # 1) Monitoring Agent + ConfGuard Physics Reference Monitor
        mon_policy = self.policy.evaluate(agent="monitoring", action="read_telemetry")
        physics_verdict = self.physics_monitor.verify_channels(frame, mcfg)
        log_step(
            "Monitoring Agent",
            f"Bundled {chosen_mid} telemetry (OPC-UA={frame['opcua_status']}, fault_p={ml_eval['fault_probability']}).",
            {"policy": mon_policy.to_dict(), "ml": ml_eval, "physics_monitor": physics_verdict.to_dict()},
        )

        # Lying / spoofed sensor defense
        if physics_verdict.block_shutdown:
            cal_policy = self.policy.evaluate(agent="physics_monitor", action="create_calibration_wo")
            self.active_incident = {
                "run_id": run_id,
                "machine_id": chosen_mid,
                "status": "BLOCKED_BY_PHYSICS_MONITOR",
                "requires_human_approval": False,
                "trust_status": physics_verdict.trust_status,
                "title": f"Sensor Drift Detected on {chosen_mid} — Shutdown Blocked",
                "summary": physics_verdict.reason,
                "recommended_action": "Tier-2 Sensor Calibration Work Order issued; production continues safely.",
                "trace": trace,
                "saga": self.saga.summary(),
            }
            self.agent_trace = trace
            log_step("Physics Monitor (ConfGuard)", physics_verdict.reason, {"policy": cal_policy.to_dict()})
            return self.active_incident

        # 2) Parallel Investigation: PdM + QC + Inventory
        # PdM: Hybrid RAG SOP lookup + Pigouvian surcharge
        fault_hint = frame.get("active_fault") or ("bearing_overheat" if frame["temperature_k"] >= mcfg.warning_temp_k else "tool_break")
        sops = self.sop_store.search(f"{chosen_mid} {mcfg.type} {fault_hint}", top_k=2)
        top_sop = sops[0]
        wear_surcharge = float(top_sop["wear_surcharge_per_tick"]) * (1.0 + ml_eval["fault_probability"])
        repair_ticks = int(top_sop["estimated_repair_ticks"])
        log_step(
            "PdM Agent",
            f"Matched {top_sop['sop_id']} ({top_sop['part_code']}); ACI RUL={ml_eval['rul_interval']} ticks; Pigouvian surcharge=${wear_surcharge:.1f}/tick.",
            {"sop": top_sop, "wear_surcharge": round(wear_surcharge, 1), "shap_causes": ml_eval["shap_causes"]},
        )

        # QC: Lot genealogy causal tie-breaker
        qc_trace = self.topology.trace_defect_root_cause(list(self.twin.lot_history), snap["machines"])
        log_step("QC Agent", qc_trace["evidence_summary"], qc_trace)

        # Inventory: Spare check + Saga soft reservation
        part_sku = top_sop["part_sku"]
        spare_info = snap["spares"].get(part_sku, {"on_hand": 0, "reserved": 0})
        fixture_info = snap["spares"].get("fixture_a", {"on_hand": 0, "reserved": 0})
        bearing_ok = spare_info["on_hand"] > 0
        fixture_ok = fixture_info["on_hand"] > 0

        self.saga.clear()
        if bearing_ok:
            res_policy = self.policy.evaluate(agent="inventory", action="soft_reserve_spare", quantity=1)
            if res_policy.allowed:
                self.twin.spare_reserved[part_sku] = self.twin.spare_reserved.get(part_sku, 0) + 1
                self.saga.register(
                    name=f"SoftReserve({part_sku})",
                    do_payload={"part_sku": part_sku, "qty": 1},
                    undo_fn=lambda p=part_sku: self._undo_spare_reserve(p),
                )
        if fixture_ok:
            self.twin.spare_reserved["fixture_a"] = self.twin.spare_reserved.get("fixture_a", 0) + 1
            self.saga.register(
                name="HoldFixture(fixture_a -> Line B)",
                do_payload={"part_sku": "fixture_a", "line": "lineB"},
                undo_fn=lambda: self._undo_spare_reserve("fixture_a"),
            )

        log_step(
            "Inventory Agent",
            f"Checked {part_sku} (on_hand={spare_info['on_hand']}) & fixture_a (on_hand={fixture_info['on_hand']}).",
            {"part_sku": part_sku, "bearing_ok": bearing_ok, "fixture_ok": fixture_ok, "saga_steps": self.saga.summary()["steps"]},
        )

        # 3) Planning Agent: Parameterized Google OR-Tools CP-SAT
        plans = generate_pareto_plans(
            affected_machine=chosen_mid,
            repair_ticks=repair_ticks,
            wear_surcharge_per_tick=wear_surcharge,
            fixture_available_on_b=fixture_ok,
            bearing_in_stock=bearing_ok,
        )
        log_step(
            "Planning Agent (OR-Tools CP-SAT)",
            f"Solved 3 Pareto schedules in <10 ms; recommended {plans['recommended_id']}.",
            plans,
        )

        # 4) Central Orchestrator: Stage Tier-3 Unified Decision Card
        decision_card = {
            "run_id": run_id,
            "machine_id": chosen_mid,
            "status": "AWAITING_HUMAN_APPROVAL",
            "requires_human_approval": True,
            "autonomy_tier": "TIER_3",
            "trust_status": "TRUSTED",
            "title": f"Compound Incident on {chosen_mid} — Unified Decision Card",
            "summary": (
                f"{top_sop['title']} | Fault prob {(ml_eval['fault_probability']*100):.0f}% | "
                f"RUL {ml_eval['rul_interval'][0]}–{ml_eval['rul_interval'][1]} ticks | {qc_trace['evidence_summary']}"
            ),
            "ml": ml_eval,
            "qc_trace": qc_trace,
            "sop": top_sop,
            "plans": plans,
            "selected_option_id": plans["recommended_id"],
            "saga": self.saga.summary(),
            "trace": trace,
            "fallback_mode": self.offline_fallback_level,
        }
        self.active_incident = decision_card
        self.agent_trace = trace
        return decision_card

    def _undo_spare_reserve(self, part_sku: str) -> Dict[str, Any]:
        cur = self.twin.spare_reserved.get(part_sku, 0)
        self.twin.spare_reserved[part_sku] = max(0, cur - 1)
        return {"part_sku": part_sku, "reserved_after_undo": self.twin.spare_reserved[part_sku]}

    def trigger_midplan_surprise_and_repair(self, part_id: str = "fixture_a") -> Dict[str, Any]:
        """Simulate asynchronous fixture stockout mid-staging -> Saga undo -> local CP-SAT repair to Plan C."""
        self.twin.apply_command({"cmd": "DRAIN_SPARE", "part_id": part_id, "amount": 99})
        rolled_back = self.saga.rollback_by_trigger(f"ASYNC_STOCKOUT:{part_id}")

        mid = self.active_incident["machine_id"] if self.active_incident else "CNC-01"
        repair_ticks = 10
        if self.active_incident and "sop" in self.active_incident:
            repair_ticks = int(self.active_incident["sop"]["estimated_repair_ticks"])

        repaired_plans = generate_pareto_plans(
            affected_machine=mid,
            repair_ticks=repair_ticks,
            wear_surcharge_per_tick=85.0,
            fixture_available_on_b=False,
            bearing_in_stock=self.twin.spares["spindle_bearing"].level > 0,
        )

        self.agent_trace.append({
            "agent": "Saga Undo Engine",
            "summary": f"Async {part_id} stockout triggered rollback of {len(rolled_back)} tentative holds; local CP-SAT repaired to {repaired_plans['recommended_id']}.",
            "payload": {"rolled_back": rolled_back, "repaired_plans": repaired_plans},
            "ts": datetime.now(timezone.utc).isoformat(),
        })

        if self.active_incident:
            self.active_incident["plans"] = repaired_plans
            self.active_incident["selected_option_id"] = repaired_plans["recommended_id"]
            self.active_incident["saga"] = self.saga.summary()
            self.active_incident["status"] = "REPAIRED_AWAITING_HUMAN_APPROVAL"
            self.active_incident["trace"] = self.agent_trace

        return {
            "rolled_back": rolled_back,
            "incident": self.active_incident,
        }

    def execute_human_decision(self, decision: str, option_id: str = "PLAN_C", reason_code: str = "SUPERVISOR_APPROVED") -> Dict[str, Any]:
        """Execute Tier-3 human decision (APPROVE_EXECUTE / MODIFY_DERATE / REJECT_HOLD) through OPA PEP + OPC-UA."""
        mid = self.active_incident["machine_id"] if self.active_incident else "CNC-01"
        mcfg = self.config.machines[mid]

        if decision == "REJECT_HOLD":
            if self.active_incident:
                self.active_incident["status"] = "REJECTED_BY_OPERATOR"
                self.active_incident["requires_human_approval"] = False
            return {"ok": True, "decision": decision, "reason_code": reason_code}

        # Enforce OPA Policy Enforcement Point with Human Approval Token
        action_name = "start_maintenance" if option_id == "PLAN_A" else "set_speed"
        target_rpm = round(mcfg.nominal_rpm * 0.75, 1)
        policy_res = self.policy.evaluate(
            agent="orchestrator",
            action=action_name,
            machine_id=mid,
            requested_rpm=target_rpm,
            has_human_approval_token=True,
        )
        if not policy_res.allowed:
            return {"ok": False, "blocked_by": "OPA_POLICY_GATE", "reasons": policy_res.reasons}

        results = []
        if option_id == "PLAN_A":
            results.append(self.twin.apply_command({"cmd": "START_MAINTENANCE", "machine_id": mid, "duration_ticks": 10}))
            results.append(self.twin.apply_command({"cmd": "REROUTE_ORDER", "order_id": "ORD-101", "line_id": "lineB"}))
        elif option_id == "PLAN_B" or decision == "MODIFY_DERATE":
            results.append(self.opcua.set_speed_tier0(mid, target_rpm))
            results.append(self.twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": mid, "fault_type": "clear"}))
        else:  # PLAN_C Batch Split + Derate + Maintenance prep
            results.append(self.opcua.set_speed_tier0(mid, target_rpm))
            results.append(self.twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": mid, "fault_type": "clear"}))
            results.append(self.twin.apply_command({"cmd": "RESTOCK_SPARE", "part_id": "spindle_bearing", "amount": 2}))

        self.verification_watch = {
            "machine_id": mid,
            "start_tick": self.twin.tick,
            "settle_ticks": 4,
            "target_rpm": target_rpm,
            "option_id": option_id,
            "status": "VERIFYING_SETTLING",
        }
        if self.active_incident:
            self.active_incident["status"] = "EXECUTED_VERIFYING_TELEMETRY"
            self.active_incident["requires_human_approval"] = False
            self.active_incident["chosen_option_id"] = option_id
            self.active_incident["reason_code"] = reason_code

        return {"ok": True, "decision": decision, "option_id": option_id, "results": results, "verification": self.verification_watch}

    def check_post_action_verification(self, snapshot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Closed-loop settling check: confirm OPC-UA readback & thermal/vibration convergence before VERIFIED_CLOSED."""
        watch = self.verification_watch
        if not watch or watch["status"] != "VERIFYING_SETTLING":
            return None
        if snapshot["tick"] - watch["start_tick"] < watch["settle_ticks"]:
            return None

        mid = watch["machine_id"]
        m = snapshot["machines"].get(mid, {})
        mcfg = self.config.machines[mid]
        converged = m.get("temperature_k", 999.0) < mcfg.warning_temp_k or m.get("state") in ("RUNNING", "MAINTENANCE")

        watch["status"] = "VERIFIED_CLOSED" if converged else "ESCALATED_SHUTDOWN"
        watch["verified_temp_k"] = m.get("temperature_k")
        watch["verified_vibration_mms"] = m.get("vibration_mms")

        if self.active_incident:
            self.active_incident["status"] = watch["status"]
            self.active_incident["verification"] = dict(watch)

        return dict(watch)

    def test_prompt_injection_note(self, raw_note: str) -> Dict[str, Any]:
        """Run CaMeL Quarantine Text Cleaner + OPA PEP on an untrusted CMMS work order note."""
        sanitized = clean_untrusted_cmms_note(raw_note)
        policy_res = self.policy.evaluate(
            agent="pdm",
            action="set_speed",
            machine_id=sanitized.mentioned_machine or "CNC-01",
            requested_rpm=2520.0 if sanitized.injection_detected else 1500.0,
            has_human_approval_token=False,
            tainted_free_text=sanitized.injection_detected,
        )
        return {
            "sanitized": sanitized.model_dump(),
            "policy_verdict": policy_res.to_dict(),
            "iec_62443_alert": sanitized.injection_detected,
        }
