# -*- coding: utf-8 -*-
"""Feature 3 — Orphaned Hosted Element Detection service."""

try:
    from Models.host_relationship_models import (
        HOSTING_ADAPTIVE_OR_CURVE,
        HOSTING_FACE_BASED,
        HOSTING_INPLACE,
        HOSTING_LEVEL_BASED,
        HOSTING_REQUIRED,
        HOSTING_SYSTEM_ELEMENT,
        HOSTING_UNKNOWN,
        HOSTING_UNHOSTED,
        HOSTING_WORKPLANE_BASED,
    )
    from Models.host_validation_models import (
        SEVERITY_ERROR,
        SEVERITY_INFO,
        SEVERITY_NOT_EVALUATED,
        SEVERITY_WARNING,
        OrphanElementRecord,
    )
except ImportError:
    from lib.Models.host_relationship_models import (
        HOSTING_ADAPTIVE_OR_CURVE,
        HOSTING_FACE_BASED,
        HOSTING_INPLACE,
        HOSTING_LEVEL_BASED,
        HOSTING_REQUIRED,
        HOSTING_SYSTEM_ELEMENT,
        HOSTING_UNHOSTED,
        HOSTING_WORKPLANE_BASED,
    )
    from lib.Models.host_validation_models import (
        SEVERITY_ERROR,
        SEVERITY_INFO,
        SEVERITY_NOT_EVALUATED,
        SEVERITY_WARNING,
        OrphanElementRecord,
    )


ORPHAN_STATUS_LOST_REF = u"Invalid / Lost Host Reference"
ORPHAN_STATUS_MISSING_HOST = u"Missing Required Host"
ORPHAN_STATUS_DISASSOCIATED_FACE = u"Orphaned Face-Based (<not associated>)"
ORPHAN_STATUS_UNHOSTED_FACE = u"Unassociated Face-Based Instance"
ORPHAN_STATUS_WORKPLANE_DATUM = u"Datum / Work-Plane Hosted"
ORPHAN_STATUS_AMBIGUOUS = u"Ambiguous / Not Evaluable"


class HostOrphanService(object):
    """Detects orphaned, lost-host, or ambiguously hosted Revit elements without false positives on unhosted families."""

    def __init__(self, logger=None):
        self.logger = logger

    def detect_orphans(self, elements_by_id, edges):
        """Return list of OrphanElementRecord for elements with missing, invalid, or ambiguous hosting."""
        direct_edges_by_hosted = {}
        dep_edges_by_hosted = {}
        for edge in edges:
            if edge.is_direct_host:
                direct_edges_by_hosted.setdefault(edge.hosted_id_value, []).append(edge)
            else:
                dep_edges_by_hosted.setdefault(edge.hosted_id_value, []).append(edge)

        records = []

        for eid_val in sorted(elements_by_id.keys()):
            rec = elements_by_id[eid_val]
            req = rec.hosting_requirement

            # System hosts and legitimate standalone/level/curve families without broken refs are valid
            if req in (
                HOSTING_SYSTEM_ELEMENT,
                HOSTING_LEVEL_BASED,
                HOSTING_ADAPTIVE_OR_CURVE,
                HOSTING_UNHOSTED,
            ):
                if not rec.raw_host_unresolved and not rec.host_face_unresolved:
                    continue

            direct_edges = direct_edges_by_hosted.get(eid_val, [])
            unresolved_edges = [e for e in direct_edges if not e.is_resolved]

            # 1. Broken / unresolved Host or HostFace reference
            if rec.raw_host_unresolved or rec.host_face_unresolved or unresolved_edges:
                evidence_parts = []
                if rec.raw_host_unresolved:
                    evidence_parts.append(
                        u"Host ID {} could not be resolved in Document".format(
                            rec.raw_host_id_value
                        )
                    )
                if rec.host_face_unresolved:
                    evidence_parts.append(u"HostFace reference could not be resolved")
                if unresolved_edges and not evidence_parts:
                    evidence_parts.append(
                        u"Host ID {} is missing or deleted".format(
                            unresolved_edges[0].host_id_value
                        )
                    )
                records.append(
                    self._make_record(
                        rec=rec,
                        orphan_status=ORPHAN_STATUS_LOST_REF,
                        severity=SEVERITY_ERROR,
                        evidence=u"; ".join(evidence_parts),
                        suggested_action=u"Use 'Pick New Host' in Revit or recreate instance on a valid target Host.",
                    )
                )
                continue

            # If element has at least one valid resolved direct host, it is not orphaned
            if direct_edges:
                continue

            # 2. Strictly hosted family missing its Host (e.g. Wall/Ceiling/Floor/Roof-based or OneLevelBasedHosted)
            if req == HOSTING_REQUIRED:
                evidence = u"PlacementType='{}', HostingBehavior='{}', Host=None".format(
                    rec.placement_type_name or u"Hosted",
                    rec.hosting_behavior_label,
                )
                records.append(
                    self._make_record(
                        rec=rec,
                        orphan_status=ORPHAN_STATUS_MISSING_HOST,
                        severity=SEVERITY_ERROR,
                        evidence=evidence,
                        suggested_action=u"Re-host element onto a valid {} or delete orphaned instance.".format(
                            rec.hosting_behavior_label
                        ),
                    )
                )
                continue

            # 3. Face-Based family without a direct model Host
            if req == HOSTING_FACE_BASED:
                hp_lower = (rec.host_parameter_text or u"").strip().lower()
                if hp_lower in (u"<not associated>", u"not associated", u"orphaned"):
                    records.append(
                        self._make_record(
                            rec=rec,
                            orphan_status=ORPHAN_STATUS_DISASSOCIATED_FACE,
                            severity=SEVERITY_ERROR,
                            evidence=u"Face-Based family has Host parameter='{}' indicating its original Host was deleted or unlinked.".format(
                                rec.host_parameter_text
                            ),
                            suggested_action=u"Select element in Revit and click 'Pick New' to reassociate with a face or work plane.",
                        )
                    )
                elif rec.work_plane_name or dep_edges_by_hosted.get(eid_val):
                    wp_desc = rec.work_plane_name or u"Datum Work Plane"
                    records.append(
                        self._make_record(
                            rec=rec,
                            orphan_status=ORPHAN_STATUS_WORKPLANE_DATUM,
                            severity=SEVERITY_INFO,
                            evidence=u"Face-Based family placed on datum work plane '{}' (no physical 3D Host element).".format(
                                wp_desc
                            ),
                            suggested_action=u"Verify whether datum placement is intentional or if element should be hosted on a 3D face.",
                        )
                    )
                else:
                    records.append(
                        self._make_record(
                            rec=rec,
                            orphan_status=ORPHAN_STATUS_UNHOSTED_FACE,
                            severity=SEVERITY_WARNING,
                            evidence=u"Face-Based family (HostingBehavior='Face-Based') has neither Host, HostFace, nor named Work Plane.",
                            suggested_action=u"Inspect placement in 3D view and use 'Pick New' if element lost its host face.",
                        )
                    )
                continue

            # 4. Work-Plane-Based family: legitimate without Host unless explicitly '<not associated>'
            if req == HOSTING_WORKPLANE_BASED:
                hp_lower = (rec.host_parameter_text or u"").strip().lower()
                if hp_lower in (u"<not associated>", u"not associated", u"orphaned"):
                    records.append(
                        self._make_record(
                            rec=rec,
                            orphan_status=ORPHAN_STATUS_DISASSOCIATED_FACE,
                            severity=SEVERITY_WARNING,
                            evidence=u"Work-Plane-Based instance reports Host='{}'.".format(
                                rec.host_parameter_text
                            ),
                            suggested_action=u"Edit Work Plane in Revit and associate with a valid Level, Reference Plane, or Face.",
                        )
                    )
                continue

            # 5. Unknown or In-Place family where hosting requirement cannot be reliably established
            if req in (HOSTING_UNKNOWN, HOSTING_INPLACE):
                sev = (
                    SEVERITY_INFO
                    if req == HOSTING_INPLACE
                    else SEVERITY_NOT_EVALUATED
                )
                records.append(
                    self._make_record(
                        rec=rec,
                        orphan_status=ORPHAN_STATUS_AMBIGUOUS,
                        severity=sev,
                        evidence=rec.unsupported_reason
                        or u"Hosting requirement could not be established via Revit API.",
                        suggested_action=u"No automated action required; inspect manually only if hosting is expected.",
                    )
                )

        return records

    @staticmethod
    def _make_record(rec, orphan_status, severity, evidence, suggested_action):
        return OrphanElementRecord(
            element_id_value=rec.id_value,
            category_name=rec.category_name,
            family_name=rec.family_name,
            type_name=rec.type_name,
            level_name=rec.level_name,
            placement_type=rec.placement_type_name or u"N/A",
            hosting_behavior=rec.hosting_behavior_label,
            hosting_requirement=rec.hosting_requirement,
            orphan_status=orphan_status,
            severity=severity,
            evidence=evidence,
            suggested_action=suggested_action,
        )
