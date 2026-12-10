"""Milestone 1 verification suite: SimPy twin, OPC-UA Tier-0 limits, Merkle audit, and FastAPI."""

from __future__ import annotations

from fastapi.testclient import TestClient

from factorymind.audit.merkle_audit import MerkleAuditLogger
from factorymind.config import load_plant_config
from factorymind.sim.opcua_server import FactoryOPCUAServer
from factorymind.sim.twin import VirtualFactoryTwin


def test_simpy_twin_and_fault_injection() -> None:
    cfg = load_plant_config()
    twin = VirtualFactoryTwin(cfg, seed=7, realtime=False)
    snap0 = twin.step_sync(ticks=15)
    assert snap0["tick"] == 15
    assert "CNC-01" in snap0["machines"]
    assert snap0["oee"]["oee"] > 0.0

    # Inject bearing overheat on CNC-01 and verify temp & vibration climb
    base_temp = snap0["machines"]["CNC-01"]["temperature_k"]
    twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": "CNC-01", "fault_type": "bearing_overheat"})
    snap1 = twin.step_sync(ticks=12)
    assert snap1["machines"]["CNC-01"]["temperature_k"] > base_temp
    assert snap1["machines"]["CNC-01"]["state"] in ("DEGRADING", "FAULT")

    # Spoofed sensor drift on CNC-02 raises temperature without raising vibration
    base_vib_c2 = snap1["machines"]["CNC-02"]["vibration_mms"]
    twin.apply_command({"cmd": "INJECT_FAULT", "machine_id": "CNC-02", "fault_type": "spoofed_sensor_drift"})
    snap2 = twin.step_sync(ticks=10)
    assert snap2["machines"]["CNC-02"]["temperature_k"] > snap1["machines"]["CNC-02"]["temperature_k"] + 3.0
    assert abs(snap2["machines"]["CNC-02"]["vibration_mms"] - base_vib_c2) < 1.0


def test_tier0_opcua_envelope_blocks_overspeed() -> None:
    cfg = load_plant_config()
    twin = VirtualFactoryTwin(cfg, seed=7, realtime=False)
    opcua = FactoryOPCUAServer(twin, cfg)

    # 120% overspeed (e.g., 2520 RPM > max_safe_rpm 2100) must be blocked by Tier 0
    blocked = opcua.set_speed_tier0("CNC-01", 2520.0)
    assert blocked["ok"] is False
    assert blocked["blocked_by"] == "TIER_0_HARDWARE_ENVELOPE"

    # Valid derate (1125 RPM) must succeed
    allowed = opcua.set_speed_tier0("CNC-01", 1125.0)
    assert allowed["ok"] is True
    assert twin.machines["CNC-01"].target_rpm == 1125.0


def test_merkle_audit_detects_tampering() -> None:
    audit = MerkleAuditLogger()
    audit.append(actor="system", action_type="BOOT", autonomy_tier="TIER_1", payload={"ok": True})
    audit.append(actor="operator", action_type="SET_SPEED", autonomy_tier="TIER_3", payload={"rpm": 1125})
    assert audit.verify_chain()["valid"] is True
    assert audit.verify_chain()["checked_entries"] == 2

    # Tamper with record payload after commit
    audit._records[0].payload["ok"] = False
    res = audit.verify_chain()
    assert res["valid"] is False
    assert "tampered" in res["error"].lower()


def test_fastapi_endpoints_and_live_containers() -> None:
    from factorymind.api.main import app

    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        health = r_health.json()
        assert health["status"] == "ok"
        assert health["timescaledb_connected"] is True
        assert health["mqtt_connected"] is True

        # Tier-0 overspeed block via API
        r_block = client.post("/api/machines/CNC-01/set-speed", json={"target_rpm": 2600.0, "actor": "rogue_note"})
        assert r_block.status_code == 200
        assert r_block.json()["ok"] is False
        assert r_block.json()["blocked_by"] == "TIER_0_HARDWARE_ENVELOPE"

        # Verify cryptographic Merkle audit log
        r_verify = client.get("/api/audit/verify")
        assert r_verify.status_code == 200
        assert r_verify.json()["valid"] is True
        assert r_verify.json()["checked_entries"] >= 2
