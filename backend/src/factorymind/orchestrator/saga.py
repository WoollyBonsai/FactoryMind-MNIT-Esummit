"""SagaLLM Transactional Compensation Registry for mid-plan disruption recovery."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List


@dataclass
class SagaStep:
    step_id: str
    name: str
    depends_on: List[str]
    do_payload: Dict[str, Any]
    undo_fn: Callable[[], Dict[str, Any]]
    status: str = "COMMITTED"  # COMMITTED, ROLLED_BACK, FAILED
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_id": self.step_id,
            "name": self.name,
            "depends_on": self.depends_on,
            "do_payload": self.do_payload,
            "status": self.status,
            "timestamp": self.timestamp,
        }


class SagaCompensationRegistry:
    """Tracks compensable tentative writes and rolls back invalidated subgraphs on mid-plan surprises."""

    def __init__(self) -> None:
        self.steps: List[SagaStep] = []
        self.rollback_events: List[Dict[str, Any]] = []

    def clear(self) -> None:
        self.steps.clear()
        self.rollback_events.clear()

    def register(
        self,
        *,
        name: str,
        do_payload: Dict[str, Any],
        undo_fn: Callable[[], Dict[str, Any]],
        depends_on: List[str] | None = None,
    ) -> SagaStep:
        step = SagaStep(
            step_id=f"SAGA-{uuid.uuid4().hex[:6].upper()}",
            name=name,
            depends_on=depends_on or [],
            do_payload=do_payload,
            undo_fn=undo_fn,
        )
        self.steps.append(step)
        return step

    def rollback_by_trigger(self, trigger_reason: str) -> List[Dict[str, Any]]:
        """Execute undo() in reverse dependency order for active committed tentative holds."""
        rolled_back: List[Dict[str, Any]] = []
        for step in reversed(self.steps):
            if step.status == "COMMITTED":
                undo_res = step.undo_fn()
                step.status = "ROLLED_BACK"
                evt = {
                    "step_id": step.step_id,
                    "name": step.name,
                    "trigger_reason": trigger_reason,
                    "undo_result": undo_res,
                    "ts": datetime.now(timezone.utc).isoformat(),
                }
                self.rollback_events.append(evt)
                rolled_back.append(evt)
        return rolled_back

    def summary(self) -> Dict[str, Any]:
        return {
            "steps": [s.to_dict() for s in self.steps],
            "rollback_events": list(self.rollback_events),
        }
