from unittest.mock import patch

import pytest

from experiments import draft_panel as panel


def test_trial_unknown_and_late_failure(tmp_path):
    def fail(*args, **kwargs):
        raise RuntimeError("failed after plan")

    for brief, expected in [("spaceship", "unsupported"), ("blue mug", "error")]:
        row = panel.trial(tmp_path, brief, panel.Settings(), runner=fail)
        assert row["status"] == expected
        assert row["wall_s"] >= 0
        assert row["creative_acceptance"] == "incomplete"


@pytest.mark.parametrize("variant", ["hook", "settle", "legacy"])
def test_select_audit(variant):
    with (
        patch.object(panel.contacts, "audit") as standard,
        patch.object(panel.spatial, "audit") as special,
    ):
        plan = {"family": "kinetic", "effects": {variant: True}}
        panel.inspect(plan, {})
        assert (standard.call_count, special.call_count) == (
            (1, 0) if variant == "legacy" else (0, 1)
        )
        assert panel.inspect({"family": "tabletop"}, {}) is None
