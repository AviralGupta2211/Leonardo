import pytest

from experiments import veto_record


@pytest.mark.parametrize(
    "key,value",
    [
        ("shadow", 5),
        ("eligible", 9),
        ("closest", 1),
        ("closest", 7),
        ("shadow", -1),
        ("eligible", 1.0),
        ("eligible", True),
    ],
)
def test_counter_limits(key, value):
    counts = {"eligible": 4, "shadow": 3, "closest": 3}
    veto_record.check_counts(counts, (1, 1), 2, 0)
    counts[key] = value
    with pytest.raises(ValueError):
        veto_record.check_counts(counts, (1, 1), 2, 0)


def test_same_paths_are_required():
    info = {"project": "a", "device": "b"}
    control = {"frame": 1, "eligible": 5, "shadow": 5, "closest": 2}
    actual = {**control, "shadow": 3}
    results = [{**info, "name": "test-strong"}]
    counters = {
        "test-identity": {**info, "counts": [control]},
        "test-strong": {**info, "counts": [actual]},
    }
    veto_record.validate(results, counters)
    actual["closest"] = 3
    with pytest.raises(ValueError, match="proposals"):
        veto_record.validate(results, counters)
