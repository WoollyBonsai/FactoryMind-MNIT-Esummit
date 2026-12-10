"""SimPy 2-line virtual factory twin with finite buffers, spares, technicians, and genealogy."""

from __future__ import annotations

import queue
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

import simpy

from factorymind.config import PlantConfig
from factorymind.sim.physics import MachinePhysicsState, step_machine_physics


@dataclass
class WorkLot:
    lot_id: str
    order_id: str
    family: str
    assigned_line: str
    cnc_machine: Optional[str] = None
    drill_machine: Optional[str] = None
    assy_machine: str = "ASSY-01"
    qc_passed: bool = True
    surface_roughness_um: float = 0.8
    created_tick: int = 0
    completed_tick: Optional[int] = None


class VirtualFactoryTwin:
    """
    Thread-isolated SimPy digital twin implementing:
      - Line A: CNC-01 -> DRILL-01
      - Line B: CNC-02 -> DRILL-02
      - Shared: ASSY-01 -> QC-01 -> PACK-01
      - Finite WIP buffers, spare-part warehouse, and technician resource pool
      - Thread-safe command_queue (inbound) and outbound_queue (telemetry + events)
    """

    def __init__(self, config: PlantConfig, seed: int = 42, realtime: bool = True) -> None:
        self.config = config
        self.seed = seed
        self.realtime = realtime
        self.rng = random.Random(seed)

        self.command_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self.outbound_queue: queue.Queue[dict[str, Any]] = queue.Queue()

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self.tick: int = 0
        self.machines: Dict[str, MachinePhysicsState] = {}
        self.buffers: Dict[str, simpy.Store] = {}
        self.spares: Dict[str, simpy.Container] = {}
        self.spare_reserved: Dict[str, int] = {}
        self.lot_history: Deque[dict[str, Any]] = deque(maxlen=200)
        self.telemetry_ring: Dict[str, Deque[dict[str, Any]]] = {}
        self.orders: Dict[str, dict[str, Any]] = {}

        self._lot_counter = 0
        self._last_published_telemetry: Dict[str, dict[str, Any]] = {}
        self._init_world()

    def _init_world(self) -> None:
        with self._lock:
            self.tick = 0
            self._lot_counter = 0
            self._last_published_telemetry.clear()
            self.lot_history.clear()
            self.rng = random.Random(self.seed)

            if self.realtime:
                self.env = simpy.RealtimeEnvironment(
                    factor=self.config.plant.tick_interval_sec,
                    strict=False,
                )
            else:
                self.env = simpy.Environment()

            self.machines = {
                mid: MachinePhysicsState(machine_id=mid, config=mcfg)
                for mid, mcfg in self.config.machines.items()
            }
            self.telemetry_ring = {mid: deque(maxlen=300) for mid in self.config.machines}

            self.buffers = {
                bid: simpy.Store(self.env, capacity=bcfg.capacity)
                for bid, bcfg in self.config.buffers.items()
            }
            for bid, bcfg in self.config.buffers.items():
                for _ in range(bcfg.initial):
                    lot = self._new_lot(order_id="ORD-101", family="tight_tolerance", assigned_line="lineA")
                    self.buffers[bid].put(lot)

            self.spares = {
                sid: simpy.Container(self.env, capacity=scfg.capacity, init=scfg.initial)
                for sid, scfg in self.config.spares.items()
            }
            self.spare_reserved = {sid: 0 for sid in self.config.spares}
            self.technicians = simpy.Resource(self.env, capacity=self.config.resources.technicians)

            self.orders = {
                "ORD-101": {
                    "order_id": "ORD-101",
                    "part_family": "tight_tolerance",
                    "quantity": 40,
                    "completed_qty": 0,
                    "scrap_qty": 0,
                    "priority": 1,
                    "assigned_line": "lineA",
                    "status": "IN_PROGRESS",
                    "due_tick": 240,
                },
                "ORD-102": {
                    "order_id": "ORD-102",
                    "part_family": "rough_machining",
                    "quantity": 35,
                    "completed_qty": 0,
                    "scrap_qty": 0,
                    "priority": 2,
                    "assigned_line": "lineB",
                    "status": "IN_PROGRESS",
                    "due_tick": 280,
                },
            }

            # Register SimPy processes
            self.env.process(self._line_source_process("lineA", "CNC-01", "buf_cnc01_drill01", "ORD-101"))
            self.env.process(self._line_source_process("lineB", "CNC-02", "buf_cnc02_drill02", "ORD-102"))
            self.env.process(self._stage_process("DRILL-01", "buf_cnc01_drill01", "buf_lines_assy01"))
            self.env.process(self._stage_process("DRILL-02", "buf_cnc02_drill02", "buf_lines_assy01"))
            self.env.process(self._stage_process("ASSY-01", "buf_lines_assy01", "buf_assy01_qc01"))
            self.env.process(self._qc_process())
            self.env.process(self._pack_process())
            self.env.process(self._physics_and_telemetry_clock())

    def _new_lot(self, order_id: str, family: str, assigned_line: str) -> WorkLot:
        self._lot_counter += 1
        return WorkLot(
            lot_id=f"LOT-{self._lot_counter:05d}",
            order_id=order_id,
            family=family,
            assigned_line=assigned_line,
            created_tick=self.tick,
        )

    def _line_source_process(self, line_id: str, cnc_id: str, out_buf_id: str, default_order: str):
        while True:
            m = self.machines[cnc_id]
            if m.state in ("FAULT", "MAINTENANCE"):
                yield self.env.timeout(1)
                continue

            # Pick active order assigned to this line (supports dynamic rerouting)
            order = self._pick_order_for_line(line_id, default_order)
            lot = self._new_lot(order["order_id"], order["part_family"], line_id)
            lot.cnc_machine = cnc_id
            m.active_job_id = order["order_id"]
            m.active_lot_id = lot.lot_id

            speed_factor = max(0.5, m.config.nominal_rpm / max(1.0, m.target_rpm))
            cycle = max(1, round(m.config.cycle_time_ticks * speed_factor))
            yield self.env.timeout(cycle)

            if m.state in ("FAULT", "MAINTENANCE"):
                continue

            # Surface roughness influenced by CNC vibration & tool wear
            roughness = 0.75 + max(0.0, m.vibration_mms - m.config.nominal_vibration_mms) * 0.45
            roughness += max(0.0, m.tool_wear_min - 80.0) * 0.01
            lot.surface_roughness_um = round(roughness + self.rng.gauss(0.0, 0.05), 3)

            buf = self.buffers[out_buf_id]
            if len(buf.items) >= buf.capacity:
                m.state = "BLOCKED"
            yield buf.put(lot)
            if m.state == "BLOCKED":
                m.state = "RUNNING"

    def _stage_process(self, machine_id: str, in_buf_id: str, out_buf_id: str):
        while True:
            m = self.machines[machine_id]
            if m.state in ("FAULT", "MAINTENANCE"):
                yield self.env.timeout(1)
                continue

            in_buf = self.buffers[in_buf_id]
            if len(in_buf.items) == 0:
                m.state = "STARVED"
            lot: WorkLot = yield in_buf.get()
            if m.state == "STARVED":
                m.state = "RUNNING"

            if machine_id.startswith("DRILL"):
                lot.drill_machine = machine_id
            elif machine_id == "ASSY-01":
                lot.assy_machine = machine_id

            m.active_job_id = lot.order_id
            m.active_lot_id = lot.lot_id
            yield self.env.timeout(m.config.cycle_time_ticks)

            out_buf = self.buffers[out_buf_id]
            if len(out_buf.items) >= out_buf.capacity:
                m.state = "BLOCKED"
            yield out_buf.put(lot)
            if m.state == "BLOCKED":
                m.state = "RUNNING"

    def _qc_process(self):
        qc = self.machines["QC-01"]
        in_buf = self.buffers["buf_assy01_qc01"]
        out_buf = self.buffers["buf_qc01_pack01"]
        while True:
            if qc.state in ("FAULT", "MAINTENANCE"):
                yield self.env.timeout(1)
                continue
            lot: WorkLot = yield in_buf.get()
            qc.active_job_id = lot.order_id
            qc.active_lot_id = lot.lot_id
            yield self.env.timeout(qc.config.cycle_time_ticks)

            # Threshold for surface roughness scrap (Ra > 1.85 um)
            lot.qc_passed = lot.surface_roughness_um <= 1.85
            qc.total_units += 1
            if lot.qc_passed:
                qc.good_units += 1
                yield out_buf.put(lot)
            else:
                order = self.orders.get(lot.order_id)
                if order:
                    order["scrap_qty"] += 1
                self._record_lot(lot)

    def _pack_process(self):
        pack = self.machines["PACK-01"]
        in_buf = self.buffers["buf_qc01_pack01"]
        while True:
            if pack.state in ("FAULT", "MAINTENANCE"):
                yield self.env.timeout(1)
                continue
            lot: WorkLot = yield in_buf.get()
            pack.active_job_id = lot.order_id
            pack.active_lot_id = lot.lot_id
            yield self.env.timeout(pack.config.cycle_time_ticks)
            lot.completed_tick = self.tick
            pack.total_units += 1
            pack.good_units += 1
            order = self.orders.get(lot.order_id)
            if order:
                order["completed_qty"] += 1
            self._record_lot(lot)

    def _record_lot(self, lot: WorkLot) -> None:
        entry = {
            "lot_id": lot.lot_id,
            "order_id": lot.order_id,
            "cnc_machine": lot.cnc_machine or "CNC-01",
            "drill_machine": lot.drill_machine or "DRILL-01",
            "assy_machine": lot.assy_machine,
            "qc_passed": lot.qc_passed,
            "surface_roughness_um": lot.surface_roughness_um,
            "tick": self.tick,
        }
        self.lot_history.append(entry)
        self.outbound_queue.put({"type": "lot_completed", "data": entry})

    def _pick_order_for_line(self, line_id: str, default_order: str) -> dict[str, Any]:
        for order in self.orders.values():
            if order["assigned_line"] == line_id and order["status"] == "IN_PROGRESS":
                return order
        return self.orders[default_order]

    def _physics_and_telemetry_clock(self):
        while True:
            self._drain_commands()
            self.tick += 1
            ts_iso = datetime.now(timezone.utc).isoformat()
            tick_frames = []

            with self._lock:
                for mid, m in self.machines.items():
                    is_proc = m.state not in ("IDLE", "BLOCKED", "STARVED", "FAULT", "MAINTENANCE")
                    snap = step_machine_physics(
                        m,
                        ambient_temp_k=self.config.plant.ambient_temp_k,
                        rng=self.rng,
                        is_processing=is_proc,
                    )
                    snap["tick"] = self.tick
                    snap["ts"] = ts_iso
                    snap["plant_id"] = self.config.plant.plant_id
                    self.telemetry_ring[mid].append(snap)
                    tick_frames.append(snap)

                    # Report-by-Exception deadband check for UNS publishing
                    if self._exceeds_deadband(mid, snap):
                        self._last_published_telemetry[mid] = snap
                        self.outbound_queue.put({"type": "uns_telemetry", "data": snap})

                snapshot = self._build_snapshot_locked(ts_iso)

            self.outbound_queue.put({"type": "plant_tick", "data": snapshot})
            yield self.env.timeout(1)

    def _exceeds_deadband(self, mid: str, snap: dict[str, Any]) -> bool:
        prev = self._last_published_telemetry.get(mid)
        if prev is None:
            return True
        if prev["state"] != snap["state"] or prev["opcua_status"] != snap["opcua_status"]:
            return True
        db = self.config.telemetry.deadband
        return (
            abs(snap["temperature_k"] - prev["temperature_k"]) >= db.temperature_k
            or abs(snap["vibration_mms"] - prev["vibration_mms"]) >= db.vibration_mms
            or abs(snap["torque_nm"] - prev["torque_nm"]) >= db.torque_nm
            or abs(snap["rpm"] - prev["rpm"]) >= db.rpm
            or abs(snap["tool_wear_min"] - prev["tool_wear_min"]) >= db.tool_wear_min
        )

    def _drain_commands(self) -> None:
        while True:
            try:
                cmd = self.command_queue.get_nowait()
            except queue.Empty:
                break
            self.apply_command(cmd)

    def apply_command(self, cmd: dict[str, Any]) -> dict[str, Any]:
        """Execute a deterministic command inside the twin (fault injection, speed, repair, reset)."""
        action = cmd.get("cmd")
        with self._lock:
            if action == "INJECT_FAULT":
                mid = cmd["machine_id"]
                fault = cmd["fault_type"]
                m = self.machines[mid]
                if fault == "clear":
                    m.active_fault = None
                    m.spoof_temp_bias_k = 0.0
                    m.opcua_status = "Good"
                    m.state = "RUNNING"
                else:
                    m.active_fault = fault
                    if fault == "sensor_disconnect":
                        m.opcua_status = "Bad_SensorFailure"
                return {"ok": True, "machine_id": mid, "fault_type": fault}

            if action == "DRAIN_SPARE":
                part = cmd.get("part_id", "spindle_bearing")
                qty = int(cmd.get("amount", 1))
                c = self.spares[part]
                take = min(int(c.level), qty)
                if take > 0:
                    c.get(take)
                return {"ok": True, "part_id": part, "remaining": int(c.level)}

            if action == "RESTOCK_SPARE":
                part = cmd.get("part_id", "spindle_bearing")
                qty = int(cmd.get("amount", 2))
                c = self.spares[part]
                space = c.capacity - c.level
                add = min(int(space), qty)
                if add > 0:
                    c.put(add)
                return {"ok": True, "part_id": part, "level": int(c.level)}

            if action == "SET_SPEED":
                mid = cmd["machine_id"]
                rpm = float(cmd["rpm"])
                m = self.machines[mid]
                # Tier 0 envelope enforcement inside twin as well
                if rpm > m.config.max_safe_rpm or rpm < m.config.min_safe_rpm:
                    return {
                        "ok": False,
                        "blocked_by": "TIER_0_HARDWARE_ENVELOPE",
                        "reason": f"RPM {rpm} outside [{m.config.min_safe_rpm}, {m.config.max_safe_rpm}]",
                    }
                m.target_rpm = rpm
                return {"ok": True, "machine_id": mid, "target_rpm": rpm}

            if action == "START_MAINTENANCE":
                mid = cmd["machine_id"]
                duration = int(cmd.get("duration_ticks", 10))
                self.env.process(self._repair_process(mid, duration))
                return {"ok": True, "machine_id": mid, "duration_ticks": duration}

            if action == "REROUTE_ORDER":
                order_id = cmd["order_id"]
                new_line = cmd["line_id"]
                if order_id in self.orders:
                    self.orders[order_id]["assigned_line"] = new_line
                    return {"ok": True, "order_id": order_id, "assigned_line": new_line}
                return {"ok": False, "reason": f"Unknown order {order_id}"}

            if action == "RESET_PLANT":
                self._init_world()
                return {"ok": True, "reset": True}

            return {"ok": False, "reason": f"Unknown command {action}"}

    def _repair_process(self, machine_id: str, duration_ticks: int):
        m = self.machines[machine_id]
        m.state = "MAINTENANCE"
        with self.technicians.request() as req:
            yield req
            yield self.env.timeout(duration_ticks)
        m.reset_nominal()
        self.outbound_queue.put({
            "type": "maintenance_completed",
            "data": {"machine_id": machine_id, "tick": self.tick},
        })

    def compute_oee_iso22400(self) -> dict[str, Any]:
        """ISO 22400-2:2014 standardized OEE = Availability * Effectiveness * Quality."""
        planned_total = sum(m.ticks_planned for m in self.machines.values()) or 1
        running_total = sum(m.ticks_running for m in self.machines.values())
        availability = min(1.0, running_total / planned_total)

        # Speed effectiveness relative to nominal RPM
        ratios = []
        for m in self.machines.values():
            if m.state not in ("FAULT", "MAINTENANCE") and m.config.nominal_rpm > 0:
                ratios.append(min(1.0, m.rpm / m.config.nominal_rpm))
        effectiveness = sum(ratios) / len(ratios) if ratios else 0.9

        qc = self.machines["QC-01"]
        quality = (qc.good_units / qc.total_units) if qc.total_units > 0 else 0.99

        oee = availability * effectiveness * quality
        return {
            "availability": round(availability * 100.0, 2),
            "effectiveness": round(effectiveness * 100.0, 2),
            "quality": round(quality * 100.0, 2),
            "oee": round(oee * 100.0, 2),
        }

    def _build_snapshot_locked(self, ts_iso: Optional[str] = None) -> dict[str, Any]:
        ts_iso = ts_iso or datetime.now(timezone.utc).isoformat()
        machines_snap = {
            mid: (self.telemetry_ring[mid][-1] if self.telemetry_ring[mid] else {})
            for mid in self.machines
        }
        buffers_snap = {
            bid: {
                "level": len(buf.items),
                "capacity": buf.capacity,
            }
            for bid, buf in self.buffers.items()
        }
        spares_snap = {
            sid: {
                "on_hand": int(c.level),
                "reserved": self.spare_reserved.get(sid, 0),
                "capacity": int(c.capacity),
                "reorder_point": self.config.spares[sid].reorder_point,
                "lead_time_ticks": self.config.spares[sid].lead_time_ticks,
            }
            for sid, c in self.spares.items()
        }
        return {
            "tick": self.tick,
            "ts": ts_iso,
            "plant_id": self.config.plant.plant_id,
            "machines": machines_snap,
            "buffers": buffers_snap,
            "spares": spares_snap,
            "technicians": {
                "in_use": self.technicians.count,
                "capacity": self.technicians.capacity,
            },
            "orders": list(self.orders.values()),
            "oee": self.compute_oee_iso22400(),
            "recent_lots": list(self.lot_history)[-10:],
        }

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._build_snapshot_locked()

    def get_history(self, machine_id: Optional[str] = None, limit: int = 120) -> Dict[str, List[dict[str, Any]]]:
        with self._lock:
            if machine_id:
                return {machine_id: list(self.telemetry_ring.get(machine_id, []))[-limit:]}
            return {mid: list(ring)[-limit:] for mid, ring in self.telemetry_ring.items()}

    def step_sync(self, ticks: int = 1) -> dict[str, Any]:
        """Deterministic stepping helper for headless tests (when realtime=False)."""
        target = self.env.now + ticks
        self.env.run(until=target)
        return self.get_snapshot()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="simpy-twin", daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.env.run(until=self.env.now + 1)
            except Exception:
                time.sleep(0.1)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
