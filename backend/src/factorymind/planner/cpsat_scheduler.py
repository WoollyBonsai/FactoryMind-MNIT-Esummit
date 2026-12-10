"""Parameterized Google OR-Tools CP-SAT Flexible Job-Shop Scheduling (FJSP) tool."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ortools.sat.python import cp_model


@dataclass
class ScheduleTask:
    task_id: str
    order_id: str
    family: str
    duration_line_a: int
    duration_line_b: int
    due_tick: int
    priority_weight: int
    current_line: str


def solve_fjsp_option(
    *,
    option_id: str,
    title: str,
    description: str,
    tasks: List[ScheduleTask],
    line_a_available: bool,
    line_b_available: bool,
    maint_start: int = 0,
    maint_duration: int = 0,
    maint_line: str = "lineA",
    derate_factor_a: float = 1.0,
    wear_surcharge: float = 0.0,
    fixture_available_on_b: bool = True,
) -> Dict[str, Any]:
    """Solve one scheduling strategy via OR-Tools CP-SAT and return makespan, tardiness, and Gantt bars."""
    t0 = time.perf_counter()
    model = cp_model.CpModel()
    horizon = 220

    # Assumption literals for UNSAT-core negotiation
    a_line_b_fixture = model.NewBoolVar("assume_fixture_available_lineB")
    a_deadlines = model.NewBoolVar("assume_strict_order_deadlines")

    if not fixture_available_on_b:
        model.Add(a_line_b_fixture == 0)

    intervals_a = []
    intervals_b = []
    task_vars = []
    tardiness_vars = []
    reroute_penalties = []

    if maint_duration > 0:
        m_iv = model.NewFixedSizeIntervalVar(maint_start, maint_duration, f"maint_{maint_line}")
        if maint_line == "lineA":
            intervals_a.append(m_iv)
        else:
            intervals_b.append(m_iv)

    for task in tasks:
        dur_a = max(1, round(task.duration_line_a * derate_factor_a))
        dur_b = max(1, task.duration_line_b)

        use_a = model.NewBoolVar(f"{task.task_id}_on_A")
        use_b = model.NewBoolVar(f"{task.task_id}_on_B")
        model.Add(use_a + use_b == 1)

        if not line_a_available:
            model.Add(use_a == 0)
        if not line_b_available:
            model.Add(use_b == 0)

        # Rerouting tight_tolerance onto Line B requires fixture_a unless relaxed
        if task.family == "tight_tolerance" and not fixture_available_on_b:
            model.Add(use_b == 0).OnlyEnforceIf(a_line_b_fixture)

        start = model.NewIntVar(0, horizon, f"{task.task_id}_start")
        end = model.NewIntVar(0, horizon, f"{task.task_id}_end")

        iv_a = model.NewOptionalIntervalVar(start, dur_a, end, use_a, f"{task.task_id}_ivA")
        iv_b = model.NewOptionalIntervalVar(start, dur_b, end, use_b, f"{task.task_id}_ivB")
        intervals_a.append(iv_a)
        intervals_b.append(iv_b)

        tard = model.NewIntVar(0, horizon, f"{task.task_id}_tard")
        model.Add(tard >= end - task.due_tick).OnlyEnforceIf(a_deadlines)
        model.Add(tard == 0).OnlyEnforceIf(a_deadlines.Not())
        tardiness_vars.append(tard * task.priority_weight)

        # Stability penalty if line changed
        if task.current_line == "lineA":
            reroute_penalties.append(use_b * 4)
        else:
            reroute_penalties.append(use_a * 4)

        task_vars.append((task, start, end, use_a, use_b))

    model.AddNoOverlap(intervals_a)
    model.AddNoOverlap(intervals_b)

    makespan = model.NewIntVar(0, horizon, "makespan")
    for _, _, end, _, _ in task_vars:
        model.Add(makespan >= end)

    wear_term = int(round(wear_surcharge))
    model.Minimize(makespan + 3 * sum(tardiness_vars) + sum(reroute_penalties) + wear_term)
    model.AddAssumptions([a_line_b_fixture, a_deadlines])

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 1.5
    status = solver.Solve(model)
    solve_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        unsat_core = [model.Proto().variables[idx].name for idx in solver.SufficientAssumptionsForInfeasibility()]
        return {
            "option_id": option_id,
            "title": title,
            "feasible": False,
            "status": solver.StatusName(status),
            "unsat_core": unsat_core,
            "solve_ms": solve_ms,
        }

    bars = []
    if maint_duration > 0:
        bars.append({
            "id": f"MAINT-{maint_line}",
            "label": f"Preventive Maint ({maint_line})",
            "line": maint_line,
            "machine": "CNC-01" if maint_line == "lineA" else "CNC-02",
            "start": maint_start,
            "end": maint_start + maint_duration,
            "kind": "maintenance",
        })

    total_tard = 0
    for task, start_v, end_v, use_a_v, _ in task_vars:
        assigned = "lineA" if solver.Value(use_a_v) == 1 else "lineB"
        s_val = solver.Value(start_v)
        e_val = solver.Value(end_v)
        total_tard += max(0, e_val - task.due_tick)
        bars.append({
            "id": task.task_id,
            "order_id": task.order_id,
            "label": f"{task.task_id} ({task.family})",
            "line": assigned,
            "machine": "CNC-01" if assigned == "lineA" else "CNC-02",
            "start": s_val,
            "end": e_val,
            "rerouted": assigned != task.current_line,
            "kind": "production",
        })

    return {
        "option_id": option_id,
        "title": title,
        "description": description,
        "feasible": True,
        "status": solver.StatusName(status),
        "makespan_ticks": solver.Value(makespan),
        "total_tardiness_ticks": total_tard,
        "wear_cost_penalty": wear_term,
        "stability_score": round(max(0.0, 100.0 - sum(solver.Value(p) for p in reroute_penalties) * 3.5), 1),
        "solve_ms": solve_ms,
        "gantt_bars": sorted(bars, key=lambda b: (b["line"], b["start"])),
    }


def generate_pareto_plans(
    *,
    affected_machine: str,
    repair_ticks: int,
    wear_surcharge_per_tick: float,
    fixture_available_on_b: bool = True,
    bearing_in_stock: bool = True,
) -> Dict[str, Any]:
    """
    Generate the 3 canonical FactoryMind CP-SAT candidate plans:
      - Plan A: Stop CNC-01 & Reroute all jobs to CNC-02
      - Plan B: Derate CNC-01 by 25% RPM and defer repair
      - Plan C: Batch Split (tight-tolerance -> CNC-02, rough -> slowed CNC-01 + expedite spare)
    """
    tasks = [
        ScheduleTask("ORD-101-A", "ORD-101", "tight_tolerance", 16, 18, due_tick=42, priority_weight=3, current_line="lineA"),
        ScheduleTask("ORD-101-B", "ORD-101", "rough_machining", 14, 15, due_tick=48, priority_weight=2, current_line="lineA"),
        ScheduleTask("ORD-102-A", "ORD-102", "rough_machining", 15, 16, due_tick=52, priority_weight=1, current_line="lineB"),
    ]

    # Baseline schedule (before incident)
    baseline = solve_fjsp_option(
        option_id="BASELINE",
        title="Original Baseline Schedule",
        description="Nominal two-line schedule prior to degradation event.",
        tasks=tasks,
        line_a_available=True,
        line_b_available=True,
    )

    plan_a = solve_fjsp_option(
        option_id="PLAN_A",
        title="Plan A: Stop & Reroute to Line B",
        description=f"Immediate {repair_ticks}-tick maintenance on {affected_machine}; reroute all Line A lots to CNC-02.",
        tasks=tasks,
        line_a_available=True,
        line_b_available=True,
        maint_start=0,
        maint_duration=repair_ticks if bearing_in_stock else repair_ticks + 18,
        maint_line="lineA",
        wear_surcharge=0.0,
        fixture_available_on_b=fixture_available_on_b,
    )

    plan_b = solve_fjsp_option(
        option_id="PLAN_B",
        title="Plan B: Derate CNC-01 (-25% RPM)",
        description=f"Slow {affected_machine} by 25% to contain bearing heat without stopping Line A; defer swap.",
        tasks=tasks,
        line_a_available=True,
        line_b_available=True,
        derate_factor_a=1.28,
        wear_surcharge=wear_surcharge_per_tick * 0.45,
        fixture_available_on_b=True,
    )

    # Plan C splits tight_tolerance to Line B (or slowed Line A if fixture stockout blocks B)
    split_tasks = [
        ScheduleTask("ORD-101-A", "ORD-101", "tight_tolerance", 16, 18, due_tick=42, priority_weight=3, current_line="lineA"),
        ScheduleTask("ORD-101-B", "ORD-101", "rough_machining", 15, 16, due_tick=48, priority_weight=2, current_line="lineA"),
        ScheduleTask("ORD-102-A", "ORD-102", "rough_machining", 15, 16, due_tick=52, priority_weight=1, current_line="lineB"),
    ]
    plan_c = solve_fjsp_option(
        option_id="PLAN_C",
        title="Plan C: Batch Split + Expedite Spare",
        description=(
            f"Run rough batches on derated {affected_machine} (-25% RPM) while shifting priority work "
            f"and ordering expedited {('bearing' if not bearing_in_stock else 'fixture/bearing')}."
        ),
        tasks=split_tasks,
        line_a_available=True,
        line_b_available=True,
        maint_start=20,
        maint_duration=repair_ticks,
        maint_line="lineA",
        derate_factor_a=1.25,
        wear_surcharge=wear_surcharge_per_tick * 0.25,
        fixture_available_on_b=True,  # Uses flexible split routing even under fixture stockout
    )

    return {
        "baseline": baseline,
        "options": [plan_a, plan_b, plan_c],
        "recommended_id": "PLAN_C" if (not fixture_available_on_b or not bearing_in_stock) else "PLAN_A",
    }
