"""MQTT Unified Namespace (ISA-95 topic tree) publisher and bridge."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

import aiomqtt

logger = logging.getLogger(__name__)


class UnifiedNamespacePublisher:
    """Publishes Report-by-Exception machine telemetry and plant events to MQTT UNS."""

    def __init__(self, host: str = "localhost", port: int = 1883, plant_id: str = "plant01") -> None:
        self.host = host
        self.port = port
        self.plant_id = plant_id
        self.client: Optional[aiomqtt.Client] = None
        self.connected: bool = False
        self.published_count: int = 0
        self.last_error: Optional[str] = None

    async def connect(self) -> bool:
        try:
            self.client = aiomqtt.Client(hostname=self.host, port=self.port, timeout=3.0)
            await self.client.__aenter__()
            self.connected = True
            self.last_error = None
            logger.info("Connected to MQTT UNS broker at %s:%s", self.host, self.port)
            return True
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            self.client = None
            logger.warning("MQTT broker unavailable (%s); UNS publishing disabled.", exc)
            return False

    async def close(self) -> None:
        if self.client is not None:
            try:
                await self.client.__aexit__(None, None, None)
            except Exception:
                pass
            self.client = None
        self.connected = False

    def topic_for_machine(self, line_id: str, machine_id: str) -> str:
        area = "assembly" if line_id == "shared" else "machining"
        return f"{self.plant_id}/{area}/{line_id}/{machine_id.lower()}/telemetry"

    async def publish_telemetry(self, frame: Dict[str, Any]) -> None:
        if not self.connected or self.client is None:
            return
        topic = self.topic_for_machine(frame["line_id"], frame["machine_id"])
        try:
            await self.client.publish(topic, json.dumps(frame), qos=0)
            self.published_count += 1
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)

    async def publish_event(self, subtopic: str, payload: Dict[str, Any]) -> None:
        if not self.connected or self.client is None:
            return
        topic = f"{self.plant_id}/{subtopic.lstrip('/')}"
        try:
            await self.client.publish(topic, json.dumps(payload), qos=1)
            self.published_count += 1
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
