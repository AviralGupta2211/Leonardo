import json
from pathlib import Path

import pytest

from experiments.motion_report import check

SEAL = "0eae821753c0773c2fef7bb9475f402ffc96ca8f7217a8fd3d9e80bf86bf3d5a"
REPORT = Path(__file__).resolve().parents[1] / "evidence/18-models/aggregate.json"


def test_published_policy_and_scores():
    receipt = json.loads(REPORT.read_text())
    assert check(receipt, SEAL) == {"deepseek": True, "kimi": True}
    with pytest.raises(ValueError):
        check(receipt, "a" * 64)


@pytest.mark.parametrize("field", ["backend", "role", "worker_s", "job_sha256", "extra"])
def test_reject_foreign_records(field):
    receipt = json.loads(REPORT.read_text())
    receipt["trials"][0]["roles"]["kimi"][field] = 0
    with pytest.raises(ValueError):
        check(receipt, SEAL)


def test_no_claim_from_changed_scores():
    receipt = json.loads(REPORT.read_text())
    receipt["trials"][1]["summary"]["deepseek"]["successful_repairs"] = 4
    with pytest.raises(ValueError):
        check(receipt, SEAL)
