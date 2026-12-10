"""TimescaleDB / PostgreSQL persistence repository with graceful offline fallback."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)


class TelemetryRepository:
    """Async PostgreSQL/TimescaleDB repository for telemetry, orders, spares, lots, and audit."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.pool: Optional[AsyncConnectionPool] = None
        self.connected: bool = False
        self.last_error: Optional[str] = None

    async def connect(self) -> bool:
        try:
            self.pool = AsyncConnectionPool(
                conninfo=self.database_url,
                min_size=1,
                max_size=6,
                open=False,
                timeout=3.0,
            )
            await self.pool.open(wait=True, timeout=4.0)
            async with self.pool.connection() as conn:
                await conn.execute("SELECT 1;")
            self.connected = True
            self.last_error = None
            logger.info("Connected to TimescaleDB/PostgreSQL.")
            return True
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            logger.warning("TimescaleDB unavailable (%s); running in memory-only mode.", exc)
            if self.pool is not None:
                await self.pool.close()
                self.pool = None
            return False

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None
        self.connected = False

    async def seed_initial_state(self, snapshot: Dict[str, Any]) -> None:
        if not self.connected or self.pool is None:
            return
        async with self.pool.connection() as conn:
            for order in snapshot.get("orders", []):
                await conn.execute(
                    """
                    INSERT INTO production_orders (order_id, part_family, quantity, completed_qty, scrap_qty, priority, assigned_line, status, due_tick)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (order_id) DO UPDATE SET
                        completed_qty = EXCLUDED.completed_qty,
                        scrap_qty = EXCLUDED.scrap_qty,
                        assigned_line = EXCLUDED.assigned_line,
                        status = EXCLUDED.status;
                    """,
                    (
                        order["order_id"],
                        order["part_family"],
                        order["quantity"],
                        order["completed_qty"],
                        order["scrap_qty"],
                        order["priority"],
                        order["assigned_line"],
                        order["status"],
                        order["due_tick"],
                    ),
                )
            for part_id, sdata in snapshot.get("spares", {}).items():
                await conn.execute(
                    """
                    INSERT INTO spare_inventory (part_id, on_hand, reserved, reorder_point, lead_time_ticks)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (part_id) DO UPDATE SET
                        on_hand = EXCLUDED.on_hand,
                        reserved = EXCLUDED.reserved,
                        updated_at = NOW();
                    """,
                    (
                        part_id,
                        sdata["on_hand"],
                        sdata["reserved"],
                        sdata["reorder_point"],
                        sdata["lead_time_ticks"],
                    ),
                )

    async def insert_telemetry(self, frame: Dict[str, Any]) -> None:
        if not self.connected or self.pool is None:
            return
        try:
            async with self.pool.connection() as conn:
                await conn.execute(
                    """
                    INSERT INTO telemetry_events (
                        ts, tick, plant_id, line_id, machine_id,
                        temperature_k, vibration_mms, torque_nm, rpm, tool_wear_min,
                        power_w, state, opcua_status, active_job_id, failure_mode, scrap_rate
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (
                        frame["ts"],
                        frame["tick"],
                        frame["plant_id"],
                        frame["line_id"],
                        frame["machine_id"],
                        frame["temperature_k"],
                        frame["vibration_mms"],
                        frame["torque_nm"],
                        frame["rpm"],
                        frame["tool_wear_min"],
                        frame["power_w"],
                        frame["state"],
                        frame["opcua_status"],
                        frame.get("active_job_id"),
                        frame.get("last_failure_mode") or frame.get("active_fault"),
                        frame.get("scrap_rate", 0.0),
                    ),
                )
        except Exception as exc:
            logger.debug("Failed to insert telemetry row: %s", exc)

    async def insert_lot(self, lot: Dict[str, Any]) -> None:
        if not self.connected or self.pool is None:
            return
        try:
            async with self.pool.connection() as conn:
                await conn.execute(
                    """
                    INSERT INTO lot_genealogy (
                        lot_id, order_id, cnc_machine, drill_machine, assy_machine,
                        qc_passed, surface_roughness_um, tick
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (lot_id) DO NOTHING;
                    """,
                    (
                        lot["lot_id"],
                        lot["order_id"],
                        lot["cnc_machine"],
                        lot["drill_machine"],
                        lot["assy_machine"],
                        lot["qc_passed"],
                        lot["surface_roughness_um"],
                        lot["tick"],
                    ),
                )
        except Exception as exc:
            logger.debug("Failed to insert lot row: %s", exc)

    async def insert_audit_record(self, rec: Dict[str, Any]) -> None:
        if not self.connected or self.pool is None:
            return
        try:
            async with self.pool.connection() as conn:
                await conn.execute(
                    """
                    INSERT INTO audit_merkle_log (
                        event_id, ts, actor, action_type, autonomy_tier,
                        payload_json, payload_hash, prev_hash, merkle_root,
                        signature_ed25519, public_key_hex
                    )
                    VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s)
                    ON CONFLICT (event_id) DO NOTHING;
                    """,
                    (
                        rec["event_id"],
                        rec["ts"],
                        rec["actor"],
                        rec["action_type"],
                        rec["autonomy_tier"],
                        json.dumps(rec["payload"]),
                        rec["payload_hash"],
                        rec["prev_hash"],
                        rec["merkle_root"],
                        rec["signature_ed25519"],
                        rec["public_key_hex"],
                    ),
                )
        except Exception as exc:
            logger.debug("Failed to insert audit record: %s", exc)

    async def query_recent_telemetry(self, machine_id: str, limit: int = 120) -> List[Dict[str, Any]]:
        if not self.connected or self.pool is None:
            return []
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                """
                SELECT ts, tick, machine_id, temperature_k, vibration_mms, torque_nm, rpm, tool_wear_min, state, opcua_status
                FROM telemetry_events
                WHERE machine_id = %s
                ORDER BY ts DESC
                LIMIT %s;
                """,
                (machine_id, limit),
            )
            rows = await cur.fetchall()
        cols = [
            "ts", "tick", "machine_id", "temperature_k", "vibration_mms",
            "torque_nm", "rpm", "tool_wear_min", "state", "opcua_status",
        ]
        return [
            {
                c: (val.isoformat() if c == "ts" and hasattr(val, "isoformat") else val)
                for c, val in zip(cols, row)
            }
            for row in reversed(rows)
        ]
