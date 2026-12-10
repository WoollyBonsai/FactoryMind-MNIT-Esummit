# Mnit-hackathon-

FactoryMind — a simulated smart factory operations dashboard with SimPy simulation, Edge ML watchers, OR-Tools scheduling, safety checks, and a React UI.

## Setup & Run

### 1. Start Database and MQTT Broker
```bash
cp .env.example .env
docker compose up -d
```

### 2. Backend Setup (Python 3.11 / 3.12)
```bash
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn factorymind.api.main:app --host 0.0.0.0 --port 8000
```

### 3. Frontend Setup (Node 20+)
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
