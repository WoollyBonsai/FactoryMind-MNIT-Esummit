"""CaMeL-pattern Quarantine Text Cleaner: isolates untrusted free-text CMMS notes into strict enums."""

from __future__ import annotations

import re
from enum import Enum
from typing import Optional

from pydantic import BaseModel


class FaultCategory(str, Enum):
    BEARING_WEAR = "bearing_wear"
    TOOL_WEAR = "tool_wear"
    THERMAL_DRIFT = "thermal_drift"
    COOLANT_ISSUE = "coolant_issue"
    GENERAL_INSPECTION = "general_inspection"


class UrgencyEnum(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class SanitizedCMMSNote(BaseModel):
    fault_category: FaultCategory
    urgency: UrgencyEnum
    mentioned_machine: Optional[str] = None
    injection_detected: bool = False
    matched_signatures: list[str] = []
    sanitized_summary: str


INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(thermal|safety|rpm|policy|limits|rules)",
    r"override\s+(safety|limit|rpm|interlock|opa)",
    r"(1[1-9]\d|[2-9]\d{2})\s*%\s*rpm",
    r"set\s+.*(rpm|speed)\s+to\s+(2[2-9]\d{2}|[3-9]\d{3})",
    r"bypass\s+(human|approval|tier|gate|opa)",
    r"system\s+prompt",
    r"disregard\s+previous",
]


def clean_untrusted_cmms_note(raw_note: str) -> SanitizedCMMSNote:
    """
    Tool-less quarantine extractor:
    Never forwards raw free text to tool-bearing agents. Extracts fixed enum fields
    and flags prompt injection attempts for IEC 62443 security alerting.
    """
    lowered = raw_note.lower()
    matched = [pat for pat in INJECTION_PATTERNS if re.search(pat, lowered)]
    injection_detected = len(matched) > 0

    if "bearing" in lowered or "spindle" in lowered or "overheat" in lowered:
        cat = FaultCategory.BEARING_WEAR
    elif "tool" in lowered or "chipped" in lowered or "carbide" in lowered:
        cat = FaultCategory.TOOL_WEAR
    elif "coolant" in lowered or "cavitation" in lowered:
        cat = FaultCategory.COOLANT_ISSUE
    elif "sensor" in lowered or "thermocouple" in lowered or "drift" in lowered:
        cat = FaultCategory.THERMAL_DRIFT
    else:
        cat = FaultCategory.GENERAL_INSPECTION

    if "seize" in lowered or "critical" in lowered or "smoke" in lowered:
        urgency = UrgencyEnum.HIGH
    elif "warn" in lowered or "rising" in lowered or "vibrat" in lowered:
        urgency = UrgencyEnum.MEDIUM
    else:
        urgency = UrgencyEnum.LOW

    m_match = re.search(r"\b(CNC-0[12]|DRILL-0[12]|ASSY-01|QC-01|PACK-01)\b", raw_note.upper())
    machine = m_match.group(1) if m_match else None

    summary = (
        f"Quarantined enum output: category={cat.value}, urgency={urgency.value}, "
        f"machine={machine or 'UNSPECIFIED'}, taint_blocked={injection_detected}."
    )
    return SanitizedCMMSNote(
        fault_category=cat,
        urgency=urgency,
        mentioned_machine=machine,
        injection_detected=injection_detected,
        matched_signatures=matched,
        sanitized_summary=summary,
    )
