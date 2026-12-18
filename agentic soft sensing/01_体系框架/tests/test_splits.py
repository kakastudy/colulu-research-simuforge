import pandas as pd
import pytest

from agentic_soft_sensing.data.splits import chronological_split, rolling_splits


def frame(n=100):
    return pd.DataFrame({"target_time": pd.date_range("2020-01-01", periods=n, freq="h"), "target": range(n)})


def test_chronological_split_has_no_overlap():
    result = chronological_split(frame())
    assert result.summary["train"]["rows"] == 70
    assert result.summary["validation"]["rows"] == 15
    assert result.summary["test"]["rows"] == 15
    assert result.frame[result.frame.split == "train"].target_time.max() < result.frame[result.frame.split == "validation"].target_time.min()


def test_invalid_split_fractions_rejected():
    with pytest.raises(ValueError):
        chronological_split(frame(), train_fraction=0.8, validation_fraction=0.3, test_fraction=0.1)


def test_rolling_splits_expand_train_and_keep_test_later():
    folds = rolling_splits(frame(), n_splits=3, initial_fraction=0.5, test_fraction=0.1)
    assert len(folds) == 3
    assert len(folds[0][0]) == 50 and len(folds[1][0]) == 60
    assert folds[0][0].target_time.max() < folds[0][1].target_time.min()
