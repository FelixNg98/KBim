# -*- coding: utf-8 -*-
"""Feature 4 — Host Consistency Check service comparing hosting patterns across similar elements."""

try:
    from Models.host_relationship_models import (
        HOSTING_FACE_BASED,
        HOSTING_LEVEL_BASED,
        HOSTING_REQUIRED,
        HOSTING_SYSTEM_ELEMENT,
        HOSTING_UNHOSTED,
        HOSTING_WORKPLANE_BASED,
    )
    from Models.host_validation_models import (
        CONSISTENCY_IGNORED,
        CONSISTENCY_INFO,
        CONSISTENCY_MISSING_HOST,
        CONSISTENCY_NORMAL,
        CONSISTENCY_WARNING,
        ConsistencyCriteriaConfig,
        ConsistencyGroupSummary,
        ConsistencyRecord,
    )
    from Service.revit_compat import to_text
except ImportError:
    from lib.Models.host_relationship_models import (
        HOSTING_FACE_BASED,
        HOSTING_LEVEL_BASED,
        HOSTING_REQUIRED,
        HOSTING_SYSTEM_ELEMENT,
        HOSTING_UNHOSTED,
        HOSTING_WORKPLANE_BASED,
    )
    from lib.Models.host_validation_models import (
        CONSISTENCY_IGNORED,
        CONSISTENCY_INFO,
        CONSISTENCY_MISSING_HOST,
        CONSISTENCY_NORMAL,
        CONSISTENCY_WARNING,
        ConsistencyCriteriaConfig,
        ConsistencyGroupSummary,
        ConsistencyRecord,
    )
    from lib.Service.revit_compat import to_text


UNHOSTED_TOKEN = u"<Unhosted>"


class HostConsistencyService(object):
    """Compares hosting relationships across peer groups of similar Revit elements."""

    def __init__(self, logger=None):
        self.logger = logger

    @staticmethod
    def build_pattern_key(rec, host_cat):
        """Return deterministic exception signature key for Category|Family|Type -> HostCategory."""
        return u"{}|{}|{}->{}".format(
            rec.category_name,
            rec.family_name,
            rec.type_name,
            to_text(host_cat) or UNHOSTED_TOKEN,
        )

    def evaluate_consistency(self, elements_by_id, edges, config=None):
        """Analyze peer element groups and return (consistency_records, group_summaries)."""
        criteria = (
            config.consistency_criteria
            if config is not None and config.consistency_criteria is not None
            else ConsistencyCriteriaConfig()
        )

        direct_edge_by_hosted = {}
        for edge in edges:
            if edge.is_direct_host and edge.hosted_id_value not in direct_edge_by_hosted:
                direct_edge_by_hosted[edge.hosted_id_value] = edge

        groups = {}
        for eid_val in sorted(elements_by_id.keys()):
            rec = elements_by_id[eid_val]
            # Skip pure system host elements unless they themselves have a direct host
            if (
                rec.hosting_requirement == HOSTING_SYSTEM_ELEMENT
                and eid_val not in direct_edge_by_hosted
            ):
                continue

            group_key = self._make_group_key(rec, criteria)
            groups.setdefault(group_key, []).append(rec)

        all_records = []
        group_summaries = []

        for group_key in sorted(groups.keys()):
            members = groups[group_key]
            if len(members) < criteria.min_group_size:
                continue

            group_label = self._format_group_label(members[0], criteria)

            # Tally host categories across group members
            cat_counts = {}
            member_host_info = []
            for rec in members:
                edge = direct_edge_by_hosted.get(rec.id_value)
                if edge is not None:
                    host_rec = elements_by_id.get(edge.host_id_value)
                    host_cat = (
                        host_rec.category_name
                        if host_rec is not None
                        else (edge.host_category_override or u"<Unresolved Host>")
                    )
                    host_id_val = edge.host_id_value
                    host_id_txt = (
                        to_text(host_id_val) if host_id_val >= 0 else u"Linked"
                    )
                else:
                    host_cat = UNHOSTED_TOKEN
                    host_id_val = -1
                    host_id_txt = u""

                cat_counts[host_cat] = cat_counts.get(host_cat, 0) + 1
                member_host_info.append((rec, host_id_val, host_id_txt, host_cat))

            # Skip groups where 100% of members are legitimately unhosted
            if len(cat_counts) == 1 and UNHOSTED_TOKEN in cat_counts:
                sample = members[0]
                if sample.hosting_requirement in (
                    HOSTING_LEVEL_BASED,
                    HOSTING_WORKPLANE_BASED,
                    HOSTING_UNHOSTED,
                ):
                    continue

            # Determine dominant Host category (highest count; tie-breakhosted over unhosted, then alpha)
            sorted_cats = sorted(
                cat_counts.items(),
                key=lambda kv: (
                    -kv[1],
                    1 if kv[0] == UNHOSTED_TOKEN else 0,
                    kv[0],
                ),
            )
            dominant_cat, dominant_count = sorted_cats[0]
            has_clear_majority = (dominant_count * 2) > len(members)
            distinct_cat_count = len(cat_counts)

            dist_parts = [
                u"{}: {}".format(c_name, c_cnt) for c_name, c_cnt in sorted_cats
            ]
            dist_text = u", ".join(dist_parts)

            inconsistent_count = 0
            for rec, host_id_val, host_id_txt, host_cat in member_host_info:
                pattern_key = self.build_pattern_key(rec, host_cat)
                is_ignored = (
                    config.is_exception_ignored(rec.id_value, pattern_key)
                    if config is not None
                    else False
                )

                status, note = self._classify_member_consistency(
                    rec=rec,
                    host_cat=host_cat,
                    dominant_cat=dominant_cat,
                    distinct_cat_count=distinct_cat_count,
                    has_clear_majority=has_clear_majority,
                    criteria=criteria,
                    is_ignored=is_ignored,
                )

                if status in (CONSISTENCY_WARNING, CONSISTENCY_MISSING_HOST):
                    inconsistent_count += 1

                all_records.append(
                    ConsistencyRecord(
                        group_label=group_label,
                        pattern_key=pattern_key,
                        element_id_value=rec.id_value,
                        category_name=rec.category_name,
                        family_name=rec.family_name,
                        type_name=rec.type_name,
                        level_name=rec.level_name,
                        model_group_name=rec.group_name,
                        host_id_value=host_id_val,
                        host_id_text=host_id_txt,
                        host_category=host_cat,
                        dominant_host_category=dominant_cat,
                        status=status,
                        notes=note,
                        is_ignored=is_ignored,
                    )
                )

            sample = members[0]
            group_summaries.append(
                ConsistencyGroupSummary(
                    group_label=group_label,
                    category_name=sample.category_name,
                    family_name=sample.family_name,
                    type_name=sample.type_name,
                    total_count=len(members),
                    dominant_host_category=dominant_cat,
                    host_distribution_text=dist_text,
                    inconsistent_count=inconsistent_count,
                )
            )

        return all_records, group_summaries

    def _make_group_key(self, rec, criteria):
        parts = []
        if criteria.group_by_category:
            parts.append(rec.category_name)
        if criteria.group_by_family:
            parts.append(rec.family_name)
        if criteria.group_by_type:
            parts.append(rec.type_name)
        if criteria.group_by_level:
            parts.append(rec.level_name)
        if criteria.group_by_model_group:
            parts.append(rec.group_name or u"<Ungrouped>")
        if not parts:
            parts.append(rec.category_name)
        return tuple(parts)

    def _format_group_label(self, sample_rec, criteria):
        parts = []
        if criteria.group_by_category:
            parts.append(sample_rec.category_name)
        if criteria.group_by_family:
            parts.append(sample_rec.family_name)
        if criteria.group_by_type and sample_rec.type_name != sample_rec.family_name:
            parts.append(sample_rec.type_name)
        if criteria.group_by_level:
            parts.append(u"@ {}".format(sample_rec.level_name))
        if criteria.group_by_model_group and sample_rec.group_name:
            parts.append(u"[{}]".format(sample_rec.group_name))
        return u" / ".join(parts) if parts else sample_rec.category_name

    def _classify_member_consistency(
        self,
        rec,
        host_cat,
        dominant_cat,
        distinct_cat_count,
        has_clear_majority,
        criteria,
        is_ignored,
    ):
        if is_ignored:
            return (
                CONSISTENCY_IGNORED,
                u"Known exception ignored by user configuration.",
            )

        if distinct_cat_count == 1:
            return CONSISTENCY_NORMAL, u"Consistent across all peer instances."

        if host_cat == dominant_cat:
            return (
                CONSISTENCY_NORMAL,
                u"Matches dominant group Host category '{}'".format(dominant_cat),
            )

        # Peer group is predominantly hosted, but this instance is unhosted
        if host_cat == UNHOSTED_TOKEN and dominant_cat != UNHOSTED_TOKEN:
            if criteria.flag_missing_host_in_hosted_group:
                return (
                    CONSISTENCY_MISSING_HOST,
                    u"Unhosted while peer instances are hosted by '{}'.".format(
                        dominant_cat
                    ),
                )
            return (
                CONSISTENCY_INFO,
                u"Unhosted instance in a mixed hosting group (dominant: '{}').".format(
                    dominant_cat
                ),
            )

        # Different Host category when there is no majority (e.g. 50/50 split on face/workplane family)
        if not has_clear_majority and rec.hosting_requirement in (
            HOSTING_FACE_BASED,
            HOSTING_WORKPLANE_BASED,
        ):
            return (
                CONSISTENCY_INFO,
                u"Multi-surface hosting split ('{}' vs '{}'); verify if intentional.".format(
                    host_cat, dominant_cat
                ),
            )

        return (
            CONSISTENCY_WARNING,
            u"Host category '{}' differs from peer dominant Host '{}' (may be intentional or mis-hosted).".format(
                host_cat, dominant_cat
            ),
        )
