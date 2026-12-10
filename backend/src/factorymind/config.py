"""FactoryMind configuration loader."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PlantMeta(BaseModel):
    plant_id: str = "plant01"
    name: str = "FactoryMind Precision Machining Plant"
    tick_interval_sec: float = 0.5
    ambient_temp_k: float = 298.0


class LineConfig(BaseModel):
    machines: List[str]


class MachineConfig(BaseModel):
    line: str
    type: str
    nominal_rpm: float
    max_safe_rpm: float
    min_safe_rpm: float
    nominal_temp_k: float
    warning_temp_k: float
    max_safe_temp_k: float
    nominal_torque_nm: float
    max_safe_torque_nm: float
    nominal_vibration_mms: float
    warning_vibration_mms: float
    max_safe_vibration_mms: float
    cycle_time_ticks: int
    wear_rate_per_tick: float
    downstream: Optional[str] = None
    eligible_families: List[str] = Field(default_factory=list)


class BufferConfig(BaseModel):
    capacity: int
    initial: int = 0


class SpareConfig(BaseModel):
    capacity: int
    initial: int
    reorder_point: int
    lead_time_ticks: int


class ResourcesConfig(BaseModel):
    technicians: int = 2


class DeadbandConfig(BaseModel):
    temperature_k: float = 0.15
    vibration_mms: float = 0.05
    torque_nm: float = 0.25
    rpm: float = 5.0
    tool_wear_min: float = 0.25


class TelemetryConfig(BaseModel):
    deadband: DeadbandConfig = Field(default_factory=DeadbandConfig)


class PlantConfig(BaseModel):
    plant: PlantMeta
    lines: Dict[str, LineConfig]
    machines: Dict[str, MachineConfig]
    buffers: Dict[str, BufferConfig]
    spares: Dict[str, SpareConfig]
    resources: ResourcesConfig
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)


class RuntimeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://factorymind:factorymind_dev@localhost:5432/factorymind"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    opcua_endpoint: str = "opc.tcp://0.0.0.0:4840/factorymind/server/"
    plant_config_path: str = "../plant_config.yaml"


def resolve_plant_config_path(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.exists():
        return candidate.resolve()
    repo_root = Path(__file__).resolve().parents[3]
    root_candidate = repo_root / raw_path.lstrip("../")
    if root_candidate.exists():
        return root_candidate.resolve()
    fallback = repo_root / "plant_config.yaml"
    if fallback.exists():
        return fallback.resolve()
    raise FileNotFoundError(f"Could not locate plant_config.yaml (tried {raw_path}, {fallback})")


def load_plant_config(path: Optional[str] = None) -> PlantConfig:
    settings = RuntimeSettings()
    resolved = resolve_plant_config_path(path or settings.plant_config_path)
    with resolved.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return PlantConfig.model_validate(data)
