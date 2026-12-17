import pytest

from experiments.take_disagreement import prioritize


def rows():
    return [{"frame": i, "min_block_ssim": 1.0} for i in range(1, 97)]


def test_rank_every_frame_without_reference_or_time_bias_on_distinct_scores():
    scores = rows()
    scores[95]["min_block_ssim"] = 0.76
    scores[14]["min_block_ssim"] = 0.81
    scores[2]["min_block_ssim"] = -0.04
    assert prioritize(scores) == [3, 96, 15, 1, 2]
    assert [r["frame"] for r in scores] == list(range(1, 97))


@pytest.mark.parametrize("bad", [True, None, float("inf"), float("nan"), 1.01, -1.01])
def test_reject_bad_scores_even_outside_top_five(bad):
    scores = rows()
    scores[-1]["min_block_ssim"] = bad
    with pytest.raises(ValueError):
        prioritize(scores)


def test_incomplete_or_repeated_timeline():
    scores = rows()
    with pytest.raises(ValueError):
        prioritize(scores[:-1])
    scores[-1]["frame"] = 95
    with pytest.raises(ValueError):
        prioritize(scores)
