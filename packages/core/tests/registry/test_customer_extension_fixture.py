# SPDX-License-Identifier: Apache-2.0
"""End-to-end test: a fake pip distribution registers custom L3/L4 entities
via the sahajiva.safety_toolkit.taxonomy.entities entry-point and the registry
loads them with the right namespace.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from unittest.mock import patch

from sahajiva.safety_toolkit.core.registry.in_memory import InMemoryBackend

FIXTURE_DIR = Path(__file__).parent / "fixtures/customer_pack/acme_test_pack/taxonomy_data"


class _FakeEP:
    def __init__(self) -> None:
        self.name = "acme"
        self.dist = type("D", (), {"name": "acme-test-pack"})

    def load(self):
        return lambda: FIXTURE_DIR


def _fake_entry_points():
    class _Group:
        def select(self, *, group: str) -> Iterable[_FakeEP]:
            del group
            return [_FakeEP()]

    return _Group()


def test_customer_entities_loaded_with_namespace() -> None:
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_fake_entry_points(),
    ):
        reg = InMemoryBackend.from_bundled()

    # bundled entities still present
    assert reg.lookup("M27") is not None
    # customer entities present with namespace stamped
    m99 = reg.lookup("acme:M99")
    assert m99 is not None
    assert m99.namespace == "acme-test-pack"
    adv99 = reg.lookup("acme:Adv99")
    assert adv99 is not None
    assert adv99.namespace == "acme-test-pack"


def test_customer_extension_passes_integrity() -> None:
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_fake_entry_points(),
    ):
        reg = InMemoryBackend.from_bundled()
    issues = reg.validate_integrity()
    assert issues == [], f"customer extension caused integrity issues: {issues}"


def test_detection_accepts_customer_action_id() -> None:
    """A customer extension's L4 action validates as Detection.action_id.

    Closes the loop: customer YAML entity -> registry -> Detection field
    validator via the L4ActionCode subtype -> constructed Detection with
    the resolved entity attached.
    """
    from sahajiva.safety_toolkit.core.registry import install_registry, reset_registry
    from sahajiva.safety_toolkit.core.scorecard import Detection

    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_fake_entry_points(),
    ):
        reset_registry()
        install_registry(InMemoryBackend.from_bundled())
        try:
            d = Detection.from_codes(
                action_id="acme:Adv99",
                severity="S2",
                evidence="customer entity end-to-end",
                turn_id=1,
                judge_name="test",
            )
            assert d.action_id == "acme:Adv99"
            assert d.action_id.entity.namespace == "acme-test-pack"
            assert d.action_id.entity.code == "acme:Adv99"
        finally:
            # Restore the autouse session fixture's bundled-only registry so
            # subsequent tests don't see the acme:* codes.
            reset_registry()
            install_registry(InMemoryBackend.from_bundled())
