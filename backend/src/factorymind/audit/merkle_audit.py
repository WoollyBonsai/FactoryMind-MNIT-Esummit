"""Ed25519-signed SHA-256 Merkle audit chain for FactoryMind."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

GENESIS_HASH = "0" * 64


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def sha256_hex(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def compute_merkle_root(leaves: List[str]) -> str:
    """Compute binary SHA-256 Merkle root over a non-empty list of hex leaf hashes."""
    if not leaves:
        return GENESIS_HASH
    layer = list(leaves)
    while len(layer) > 1:
        if len(layer) % 2 == 1:
            layer.append(layer[-1])
        next_layer = []
        for i in range(0, len(layer), 2):
            next_layer.append(sha256_hex(layer[i] + layer[i + 1]))
        layer = next_layer
    return layer[0]


@dataclass
class AuditRecord:
    seq: int
    event_id: str
    ts: str
    actor: str
    action_type: str
    autonomy_tier: str
    payload: Dict[str, Any]
    payload_hash: str
    prev_hash: str
    merkle_root: str
    signature_ed25519: str
    public_key_hex: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "event_id": self.event_id,
            "ts": self.ts,
            "actor": self.actor,
            "action_type": self.action_type,
            "autonomy_tier": self.autonomy_tier,
            "payload": self.payload,
            "payload_hash": self.payload_hash,
            "prev_hash": self.prev_hash,
            "merkle_root": self.merkle_root,
            "signature_ed25519": self.signature_ed25519,
            "public_key_hex": self.public_key_hex,
        }


class MerkleAuditLogger:
    """Append-only cryptographic ledger with Ed25519 signatures and Merkle verification."""

    def __init__(self, private_key: Optional[ed25519.Ed25519PrivateKey] = None) -> None:
        self._private_key = private_key or ed25519.Ed25519PrivateKey.generate()
        self._public_key = self._private_key.public_key()
        self.public_key_hex = self._public_key.public_bytes(
            encoding=Encoding.Raw, format=PublicFormat.Raw
        ).hex()
        self._records: List[AuditRecord] = []

    def append(
        self,
        *,
        actor: str,
        action_type: str,
        autonomy_tier: str,
        payload: Dict[str, Any],
    ) -> AuditRecord:
        seq = len(self._records) + 1
        event_id = f"AUD-{uuid.uuid4().hex[:12].upper()}"
        ts = datetime.now(timezone.utc).isoformat()
        prev_hash = self._records[-1].payload_hash if self._records else GENESIS_HASH

        body = {
            "seq": seq,
            "event_id": event_id,
            "ts": ts,
            "actor": actor,
            "action_type": action_type,
            "autonomy_tier": autonomy_tier,
            "prev_hash": prev_hash,
            "payload": payload,
        }
        payload_hash = sha256_hex(canonical_json(body))
        leaves = [r.payload_hash for r in self._records] + [payload_hash]
        merkle_root = compute_merkle_root(leaves)

        sign_msg = f"{payload_hash}:{merkle_root}".encode("utf-8")
        signature = self._private_key.sign(sign_msg).hex()

        rec = AuditRecord(
            seq=seq,
            event_id=event_id,
            ts=ts,
            actor=actor,
            action_type=action_type,
            autonomy_tier=autonomy_tier,
            payload=payload,
            payload_hash=payload_hash,
            prev_hash=prev_hash,
            merkle_root=merkle_root,
            signature_ed25519=signature,
            public_key_hex=self.public_key_hex,
        )
        self._records.append(rec)
        return rec

    def list_records(self, limit: int = 100) -> List[Dict[str, Any]]:
        return [r.to_dict() for r in self._records[-limit:]]

    def verify_chain(self) -> Dict[str, Any]:
        """Verify every hash link, Merkle root, and Ed25519 signature in the ledger."""
        leaves: List[str] = []
        prev_hash = GENESIS_HASH

        for idx, rec in enumerate(self._records):
            if rec.prev_hash != prev_hash:
                return {
                    "valid": False,
                    "checked_entries": idx + 1,
                    "error": f"Chain break at seq {rec.seq}: prev_hash mismatch",
                }
            body = {
                "seq": rec.seq,
                "event_id": rec.event_id,
                "ts": rec.ts,
                "actor": rec.actor,
                "action_type": rec.action_type,
                "autonomy_tier": rec.autonomy_tier,
                "prev_hash": rec.prev_hash,
                "payload": rec.payload,
            }
            expected_hash = sha256_hex(canonical_json(body))
            if rec.payload_hash != expected_hash:
                return {
                    "valid": False,
                    "checked_entries": idx + 1,
                    "error": f"Payload hash tampered at seq {rec.seq}",
                }

            leaves.append(expected_hash)
            expected_root = compute_merkle_root(leaves)
            if rec.merkle_root != expected_root:
                return {
                    "valid": False,
                    "checked_entries": idx + 1,
                    "error": f"Merkle root mismatch at seq {rec.seq}",
                }

            try:
                pub = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(rec.public_key_hex))
                pub.verify(
                    bytes.fromhex(rec.signature_ed25519),
                    f"{rec.payload_hash}:{rec.merkle_root}".encode("utf-8"),
                )
            except (InvalidSignature, ValueError):
                return {
                    "valid": False,
                    "checked_entries": idx + 1,
                    "error": f"Invalid Ed25519 signature at seq {rec.seq}",
                }

            prev_hash = rec.payload_hash

        return {
            "valid": True,
            "checked_entries": len(self._records),
            "latest_merkle_root": self._records[-1].merkle_root if self._records else GENESIS_HASH,
            "public_key_hex": self.public_key_hex,
        }
