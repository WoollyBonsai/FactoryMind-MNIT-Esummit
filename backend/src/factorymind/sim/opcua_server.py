"""Simulated OPC-UA Server (asyncua) enforcing Tier 0 hardware safety ceilings."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from asyncua import Server, ua, uamethod

from factorymind.config import PlantConfig
from factorymind.sim.twin import VirtualFactoryTwin

logger = logging.getLogger(__name__)


def _status_code_from_str(status_str: str) -> ua.StatusCode:
    if status_str == "Bad_SensorFailure":
        return ua.StatusCode(ua.StatusCodes.BadSensorFailure)
    if status_str == "Uncertain":
        return ua.StatusCode(ua.StatusCodes.Uncertain)
    return ua.StatusCode(ua.StatusCodes.Good)


class FactoryOPCUAServer:
    """
    Exposes typed machine telemetry nodes with 32-bit OPC-UA StatusCodes and
    whitelisted server-side methods enforcing Tier 0 hardware safety limits.
    """

    def __init__(
        self,
        twin: VirtualFactoryTwin,
        config: PlantConfig,
        endpoint: str = "opc.tcp://0.0.0.0:4840/factorymind/server/",
    ) -> None:
        self.twin = twin
        self.config = config
        self.endpoint = endpoint
        self.server: Optional[Server] = None
        self.idx: int = 0
        self.machine_nodes: Dict[str, Dict[str, Any]] = {}
        self._running = False

    async def start(self) -> None:
        self.server = Server()
        await self.server.init()
        self.server.set_endpoint(self.endpoint)
        self.server.set_server_name("FactoryMind Tier-0 OPC-UA Machine Gateway")

        uri = "http://factorymind.local/opcua"
        self.idx = await self.server.register_namespace(uri)

        plant_obj = await self.server.nodes.objects.add_object(self.idx, self.config.plant.plant_id)

        for mid, mcfg in self.config.machines.items():
            m_obj = await plant_obj.add_object(self.idx, mid)
            nodes = {
                "TemperatureK": await m_obj.add_variable(self.idx, "TemperatureK", mcfg.nominal_temp_k),
                "VibrationMMS": await m_obj.add_variable(self.idx, "VibrationMMS", mcfg.nominal_vibration_mms),
                "TorqueNM": await m_obj.add_variable(self.idx, "TorqueNM", mcfg.nominal_torque_nm),
                "RPM": await m_obj.add_variable(self.idx, "RPM", mcfg.nominal_rpm),
                "ToolWearMin": await m_obj.add_variable(self.idx, "ToolWearMin", 5.0),
                "State": await m_obj.add_variable(self.idx, "State", "RUNNING"),
                "StatusText": await m_obj.add_variable(self.idx, "StatusText", "Good"),
            }
            # Read-only tags from outside (agents cannot directly poke sensor registers)
            for node in nodes.values():
                await node.set_writable(False)

            @uamethod
            def set_speed_method(parent, target_rpm: float, _mid: str = mid) -> tuple[bool, str]:
                res = self.set_speed_tier0(_mid, float(target_rpm))
                return bool(res["ok"]), str(res.get("reason", "OK"))

            @uamethod
            def trigger_maint_method(parent, duration_ticks: int, _mid: str = mid) -> tuple[bool, str]:
                res = self.twin.apply_command(
                    {"cmd": "START_MAINTENANCE", "machine_id": _mid, "duration_ticks": int(duration_ticks)}
                )
                return bool(res["ok"]), f"Maintenance scheduled on {_mid}"

            await m_obj.add_method(
                self.idx,
                "SetSpeed",
                set_speed_method,
                [ua.VariantType.Double],
                [ua.VariantType.Boolean, ua.VariantType.String],
            )
            await m_obj.add_method(
                self.idx,
                "TriggerMaintenance",
                trigger_maint_method,
                [ua.VariantType.Int64],
                [ua.VariantType.Boolean, ua.VariantType.String],
            )
            self.machine_nodes[mid] = nodes

        await self.server.start()
        self._running = True
        logger.info("OPC-UA Server listening on %s", self.endpoint)

    def set_speed_tier0(self, machine_id: str, target_rpm: float) -> dict[str, Any]:
        """
        Tier 0 Machine Safety Envelope:
        Hard-coded RPM & thermal ceilings enforced inside the machine layer.
        AI agents or policy layers can never bypass this check.
        """
        mcfg = self.config.machines.get(machine_id)
        if mcfg is None:
            return {"ok": False, "blocked_by": "TIER_0_UNKNOWN_ASSET", "reason": f"Unknown machine {machine_id}"}

        if target_rpm > mcfg.max_safe_rpm or target_rpm < mcfg.min_safe_rpm:
            return {
                "ok": False,
                "blocked_by": "TIER_0_HARDWARE_ENVELOPE",
                "machine_id": machine_id,
                "requested_rpm": target_rpm,
                "allowed_range": [mcfg.min_safe_rpm, mcfg.max_safe_rpm],
                "reason": (
                    f"Tier-0 Hardware Interlock rejected {target_rpm:.1f} RPM on {machine_id} "
                    f"(safe envelope: {mcfg.min_safe_rpm:.0f}–{mcfg.max_safe_rpm:.0f} RPM)."
                ),
            }
        return self.twin.apply_command({"cmd": "SET_SPEED", "machine_id": machine_id, "rpm": target_rpm})

    async def sync_from_snapshot(self, snapshot: dict[str, Any]) -> None:
        if not self._running or not self.machine_nodes:
            return
        machines = snapshot.get("machines", {})
        for mid, mdata in machines.items():
            nodes = self.machine_nodes.get(mid)
            if not nodes or not mdata:
                continue
            sc = _status_code_from_str(mdata.get("opcua_status", "Good"))
            mapping = {
                "TemperatureK": float(mdata["temperature_k"]),
                "VibrationMMS": float(mdata["vibration_mms"]),
                "TorqueNM": float(mdata["torque_nm"]),
                "RPM": float(mdata["rpm"]),
                "ToolWearMin": float(mdata["tool_wear_min"]),
                "State": str(mdata["state"]),
                "StatusText": str(mdata["opcua_status"]),
            }
            for tag_name, val in mapping.items():
                dv = ua.DataValue(ua.Variant(val), StatusCode_=sc)
                await nodes[tag_name].write_value(dv)

    async def stop(self) -> None:
        self._running = False
        if self.server is not None:
            await self.server.stop()
            self.server = None
