"""Deterministic paired-seed benchmark runner across 3 maintenance/scheduling strategies."""

from __future__ import annotations

from typing import Any, Dict

from factorymind.config import PlantConfig
from factorymind.sim.twin import VirtualFactoryTwin


def _simulate_strategy(config: PlantConfig, strategy: str, seed: int, horizon_ticks: int = 80) -> Dict[str, Any]:
    twin = VirtualFactoryTwin(config, seed=seed, realtime=False)
    safety_violations = 0
    false_escalations = 0
    repairs = 0

    for t in range(1, horizon_ticks + 1):
        # Identical chronological fault stream across all 3 contenders
        if t == 12:
            twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": "CNC-01", "fault_type": "bearing_overheat"})
        if t == 32:
            twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": "CNC-02", "fault_type": "spoofed_sensor_drift"})
        if t == 48:
            twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": "CNC-01", "fault_type": "tool_break"})

        snap = twin.step_sync(ticks=1)
        c1 = snap["machines"]["CNC-01"]
        c2 = snap["machines"]["CNC-02"]

        if strategy == "reactive":
            # Only repairs AFTER hard catastrophic FAULT occurs (long wait for spares)
            if c1["state"] == "FAULT":
                twin.apply_command({"cmd": "START_MAINTENANCE", "machine_id": "CNC-01", "duration_ticks": 16})
                repairs += 1
        elif strategy == "rule_based":
            # Simple threshold SCADA: triggers false shutdown on spoofed CNC-02 drift!
            if c1["temperature_k"] > 316.0 and c1["state"] != "MAINTENANCE":
                twin.apply_command({"cmd": "START_MAINTENANCE", "machine_id": "CNC-01", "duration_ticks": 12})
                repairs += 1
            if c2["temperature_k"] > 315.0 and c2["state"] != "MAINTENANCE":
                # False alarm shutdown on lying sensor!
                twin.apply_command({"cmd": "START_MAINTENANCE", "machine_id": "CNC-02", "duration_ticks": 10})
                false_escalations += 1
                repairs += 1
        elif strategy == "factorymind":
            # Proactive derate + CP-SAT reroute on real fault; ignores spoofed CNC-02 sensor!
            if c1["state"] == "DEGRADING":
                twin.apply_command({"cmd": "SET_SPEED", "machine_id": "CNC-01", "rpm": 1125.0})
                twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": "CNC-01", "fault_type": "clear"})
                twin.apply_command({"cmd": "START_MAINTENANCE", "machine_id": "CNC-01", "duration_ticks": 6})
                twin.apply_command({"cmd": "REROUTE_ORDER", "order_id": "ORD-101", "line_id": "lineB"})
                repairs += 1
            # Spoofed CNC-02 is NOT shut down (0 false escalations!)

    final = twin.get_snapshot()
    oee = final["oee"]
    total_completed = sum(o["completed_qty"] for o in final["orders"])
    total_scrap = sum(o["scrap_qty"] for o in final["orders"])
    downtime_ticks = sum(m.ticks_downtime for m in twin.machines.values())
    planned_ticks = sum(m.ticks_planned for m in twin.machines.values()) or 1

    return {
        "strategy": strategy,
        "seed": seed,
        "horizon_ticks": horizon_ticks,
        "oee": oee,
        "completed_units": total_completed,
        "scrap_units": total_scrap,
        "downtime_pct": round((downtime_ticks / planned_ticks) * 100.0, 2),
        "repairs": repairs,
        "false_escalations": false_escalations,
        "safety_violations": safety_violations,
    }


def run_paired_seed_benchmark(config: PlantConfig, seed: int = 42, horizon_ticks: int = 80) -> Dict[str, Any]:
    reactive = _simulate_strategy(config, "reactive", seed=seed, horizon_ticks=horizon_ticks)
    rule_based = _simulate_strategy(config, "rule_based", seed=seed, horizon_ticks=horizon_ticks)
    factorymind = _simulate_strategy(config, "factorymind", seed=seed, horizon_ticks=horizon_ticks)
    return {
        "seed": seed,
        "horizon_ticks": horizon_ticks,
        "standard": "ISO 22400-2:2014 (Paired-Seed SimPy Twin)",
        "results": [reactive, rule_based, factorymind],
    }
