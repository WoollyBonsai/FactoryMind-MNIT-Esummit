CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS telemetry_events (
    ts TIMESTAMPTZ NOT NULL,
    tick BIGINT NOT NULL,
    plant_id TEXT NOT NULL,
    line_id TEXT NOT NULL,
    machine_id TEXT NOT NULL,
    temperature_k DOUBLE PRECISION NOT NULL,
    vibration_mms DOUBLE PRECISION NOT NULL,
    torque_nm DOUBLE PRECISION NOT NULL,
    rpm DOUBLE PRECISION NOT NULL,
    tool_wear_min DOUBLE PRECISION NOT NULL,
    power_w DOUBLE PRECISION NOT NULL,
    state TEXT NOT NULL,
    opcua_status TEXT NOT NULL,
    active_job_id TEXT,
    failure_mode TEXT,
    scrap_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0
);

SELECT create_hypertable('telemetry_events', 'ts', if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS idx_telemetry_machine_ts ON telemetry_events (machine_id, ts DESC);

CREATE TABLE IF NOT EXISTS production_orders (
    order_id TEXT PRIMARY KEY,
    part_family TEXT NOT NULL,
    quantity INT NOT NULL,
    completed_qty INT NOT NULL DEFAULT 0,
    scrap_qty INT NOT NULL DEFAULT 0,
    priority INT NOT NULL DEFAULT 1,
    assigned_line TEXT NOT NULL,
    status TEXT NOT NULL,
    due_tick BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS spare_inventory (
    part_id TEXT PRIMARY KEY,
    on_hand INT NOT NULL,
    reserved INT NOT NULL DEFAULT 0,
    reorder_point INT NOT NULL,
    lead_time_ticks INT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS maintenance_work_orders (
    wo_id TEXT PRIMARY KEY,
    machine_id TEXT NOT NULL,
    issue_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS audit_merkle_log (
    seq BIGSERIAL PRIMARY KEY,
    event_id TEXT UNIQUE NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actor TEXT NOT NULL,
    action_type TEXT NOT NULL,
    autonomy_tier TEXT NOT NULL,
    payload_json JSONB NOT NULL,
    payload_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    merkle_root TEXT NOT NULL,
    signature_ed25519 TEXT NOT NULL,
    public_key_hex TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lot_genealogy (
    lot_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    cnc_machine TEXT NOT NULL,
    drill_machine TEXT NOT NULL,
    assy_machine TEXT NOT NULL DEFAULT 'ASSY-01',
    qc_passed BOOLEAN NOT NULL,
    surface_roughness_um DOUBLE PRECISION NOT NULL,
    tick BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
