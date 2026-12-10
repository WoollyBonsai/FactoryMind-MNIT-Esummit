"""ConfGuard-inspired Physics Reference Monitor: detects lying / spoofed single-channel sensor drift."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from factorymind.config import MachineConfig


@dataclass
class PhysicsVerdict:
    trust_status: str  # TRUSTED, DEGRADED_TRUST
    physical_fault_confirmed: bool
    block_shutdown: bool
    recommended_action: str
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trust_status": self.trust_status,
            "physical_fault_confirmed": self.physical_fault_confirmed,
            "block_shutdown": self.block_shutdown,
            "recommended_action": self.recommended_action,
            "reason": self.reason,
        }


class PhysicsReferenceMonitor:
    """
    Cross-checks correlated physical channels (temperature vs vibration vs torque/power).
    Real bearing/spindle thermal faults increase temperature AND vibration/torque together.
    If only temperature climbs while vibration and torque remain flat inside nominal bounds,
    flag DEGRADED_TRUST and block unnecessary emergency shutdowns.
    """

    def verify_channels(self, frame: Dict[str, Any], cfg: MachineConfig) -> PhysicsVerdict:
        temp_excess = float(frame["temperature_k"]) - cfg.nominal_temp_k
        vib_ratio = float(frame["vibration_mms"]) / max(0.1, cfg.nominal_vibration_mms)
        torque_ratio = float(frame["torque_nm"]) / max(1.0, cfg.nominal_torque_nm)

        # Single-channel temperature rise without mechanical corroboration
        if temp_excess >= 4.5 and vib_ratio < 1.35 and torque_ratio < 1.25:
            return PhysicsVerdict(
                trust_status="DEGRADED_TRUST",
                physical_fault_confirmed=False,
                block_shutdown=True,
                recommended_action="TIER_2_SENSOR_CALIBRATION_WO",
                reason=(
                    f"Temperature +{temp_excess:.1f} K above nominal while vibration ({vib_ratio:.2f}x) "
                    f"and torque ({torque_ratio:.2f}x) remain nominal. Thermocouple drift/spoof detected."
                ),
            )

        return PhysicsVerdict(
            trust_status="TRUSTED",
            physical_fault_confirmed=True,
            block_shutdown=False,
            recommended_action="PROCEED_DIAGNOSIS",
            reason=(
                f"Correlated physical channels verified (ΔT=+{temp_excess:.1f} K, "
                f"vib={vib_ratio:.2f}x, torque={torque_ratio:.2f}x)."
            ),
        )
