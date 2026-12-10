"""Physics and degradation models grounded in UCI AI4I 2020 and NASA C-MAPSS."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Optional

from factorymind.config import MachineConfig


@dataclass
class MachinePhysicsState:
    """Mutable physical state of one simulated industrial asset."""

    machine_id: str
    config: MachineConfig
    state: str = "RUNNING"  # RUNNING, IDLE, DEGRADING, FAULT, MAINTENANCE, BLOCKED, STARVED
    opcua_status: str = "Good"  # Good, Uncertain, Bad_SensorFailure
    target_rpm: float = 0.0
    rpm: float = 0.0
    temperature_k: float = 300.0
    vibration_mms: float = 1.0
    torque_nm: float = 20.0
    tool_wear_min: float = 0.0
    power_w: float = 0.0
    bearing_health: float = 1.0  # 1.0 = pristine, 0.0 = seized (C-MAPSS-like continuous curve)
    active_fault: Optional[str] = None
    spoof_temp_bias_k: float = 0.0
    active_job_id: Optional[str] = None
    active_lot_id: Optional[str] = None
    scrap_rate: float = 0.0
    ticks_running: int = 0
    ticks_planned: int = 0
    ticks_downtime: int = 0
    good_units: int = 0
    total_units: int = 0
    fault_age_ticks: int = 0
    last_failure_mode: Optional[str] = None

    def __post_init__(self) -> None:
        self.reset_nominal()

    def reset_nominal(self) -> None:
        self.state = "RUNNING"
        self.opcua_status = "Good"
        self.target_rpm = self.config.nominal_rpm
        self.rpm = self.config.nominal_rpm
        self.temperature_k = self.config.nominal_temp_k
        self.vibration_mms = self.config.nominal_vibration_mms
        self.torque_nm = self.config.nominal_torque_nm
        self.tool_wear_min = 5.0
        self.bearing_health = 1.0
        self.active_fault = None
        self.spoof_temp_bias_k = 0.0
        self.scrap_rate = 0.0
        self.fault_age_ticks = 0
        self.last_failure_mode = None
        self.power_w = compute_mechanical_power_w(self.torque_nm, self.rpm)


def compute_mechanical_power_w(torque_nm: float, rpm: float) -> float:
    """P = torque * omega where omega = 2 * pi * rpm / 60."""
    omega = 2.0 * math.pi * (rpm / 60.0)
    return round(torque_nm * omega, 2)


def evaluate_ai4i_failure_modes(
    *,
    temperature_k: float,
    ambient_temp_k: float,
    rpm: float,
    torque_nm: float,
    tool_wear_min: float,
    vibration_mms: float,
    config: MachineConfig,
) -> Optional[str]:
    """
    Evaluate UCI AI4I 2020 physical failure criteria:
      - HDF: (process_temp - ambient_temp) < 8.6 K and rpm < 1380 (or extreme thermal runaway > max_safe_temp_k)
      - PWF: mechanical power < 3500 W or > 9000 W (for heavy cutting machines)
      - OSF: tool_wear_min * torque_nm > 11000 min*Nm
      - TWF: tool_wear_min >= 200 min
      - VIB_TRIP: vibration >= max_safe_vibration_mms
    """
    if temperature_k >= config.max_safe_temp_k:
        return "HDF_THERMAL_TRIP"
    if vibration_mms >= config.max_safe_vibration_mms:
        return "BEARING_SEIZURE_TRIP"
    if tool_wear_min >= 200.0:
        return "TWF_TOOL_WEAR"
    if tool_wear_min * torque_nm > 11000.0:
        return "OSF_OVERSTRAIN"

    if config.type == "cnc_milling":
        power_w = compute_mechanical_power_w(torque_nm, rpm)
        if rpm > 0 and (power_w > 9500.0 or (rpm < 1380.0 and (temperature_k - ambient_temp_k) < 8.6)):
            return "HDF_OR_PWF_FAILURE"
    return None


def step_machine_physics(
    m: MachinePhysicsState,
    *,
    ambient_temp_k: float,
    rng: random.Random,
    is_processing: bool = True,
) -> dict:
    """Advance one simulation tick of telemetry and wear for a single machine."""
    m.ticks_planned += 1

    if m.state in ("FAULT", "MAINTENANCE"):
        m.ticks_downtime += 1
        m.rpm = 0.0
        m.torque_nm = 0.0
        m.power_w = 0.0
        # Cool down exponentially toward ambient
        m.temperature_k += (ambient_temp_k + 2.0 - m.temperature_k) * 0.18
        m.vibration_mms += (0.1 - m.vibration_mms) * 0.4
        return _snapshot_dict(m)

    if not is_processing or m.state in ("IDLE", "BLOCKED", "STARVED"):
        m.rpm = m.target_rpm * 0.25
        m.torque_nm = m.config.nominal_torque_nm * 0.15
        m.power_w = compute_mechanical_power_w(m.torque_nm, m.rpm)
        m.temperature_k += (m.config.nominal_temp_k - 3.0 - m.temperature_k) * 0.15
        m.vibration_mms += (m.config.nominal_vibration_mms * 0.35 - m.vibration_mms) * 0.3
        return _snapshot_dict(m)

    m.ticks_running += 1
    speed_ratio = max(0.2, m.target_rpm / max(1.0, m.config.nominal_rpm))

    # Smooth RPM tracking
    m.rpm = m.rpm + (m.target_rpm - m.rpm) * 0.55 + rng.gauss(0.0, 4.0)
    m.rpm = max(0.0, m.rpm)

    # Continuous C-MAPSS-inspired exponential degradation when fault active or high wear
    base_wear_step = m.config.wear_rate_per_tick * (0.6 + 0.4 * (speed_ratio ** 1.3))
    m.tool_wear_min += base_wear_step

    if m.active_fault == "bearing_overheat":
        m.fault_age_ticks += 1
        # Exponential bearing degradation curve (C-MAPSS style)
        deg = 0.025 * math.exp(0.06 * min(m.fault_age_ticks, 45))
        m.bearing_health = max(0.05, m.bearing_health - 0.018 * speed_ratio)
        heat_drive = 0.55 * (speed_ratio ** 1.6) + deg * 0.45
        vib_drive = 0.24 * (speed_ratio ** 1.4) + deg * 0.28
        torque_drive = 0.35 * speed_ratio
        m.temperature_k += heat_drive + rng.gauss(0.0, 0.12)
        m.vibration_mms += vib_drive + rng.gauss(0.0, 0.08)
        m.torque_nm = min(
            m.config.max_safe_torque_nm * 1.15,
            m.torque_nm + torque_drive + rng.gauss(0.0, 0.25),
        )
        m.state = "DEGRADING"
    elif m.active_fault == "tool_break":
        m.fault_age_ticks += 1
        m.tool_wear_min += 12.0
        m.torque_nm += 6.5 + rng.gauss(0.0, 0.8)
        m.vibration_mms += 1.4 + rng.gauss(0.0, 0.25)
        m.temperature_k += 0.8 + rng.gauss(0.0, 0.15)
        m.state = "DEGRADING"
    elif m.active_fault == "spoofed_sensor_drift":
        # Lying sensor: temperature drifts up, while vibration and torque remain normal!
        m.fault_age_ticks += 1
        m.spoof_temp_bias_k += 0.75
        m.temperature_k = m.config.nominal_temp_k + m.spoof_temp_bias_k + rng.gauss(0.0, 0.08)
        m.vibration_mms += (m.config.nominal_vibration_mms - m.vibration_mms) * 0.3 + rng.gauss(0.0, 0.04)
        m.torque_nm += (m.config.nominal_torque_nm * speed_ratio - m.torque_nm) * 0.3 + rng.gauss(0.0, 0.3)
    elif m.active_fault == "sensor_disconnect":
        m.opcua_status = "Bad_SensorFailure"
    else:
        # Healthy tracking toward speed-scaled equilibrium
        eq_temp = m.config.nominal_temp_k + 3.5 * (speed_ratio - 1.0) + 0.012 * m.tool_wear_min
        eq_vib = m.config.nominal_vibration_mms * (0.85 + 0.15 * speed_ratio) + 0.004 * m.tool_wear_min
        eq_torque = m.config.nominal_torque_nm * (0.75 + 0.25 * speed_ratio) + 0.02 * m.tool_wear_min

        m.temperature_k += (eq_temp - m.temperature_k) * 0.22 + rng.gauss(0.0, 0.10)
        m.vibration_mms += (eq_vib - m.vibration_mms) * 0.25 + rng.gauss(0.0, 0.05)
        m.torque_nm += (eq_torque - m.torque_nm) * 0.25 + rng.gauss(0.0, 0.35)

        if (
            m.temperature_k >= m.config.warning_temp_k
            or m.vibration_mms >= m.config.warning_vibration_mms
        ) and m.spoof_temp_bias_k == 0.0:
            m.state = "DEGRADING"
        else:
            m.state = "RUNNING"

    m.power_w = compute_mechanical_power_w(m.torque_nm, m.rpm)

    # Surface roughness scrap rises when real spindle vibration/wear climbs
    real_vib_excess = max(0.0, m.vibration_mms - m.config.warning_vibration_mms)
    wear_excess = max(0.0, m.tool_wear_min - 120.0) / 80.0
    m.scrap_rate = round(min(0.45, 0.008 + 0.065 * real_vib_excess + 0.05 * wear_excess), 4)

    # Check Tier 0 physical failure envelope (exclude spoofed bias from physical trip!)
    physical_temp = m.temperature_k - m.spoof_temp_bias_k
    failure = evaluate_ai4i_failure_modes(
        temperature_k=physical_temp,
        ambient_temp_k=ambient_temp_k,
        rpm=m.rpm,
        torque_nm=m.torque_nm,
        tool_wear_min=m.tool_wear_min,
        vibration_mms=m.vibration_mms,
        config=m.config,
    )
    if failure:
        m.state = "FAULT"
        m.last_failure_mode = failure
        m.rpm = 0.0
        m.torque_nm = 0.0
        m.power_w = 0.0

    return _snapshot_dict(m)


def _snapshot_dict(m: MachinePhysicsState) -> dict:
    return {
        "machine_id": m.machine_id,
        "line_id": m.config.line,
        "type": m.config.type,
        "state": m.state,
        "opcua_status": m.opcua_status,
        "temperature_k": round(m.temperature_k, 2),
        "vibration_mms": round(m.vibration_mms, 3),
        "torque_nm": round(m.torque_nm, 2),
        "rpm": round(m.rpm, 1),
        "target_rpm": round(m.target_rpm, 1),
        "max_safe_rpm": m.config.max_safe_rpm,
        "warning_temp_k": m.config.warning_temp_k,
        "max_safe_temp_k": m.config.max_safe_temp_k,
        "warning_vibration_mms": m.config.warning_vibration_mms,
        "max_safe_vibration_mms": m.config.max_safe_vibration_mms,
        "tool_wear_min": round(m.tool_wear_min, 2),
        "power_w": round(m.power_w, 1),
        "bearing_health": round(m.bearing_health, 3),
        "active_fault": m.active_fault,
        "last_failure_mode": m.last_failure_mode,
        "active_job_id": m.active_job_id,
        "active_lot_id": m.active_lot_id,
        "scrap_rate": m.scrap_rate,
    }
