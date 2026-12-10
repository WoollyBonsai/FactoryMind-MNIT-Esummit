# FactoryMind (`Mnit-hackathon-`)

A smart factory operations dashboard and digital twin built with SimPy, OPC-UA, MQTT, TimescaleDB, Edge ML, OR-Tools CP-SAT, and React.

## Screenshots

### Plant Overview (Topology & Live Telemetry)
![Plant Overview](screenshots/01_plant_overview.png)

### Spare Inventory & Production Orders
![Inventory and Orders](screenshots/02_inventory_orders.png)

### Supervisor Authorization & Schedule Options
![Supervisor Authorization](screenshots/03_authorization_dialog.png)

### Agent Diagnostics & Saga Rollback
![Diagnostics and Scheduling](screenshots/04_diagnostics_scheduling.png)

### Fault & Security Validation
![Fault and Security](screenshots/05_fault_security.png)

### Comparative OEE Benchmark & Audit Log
![Benchmark and Audit](screenshots/06_benchmark_audit.png)

---

## What It Includes

- **Factory Simulation (`backend/src/factorymind/sim/`):** SimPy two-line plant (`CNC-01 -> DRILL-01`, `CNC-02 -> DRILL-02 -> ASSY-01 -> QC-01 -> PACK-01`) with finite buffers, spare warehouse, technician crew, AI4I 2020 failure dynamics, and an `asyncua` OPC-UA server enforcing Tier-0 speed bounds.
- **Data & Messaging (`backend/src/factorymind/infra/`):** Mosquitto MQTT Unified Namespace (ISA-95 topics) and PostgreSQL / TimescaleDB storage.
- **Edge ML & Knowledge (`backend/src/factorymind/ml/`, `knowledge/`):** Isolation Forest, class-weighted XGBoost, TreeSHAP feature attributions, Adaptive Conformal Inference (ACI) RUL bounds, NetworkX lot-genealogy tracing, and BM25 + TF-IDF Hybrid RAG over equipment SOPs.
- **Safety Checks (`backend/src/factorymind/safety/`):** OPA policy rules (`policies/factory_safety.rego`), CMMS note sanitization (`quarantine_cleaner.py`), and correlated-channel sensor drift detection (`physics_monitor.py`).
- **Scheduling, Rollback & Audit (`planner/`, `orchestrator/`, `audit/`, `benchmark/`):** Google OR-Tools CP-SAT rescheduling with UNSAT conflict reporting, Saga compensation rollback on mid-plan stockouts, Ed25519 + SHA-256 Merkle Audit Log, and a paired-seed ISO 22400-2 OEE benchmark runner.
- **Frontend UI (`frontend/`):** React + TypeScript + Vite dashboard using `@xyflow/react` and `uPlot`.

---

## Setup & Run

### 1. Start Database and MQTT Broker
```bash
cp .env.example .env
docker compose up -d
```

### 2. Backend (Python 3.11 / 3.12)
```bash
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn factorymind.api.main:app --host 0.0.0.0 --port 8000
```

### 3. Frontend (Node 20+)
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 4. Run Tests
```bash
cd backend
.venv/bin/pytest -v tests/
```
