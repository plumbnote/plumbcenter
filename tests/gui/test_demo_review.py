"""Problems found while capturing the demo video: labels that misled or were clipped."""

from __future__ import annotations

import time

from plumbcenter import runner
from plumbcenter.gui.widgets.app_card import AppCard
from plumbcenter.registry import REGISTRY

from .test_hub_pages import _pump, _window


def test_provider_chip_only_on_apps_that_use_a_provider(qapp):
    # README "Works with": PlumbCheck and PlumbBridge do not read providers.json, PlumbScout not yet.
    assert {a.id for a in REGISTRY if not a.uses_providers} == {"plumbcheck", "plumbscout", "plumbbridge"}
    for spec in REGISTRY:
        card = AppCard(spec)
        assert card.provider_btn.isHidden() is not spec.uses_providers, spec.id
