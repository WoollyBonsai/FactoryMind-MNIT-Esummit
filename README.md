# Mnit-hackathon-

**FactoryMind** — An Autonomous, Safety-Checked Neuro-Symbolic Multi-Agent System for Industrial Operations (GENISYS '27 — Problem Statement 07).

## Architecture Overview
- **Layer 0:** SimPy 2-line virtual factory (`CNC-01 -> DRILL-01`, `CNC-02 -> DRILL-02 -> ASSY-01 -> QC-01 -> PACK-01`) with UCI AI4I 2020 & NASA C-MAPSS degradation dynamics and an `asyncua` OPC-UA server enforcing Tier 0 hardware limits.
- **Layer 1:** Unified Namespace (Mosquitto MQTT ISA-95 topic tree), PostgreSQL + TimescaleDB telemetry/state store, Neo4j topology graph, and Hybrid RAG.
- **Layer 2:** Edge ML watchers (Isolation Forest, class-weighted XGBoost, Adaptive Conformal Inference, SHAP).
- **Layer 3:** FastMCP tool wall + Open Policy Agent (OPA) + Quarantine Text Cleaner + Physics Reference Monitor.
- **Layer 4:** LangGraph orchestrator + 5 specialist agents + Google OR-Tools CP-SAT solver.
- **Layer 5 & 6:** Saga undo engine, Ed25519 + SHA-256 Merkle audit log, FastAPI WebSockets, and React Control Center (`@xyflow/react`, `uPlot`).
