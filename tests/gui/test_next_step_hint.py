"""The Apps card shows one "Next:" line when an installed app needs something (nextstep.py)."""
from plumbcenter.discovery import AppStatus
from plumbcenter.gui.widgets.app_card import AppCard
from plumbcenter.registry import get_app


def _status(installed):
    return AppStatus("plumbscout", "PlumbScout", "", "released", "plumbnote/plumbscout", "", installed,
                     "/x" if installed else None, "1.0.0", "main", "abc1234", False, ["app", "demo"])


def test_card_shows_the_next_step_only_when_there_is_one(qapp):
    card = AppCard(get_app("plumbscout"))
    card.update_state(_status(True), next_hint="v2.0.0 is available. Click Update.")
    assert not card.next_label.isHidden()
    assert card.next_label.text() == "Next: v2.0.0 is available. Click Update."
    card.update_state(_status(True), next_hint=None)
    assert card.next_label.isHidden()
    card.update_state(_status(False), next_hint="Click Install to download it.")   # Install button says it
    assert card.next_label.isHidden()
