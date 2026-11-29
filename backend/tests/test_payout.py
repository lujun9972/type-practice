"""Unit tests for the payout module — the Segment result / XP awarding contract.

payout owns:
- SegmentResultModel: the validated shape of one finished segment (shared by
  PUT /api/progress and the anki award endpoint)
- award(): pure payout computation (full-sum vs index-dedup via already_counted)
"""
import pytest
from pydantic import ValidationError

from app.payout import SegmentResultModel, award


def _result(index=0, correctChars=3, timeMs=1000, accuracy=100):
    data = {"index": index, "correctChars": correctChars, "timeMs": timeMs}
    if accuracy is not None:
        data["accuracy"] = accuracy
    return data


class TestSegmentResultModel:
    def test_accepts_full_payload(self):
        model = SegmentResultModel.model_validate(_result(index=2, correctChars=7))
        assert model.index == 2
        assert model.correctChars == 7
        assert model.accuracy == 100

    def test_accuracy_is_optional_defaulting_to_zero(self):
        model = SegmentResultModel.model_validate(_result(accuracy=None))
        assert model.accuracy == 0

    def test_missing_correctchars_rejected(self):
        data = _result()
        del data["correctChars"]
        with pytest.raises(ValidationError):
            SegmentResultModel.model_validate(data)

    def test_missing_index_rejected(self):
        data = _result()
        del data["index"]
        with pytest.raises(ValidationError):
            SegmentResultModel.model_validate(data)

    def test_missing_timems_rejected(self):
        data = _result()
        del data["timeMs"]
        with pytest.raises(ValidationError):
            SegmentResultModel.model_validate(data)


def _model(**kwargs):
    return SegmentResultModel.model_validate(_result(**kwargs))


class TestAward:
    def test_full_session_sums_all_results(self):
        results = [_model(index=0, correctChars=3, timeMs=1000), _model(index=1, correctChars=5, timeMs=2000)]
        xp, seconds = award(results)
        assert xp == 8
        assert seconds == 3

    def test_dedup_skips_already_counted_indices(self):
        results = [_model(index=0, correctChars=3, timeMs=1000), _model(index=1, correctChars=5, timeMs=2000)]
        xp, seconds = award(results, already_counted={0})
        assert xp == 5
        assert seconds == 2

    def test_empty_results_award_nothing(self):
        assert award([]) == (0, 0)

    def test_all_wrong_awards_zero_xp_but_time_counts(self):
        xp, seconds = award([_model(index=0, correctChars=0, timeMs=4000)])
        assert xp == 0
        assert seconds == 4

    def test_models_are_accepted_directly(self):
        """award() takes validated SegmentResultModel instances."""
        models = [_model(index=0, correctChars=4, timeMs=2500)]
        assert award(models) == (4, 2)
