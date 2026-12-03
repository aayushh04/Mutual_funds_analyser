"""Tests for chart helpers in src/charts.py (layout logic only; nothing is rendered)."""

import plotly.graph_objects as go
import pytest

from src.charts import END_LABEL_GAP_PX, _label_shifts


def _fig(finals, height=340):
    fig = go.Figure([go.Scatter(x=[0, 1], y=[100, v]) for v in finals])
    fig.update_layout(height=height)
    return fig


def _positions(finals):
    fig = _fig(finals)
    per_unit = (340 - 90) / (max(finals + [100]) - min(finals + [100]))
    return [v * per_unit + s for v, s in zip(finals, _label_shifts(fig, finals))]


def test_close_labels_are_spread_apart_around_their_centre():
    finals = [353.0, 344.0, 229.0]
    pos = _positions(finals)
    assert pos[0] - pos[1] == pytest.approx(END_LABEL_GAP_PX)
    shifts = _label_shifts(_fig(finals), finals)
    assert shifts[0] == pytest.approx(-shifts[1])  # the pair spreads both ways
    assert shifts[2] == 0  # a label with room stays put


def test_labels_with_room_are_not_moved():
    assert _label_shifts(_fig([300.0, 150.0]), [300.0, 150.0]) == [0.0, 0.0]
    assert _label_shifts(_fig([300.0]), [300.0]) == [0.0]


def test_three_way_crowd_keeps_order_and_gap():
    finals = [200.0, 201.0, 202.0]
    pos = _positions(finals)
    assert pos[1] - pos[0] == pytest.approx(END_LABEL_GAP_PX)
    assert pos[2] - pos[1] == pytest.approx(END_LABEL_GAP_PX)
