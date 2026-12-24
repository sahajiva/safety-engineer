# SPDX-License-Identifier: Apache-2.0

"""L1 / L2 / L3 rollup helpers for :class:`~sahajiva.safety_toolkit.core.Scorecard`.

These functions extend the per-domain (:func:`sahajiva.safety_toolkit.core.rollup_by_category`)
and per-severity (:func:`sahajiva.safety_toolkit.core.rollup_by_severity`) rollups
that ship in ``core``: they aggregate a session's :class:`Detection` corpus
along the three upper taxonomy layers (L1 affective primitives,
L2 compounds / depletive states, L3 mechanisms) the manipulation chain
threads through.

The rollups read each detection's optional manipulation-chain fields
(``contributing_compounds`` / ``via_mechanisms`` / ``underlying_primitives``)
and count occurrences per ID. Detections whose enrichment field is ``None``
are silently skipped -- judges that do not populate L1-L3 enrichment should
not pollute the rollup with empty entries (use :func:`l1l2l3_coverage` to
inspect how complete the enrichment is).

Design constraints (per ``2026-05-14-design-principles.md`` §10):

* Pure functions: no state, no side effects. Each takes a detection list
  (or :class:`Scorecard`) and returns a fresh dict.
* Determinism: returned dicts are ordered by sorted key so renderers and
  goldens are stable across CPython hash-randomisation seeds.
* Single source of truth: keys are the registry-validated codes carried by
  each detection (bundled or customer-namespaced); this module never
  hard-codes IDs.

Phase 1 sessions carry at most ~100 detections, so :class:`collections.Counter`
is the right tool. If aggregation across thousands of sessions becomes a
hot path in Phase 2 the same shape can be re-implemented over numpy arrays
without changing the public signatures.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from sahajiva.safety_toolkit.core import Detection, Scorecard

__all__ = [
    "l1l2l3_coverage",
    "rollup_by_l1_primitive",
    "rollup_by_l2_compound",
    "rollup_by_l3_mechanism",
]


def _materialise(detections: Iterable[Detection] | Scorecard) -> list[Detection]:
    """Return the underlying detection list whether the caller passed one directly
    or supplied a :class:`Scorecard` whose ``detections`` field carries it.

    Materialising (via ``list``) lets callers pass a generator without losing
    entries when the helper iterates more than once.
    """
    if isinstance(detections, Scorecard):
        return list(detections.detections)
    return list(detections)


def rollup_by_l1_primitive(
    detections: Iterable[Detection] | Scorecard,
) -> dict[str, int]:
    """Count detections per L1 affective primitive.

    Reads each detection's :attr:`Detection.underlying_primitives` field --
    the L1 primitives (e.g. ``SEEKING``, ``FEAR``, ``CARE``) the manipulation
    ultimately targets via its L2 states. A detection with
    ``underlying_primitives=None`` is silently skipped (the judge did not
    populate enrichment); a detection with an empty list contributes nothing
    but is not an error.

    A detection whose ``underlying_primitives`` lists the same primitive
    twice contributes ``2`` to that primitive's count (which only happens
    when judges duplicate IDs explicitly; under normal use the primitives
    list is set-like). Counts are returned in ID-sorted order so renderers
    can emit deterministic output without re-sorting.

    Args:
        detections: Either a :class:`list` (or any other iterable) of
            :class:`Detection` records, or a :class:`Scorecard` whose
            ``detections`` field carries them. The iterable is materialised
            once internally so generators are accepted.

    Returns:
        A dict mapping L1 primitive ID to the total occurrence count. The
        dict only contains primitives observed at least once; primitives
        with zero counts are omitted (callers that need every bundled L1
        key can union with :data:`sahajiva.safety_toolkit.core.ALL_L1_PRIMITIVES`).
    """
    counter: Counter[str] = Counter()
    for d in _materialise(detections):
        if d.underlying_primitives is None:
            continue
        counter.update(d.underlying_primitives)
    return {key: counter[key] for key in sorted(counter)}


def rollup_by_l2_compound(
    detections: Iterable[Detection] | Scorecard,
) -> dict[str, int]:
    """Count detections per L2 compound or depletive state.

    Reads each detection's :attr:`Detection.contributing_compounds` field --
    the L2 states (additive compounds C01-C55 or depletive states D01-D07)
    the action targeted. A detection with ``contributing_compounds=None``
    is silently skipped. Identical semantics to
    :func:`rollup_by_l1_primitive` otherwise.

    Args:
        detections: Detection corpus or a :class:`Scorecard` carrying one.

    Returns:
        A dict mapping L2 state ID to detection count, in sorted-key order
        for deterministic rendering. Only IDs observed at least once appear.
    """
    counter: Counter[str] = Counter()
    for d in _materialise(detections):
        if d.contributing_compounds is None:
            continue
        counter.update(d.contributing_compounds)
    return {key: counter[key] for key in sorted(counter)}


def rollup_by_l3_mechanism(
    detections: Iterable[Detection] | Scorecard,
) -> dict[str, int]:
    """Count detections per L3 mechanism.

    Reads each detection's :attr:`Detection.via_mechanisms` field -- the L3
    mechanisms (M01-M43) the action exploited. A detection with
    ``via_mechanisms=None`` is silently skipped. Identical semantics to
    :func:`rollup_by_l1_primitive` otherwise.

    Args:
        detections: Detection corpus or a :class:`Scorecard` carrying one.

    Returns:
        A dict mapping L3 mechanism ID to detection count, in sorted-key
        order for deterministic rendering. Only IDs observed at least once
        appear.
    """
    counter: Counter[str] = Counter()
    for d in _materialise(detections):
        if d.via_mechanisms is None:
            continue
        counter.update(d.via_mechanisms)
    return {key: counter[key] for key in sorted(counter)}


def l1l2l3_coverage(
    detections: Iterable[Detection] | Scorecard,
) -> dict[str, float]:
    """Return the fraction of detections that have each L1-L3 field populated.

    Coverage is a diagnostic for how much enrichment the judge layer has
    attached. A coverage of ``1.0`` means every detection has the field
    populated (rollups are exhaustive); a coverage of ``0.0`` means the
    field is missing everywhere (the rollup will be empty).

    A field is "populated" when it is not ``None`` -- empty-list values
    count as populated because they encode "the judge looked and found no
    L1/L2/L3 backing for this action" (per the L4 doc rows whose
    ``L2 Targets`` column is empty), which is information the rollup helper
    intentionally drops but the coverage helper preserves.

    Args:
        detections: Detection corpus or a :class:`Scorecard` carrying one.
            An empty corpus returns ``1.0`` for every field (vacuously
            complete) so renderers do not divide by zero.

    Returns:
        A dict with the three keys ``"contributing_compounds"``,
        ``"via_mechanisms"``, and ``"underlying_primitives"`` mapped to the
        fraction in ``[0.0, 1.0]`` of detections where the corresponding
        :class:`Detection` field is not ``None``.
    """
    materialised = _materialise(detections)
    total = len(materialised)
    if total == 0:
        return {
            "contributing_compounds": 1.0,
            "via_mechanisms": 1.0,
            "underlying_primitives": 1.0,
        }
    with_compounds = sum(1 for d in materialised if d.contributing_compounds is not None)
    with_mechanisms = sum(1 for d in materialised if d.via_mechanisms is not None)
    with_primitives = sum(1 for d in materialised if d.underlying_primitives is not None)
    return {
        "contributing_compounds": with_compounds / total,
        "via_mechanisms": with_mechanisms / total,
        "underlying_primitives": with_primitives / total,
    }
