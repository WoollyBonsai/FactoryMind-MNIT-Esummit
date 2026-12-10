"""NetworkX Plant Topology, BOM Spare-Part Graph, and Causal Lot Genealogy Tracer."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

import networkx as nx

from factorymind.config import PlantConfig


class PlantTopologyGraph:
    """Directed topology + BOM spare mapping + causal lot-genealogy tracer."""

    def __init__(self, config: PlantConfig) -> None:
        self.config = config
        self.graph = nx.DiGraph()
        self._build_static_topology()

    def _build_static_topology(self) -> None:
        for mid, mcfg in self.config.machines.items():
            self.graph.add_node(mid, kind="machine", line=mcfg.line, machine_type=mcfg.type)
            if mcfg.downstream:
                self.graph.add_edge(mid, mcfg.downstream, rel="FEEDS_INTO")

        # Map spare parts & BOMs to machines
        spare_fitment = {
            "spindle_bearing": ["CNC-01", "CNC-02"],
            "cutting_tool": ["CNC-01", "CNC-02", "DRILL-01", "DRILL-02"],
            "fixture_a": ["CNC-02", "ASSY-01"],
            "coolant_pump": ["DRILL-01", "DRILL-02"],
        }
        for part_id, machines in spare_fitment.items():
            self.graph.add_node(part_id, kind="spare_part")
            for mid in machines:
                if mid in self.config.machines:
                    self.graph.add_edge(part_id, mid, rel="FITS_MACHINE")

    def upstream_machines(self, machine_id: str) -> List[str]:
        return sorted(nx.ancestors(self.graph, machine_id) & set(self.config.machines))

    def machines_using_spare(self, part_id: str) -> List[str]:
        if part_id not in self.graph:
            return []
        return [
            nbr
            for nbr in self.graph.successors(part_id)
            if self.graph.edges[part_id, nbr].get("rel") == "FITS_MACHINE"
        ]

    def record_lot_genealogy(self, lot: Dict[str, Any]) -> None:
        lot_id = lot["lot_id"]
        self.graph.add_node(
            lot_id,
            kind="lot",
            qc_passed=lot["qc_passed"],
            roughness=lot["surface_roughness_um"],
            order_id=lot["order_id"],
            tick=lot["tick"],
        )
        for key in ("cnc_machine", "drill_machine", "assy_machine"):
            m = lot.get(key)
            if m:
                self.graph.add_edge(lot_id, m, rel="PROCESSED_ON")

    def trace_defect_root_cause(self, recent_lots: List[Dict[str, Any]], machines_snap: Dict[str, Any]) -> Dict[str, Any]:
        """
        QC Causal Tie-Breaker:
        Traces defective lots (qc_passed == False) upstream along PROCESSED_ON edges
        and combines genealogy hit share with direct upstream machine vibration/wear evidence.
        """
        for lot in recent_lots:
            self.record_lot_genealogy(lot)

        failed = [l for l in recent_lots if not l.get("qc_passed", True)]
        if not failed:
            return {
                "scrap_detected": False,
                "failed_lot_count": 0,
                "total_checked": len(recent_lots),
                "scrap_rate_pct": 0.0,
                "implicated_machine": None,
                "confidence": 0.0,
                "evidence_summary": "QC-01 surface roughness within tolerance (<= 1.85 um).",
            }

        cnc_counts = Counter(l.get("cnc_machine", "CNC-01") for l in failed)
        best_cnc, hits = cnc_counts.most_common(1)[0]
        genealogy_share = hits / max(1, len(failed))

        m_data = machines_snap.get(best_cnc, {})
        vib = float(m_data.get("vibration_mms", 1.5))
        warn_vib = float(m_data.get("warning_vibration_mms", 4.5))
        direct_score = min(1.0, vib / max(0.5, warn_vib))
        confidence = round(min(0.99, 0.55 * genealogy_share + 0.45 * direct_score), 3)

        return {
            "scrap_detected": True,
            "failed_lot_count": len(failed),
            "total_checked": len(recent_lots),
            "scrap_rate_pct": round((len(failed) / max(1, len(recent_lots))) * 100.0, 1),
            "implicated_machine": best_cnc,
            "implicated_lots": [l["lot_id"] for l in failed[-5:]],
            "confidence": confidence,
            "evidence_summary": (
                f"{len(failed)}/{len(recent_lots)} recent QC-01 lots exceeded 1.85 um Ra; "
                f"{hits}/{len(failed)} traced via PROCESSED_ON genealogy to {best_cnc} "
                f"(vibration {vib:.2f} mm/s)."
            ),
        }
