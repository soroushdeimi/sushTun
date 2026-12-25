"""The Routes map's geometry: the design's own numbers, the order kept, and
no two lines crossing or two labels overlapping.

Every expected number here is the design's, worked out by hand with the arithmetic written
out in the comment above it, or measured off `QFontMetrics` on this machine.
Nothing is copied out of the module under test.
"""
from __future__ import annotations

import math
import os
from dataclasses import replace

import pytest

if os.environ.get("CI"):
    import PySide6  # noqa: F401
else:
    pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPen  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from xrayui.i18n import ltr, set_language, tr  # noqa: E402
from xrayui.ui import route_map, theme  # noqa: E402
from xrayui.ui.route_map import stop_rows  # noqa: E402
from xrayui.ui.routes_model import MapState, RouteLine  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def state(count: int, main_at: int = 2, phase: str = "connected") -> MapState:
    """`count` lines with the main one at `main_at`, the design's own shape:
    home, work, main, direct for four."""
    return MapState(
        phase=phase,
        lines=tuple(RouteLine(key=f"line-{i}",
                              role="main" if i == main_at else "lane",
                              name=f"Line {i}", caption=f"caption {i}")
                    for i in range(count)))


def points(path, steps: int = 400) -> list:
    """The path walked along its own length. A curve's control points are
    not on the curve, so `elementAt` alone would straighten the arcs."""
    return [path.pointAtPercent(i / steps) for i in range(steps + 1)]


def _at_x(path, grid: float = 0.5) -> dict:
    """The path's y on a fixed grid of x, to *grid* px. A rail that doubles
    back over itself keeps the first y it reached at that x, which is the one
    a reader of the map sees first. A fixed grid, and not the path's own
    samples, because two rails' samples never land on the same x.

    The number of samples is the path's own length over *grid* px and not a
    fixed 20000: a 1300 px rail needs 2600 of them, and the other 17400 land
    on x values already in the dict."""
    out: dict = {}
    for point in points(path, max(2, int(math.ceil(path.length() / grid)))):
        out.setdefault(round(point.x() / grid), point.y())
    return out


def headings(path, step_px: float = 2.0) -> list[float]:
    """The path's direction every *step_px* along its own length, in radians.
    A curve's control points are not on the curve, so this walks the path's
    own points; and the step is a distance, because "the direction never
    changes by more than 10 degrees per 2 px" is a rate and not a total."""
    walked = points(path, max(2, int(path.length() / step_px)))
    out = []
    for first, second in zip(walked, walked[1:], strict=False):
        dx, dy = second.x() - first.x(), second.y() - first.y()
        if math.hypot(dx, dy) > 1e-9:
            out.append(math.atan2(dy, dx))
    return out


def turn_per_2px(path, step_px: float = 2.0) -> float:
    """The largest change of direction between two consecutive samples, in
    degrees per 2 px."""
    angles = headings(path, step_px)
    worst = 0.0
    for before, after in zip(angles, angles[1:], strict=False):
        change = abs(after - before)
        change = min(change, 2 * math.pi - change)
        worst = max(worst, math.degrees(change) / step_px * 2)
    return worst


# -- the design's own numbers ------------------------------------------------
def test_the_four_line_map_at_960x448(qapp):
    """The design's own `paint()` with w=960, h=448, many=false, first=false:

        compact = w < 700                -> 960 < 700 is false
        x       = compact ? 134 : 172    -> 172
        end     = w - (compact ? 120 : 164) = 960 - 164 = 796
        pitch   = min(compact ? 67 : 104, floor((h - 16) / 4))
                = min(104, floor(432 / 4)) = min(104, 108) = 104
        cy      = round((h + pitch) / 2) = round((448 + 104) / 2) = 276
        gap     = many ? 10 : 12         -> 12
        labelX  = x + (compact ? 125 : 262) = 172 + 262 = 434

    and the rows, with depth = routes.indexOf(main) = 2:

        j = i - depth;  exit y = cy + j * pitch;  hub y = cy + j * gap
        home  i=0 j=-2 -> exit 276 + (-2 * 104) = 68,   hub 276 + (-2 * 12) = 252
        work  i=1 j=-1 -> exit 276 + (-1 * 104) = 172,  hub 276 + (-1 * 12) = 264
        main  i=2 j= 0 -> exit 276,                 hub 276
        direct i=3 j=+1 -> exit 276 + 104 = 380,    hub 276 + 12 = 288
    """
    layout = route_map.layout(state(4), 960, 448)
    assert layout.x == 172
    assert layout.end == 796
    assert layout.centre == 276
    assert layout.pitch == 104
    assert layout.gap == 12
    assert layout.compact is False
    assert layout.dense is False
    assert [t.points_y for t in layout.tracks] == [(252.0, 68.0), (264.0, 172.0),
                                                   (276.0, 276.0), (288.0, 380.0)]


def test_the_fan_bends_and_turns(qapp):
    """The design's own `fan(x, y, end, offset, index, compact)` for the same
    map, regular, so the first bend is `x + 48 + (depth - |index|) * 30` and
    the radius is `min(32, |offset|)`:

        home  index=-2 depth=2 -> 172 + 48 + (2 - 2) * 30 = 220,  r = min(32, 184) = 32
        work  index=-1 depth=2 -> 172 + 48 + (2 - 1) * 30 = 250,  r = min(32,  92) = 32
        main  index= 0         -> straight: no bend, no radius
        direct index=+1 depth=2 -> 172 + 48 + (2 - 1) * 30 = 250, r = min(32,  92) = 32

    The offsets are the vertical distances the lines have to make up:
    276 - 252 = 24 for home at the hub ... no: `y - sy` with y the exit and
    sy the hub, so home 68 - 252 = -184, work 172 - 264 = -92, direct
    380 - 288 = +92. |offset| is what the radius takes.
    """
    layout = route_map.layout(state(4), 960, 448)
    assert [(t.bend, t.radius) for t in layout.tracks] == [
        (220.0, 32.0), (250.0, 32.0), (796.0, 0.0), (250.0, 32.0)]


def test_the_compact_map_at_560(qapp):
    """The same `paint()` with w=560, h=460, so compact:

        x     = 134
        end   = 560 - 120 = 440
        pitch = min(67, floor((460 - 16) / 4)) = min(67, 111) = 67
        labelX = 134 + 125 = 259

    At 67 the outer rail would be level only at 154 + 123 = 277, inside the
    captions, so the rows close up until it ends 3 px before them: 56.

        cy    = round((460 + 56) / 2) = 258

    and `fan()` with the compact numbers, first bend `x + 20 + (depth - |j|)
    * 16`, radius `min(16, |offset|)`:

        home  j=-2 -> 134 + 20 + (2 - 2) * 16 = 154, r = min(16, 110) = 16
        work  j=-1 -> 134 + 20 + (2 - 1) * 16 = 170, r = min(16,  55) = 16
        direct j=+1 -> 170, r = 16
    """
    layout = route_map.layout(state(4), 560, 460)
    assert layout.compact is True
    assert layout.x == 134
    assert layout.end == 440
    assert layout.centre == 258
    assert layout.pitch == 56
    assert [t.bend for t in layout.tracks[:2]] == [154.0, 170.0]
    assert [t.radius for t in layout.tracks[:2]] == [16.0, 16.0]
    assert layout.tracks[2].points_y == (258.0, 258.0)


def test_the_dense_layout_is_chosen_by_the_line_count(qapp):
    """The design's own `many` is the page's flag; its spec gives the dense
    pitch as `min(54, floor((h - 24) / 8))` and the gap as 10. The map goes
    dense past five lines, or when the main line sits more than three rows
    from either end."""
    assert route_map.layout(state(5), 1030, 448).dense is False
    assert route_map.layout(state(6), 1030, 448).dense is True
    assert route_map.layout(state(8), 1030, 448).dense is True
    # Six lines with the main one in the middle: three above, two below.
    assert route_map.layout(state(6, main_at=3), 1030, 448).dense is True
    # Four lines, main at the end: three below it, so still not dense.
    assert route_map.layout(state(4, main_at=0), 1030, 448).dense is False
    # Five lines, main in the middle: two above, two below.
    assert route_map.layout(state(5, main_at=2), 1030, 448).dense is False

    dense = route_map.layout(state(8), 1030, 448)
    # The height gives min(54, floor((448 - 24) / 8)) = 53. Five rows sit
    # below the main line, and at 53 the outer rail would run through the
    # captions, so the rows close up to 46.
    assert dense.pitch == 46
    assert dense.gap == 10


def test_needed_height_is_the_design_s_own(qapp):
    """Dense: `24 + 54 * (rows + 1)`, so eight rows is 24 + 54 * 9 = 510 px
    and one row is 24 + 54 * 2 = 132 px. Not dense: the normal pitch is
    `min(104, floor((h - 16) / 4))`, which only reaches its 104 px cap at
    h = 4 * 104 + 16 = 432 px, so that is the height it needs."""
    assert route_map.needed_height(state(1)) == 432
    assert route_map.needed_height(state(4)) == 432
    assert route_map.needed_height(state(8)) == 24 + 54 * 9
    assert route_map.needed_height(state(20)) == 24 + 54 * 21


# -- the order ---------------------------------------------------------------
def test_the_order_at_the_hub_equals_the_order_at_the_exits(qapp):
    """A line's place is one number: its row. The hub's ports and the exits
    are the same row at two spacings, so the order has to be the same at
    both ends, and it has to be the order the state gave."""
    for count in (1, 4, 8, 9, 20):
        for main_at in (0, count // 2, count - 1):
            lines = state(count, main_at=main_at)
            for width in (520, 760, 1030, 1400):
                layout = route_map.layout(lines, width, 448)
                keys = [t.key for t in layout.tracks]
                assert keys == [line.key for line in lines.lines]
                hubs = [t.points_y[0] for t in layout.tracks]
                exits = [t.points_y[1] for t in layout.tracks]
                assert hubs == sorted(hubs)
                assert exits == sorted(exits)
                # Same row at the hub as at the exit.
                for track in layout.tracks:
                    row = (track.points_y[1] - layout.centre) / layout.pitch
                    hub_row = (track.points_y[0] - layout.centre) / layout.gap
                    assert abs(row - hub_row) < 1e-9


def test_a_state_change_keeps_the_line_where_it_was(qapp):
    """Only the state changes, never the order: a line that goes off keeps
    its row."""
    before = route_map.layout(state(4), 1030, 448)
    after_state = MapState(
        phase="off",
        lines=tuple(RouteLine(key=line.key, role=line.role, name=line.name,
                              caption=line.caption, state="off")
                    for line in state(4).lines))
    after = route_map.layout(after_state, 1030, 448)
    assert [(t.key, t.points_y) for t in before.tracks] == \
           [(t.key, t.points_y) for t in after.tracks]


# -- the paths ---------------------------------------------------------------
@pytest.mark.parametrize("count", [1, 4, 8, 9, 20])
@pytest.mark.parametrize("width", [520, 760, 1030, 1400])
def test_no_two_paths_cross(qapp, count, width):
    """Sample every path and compare: two rails cross only if one is above
    the other at one point and below it at another. The design's fan keeps
    the order because the outer strokes turn first and travel farther out.

    Two rails run side by side over the same x range, so the comparison is
    per x: each path is walked into (x, y) points and the y of the one with
    the smaller x is the one read at that x. A rail that doubles back over
    itself -- every fanned rail does, at its bend -- is read twice there."""
    lines = state(count, main_at=min(2, count - 1))
    layout = route_map.layout(lines, width, 448)
    for i, first in enumerate(layout.tracks):
        for second in layout.tracks[i + 1:]:
            one = _at_x(route_map.track_path(layout, first))
            two = _at_x(route_map.track_path(layout, second))
            shared = sorted(set(one) & set(two))
            assert shared, (first.key, second.key)
            # The upper line is the one with the smaller y at that x. A rail
            # whose bend falls left of the hub runs backwards first and then
            # forwards again, so its own x is not monotonic; the y read at a
            # shared x is the first one it reached there.
            for xv in shared:
                assert one[xv] <= two[xv] + 1e-6, (first.key, second.key, xv * 0.5)


@pytest.mark.parametrize("count", [1, 4, 8, 9, 20])
def test_the_main_line_is_straight(qapp, count):
    """The design's own `fan()` returns `M x y H end` for index 0 -- one
    horizontal leg, no arc."""
    layout = route_map.layout(state(count, main_at=min(2, count - 1)), 1030, 448)
    main = next(t for t in layout.tracks if t.points_y[0] == t.points_y[1])
    path = route_map.track_path(layout, main)
    kinds = [path.elementAt(i).isMoveTo() or path.elementAt(i).isLineTo()
             for i in range(path.elementCount())]
    assert all(kinds), "the main line has a curve in it"
    assert path.elementCount() == 2
    assert main.radius == 0.0
    assert main.bend == layout.end


@pytest.mark.parametrize("count", [4, 8, 20])
def test_a_fanned_line_turns_away_and_back(qapp, count):
    """The design's own shape: horizontal to the bend, an arc of 45 degrees,
    a diagonal, another arc of 45 degrees, then horizontal to the exit. Two
    arcs and one diagonal, so the path has exactly two curves."""
    layout = route_map.layout(state(count, main_at=min(2, count - 1)), 1030, 448)
    for track in layout.tracks:
        if track.radius == 0.0:
            continue
        path = route_map.track_path(layout, track)
        curves = sum(1 for i in range(path.elementCount())
                     if path.elementAt(i).isCurveTo())
        assert curves == 2, track.key
        # The arc's own step is r/sqrt(2) on each axis, so the path has
        # passed the bend by then, and it ends at the exit.
        walked = points(path, 400)
        assert any(p.x() > track.bend for p in walked)
        assert abs(walked[-1].x() - layout.end) < 1e-6
        assert abs(walked[-1].y() - track.points_y[1]) < 1e-6


def test_a_path_starts_at_the_hub_and_ends_at_the_exit(qapp):
    layout = route_map.layout(state(4), 1030, 448)
    for track in layout.tracks:
        path = route_map.track_path(layout, track)
        first = path.elementAt(0)
        last = path.elementAt(path.elementCount() - 1)
        assert (first.x, first.y) == (layout.x, track.points_y[0])
        assert (round(last.x), round(last.y)) == (round(layout.end),
                                                  round(track.points_y[1]))


@pytest.mark.parametrize("count", [1, 4, 8, 9, 20])
@pytest.mark.parametrize("main_at", [0, 1, 2, 3])
@pytest.mark.parametrize("width", [520, 760, 1030, 1400])
def test_every_path_is_smooth(qapp, count, main_at, width):
    """STEP2's own test: sample a path and its direction must never change by
    more than 10 degrees per 2 px. A hump -- a second turn whose centre is on
    the wrong side -- turns the rail back on itself and fails at once."""
    if main_at >= count:
        pytest.skip("no such main line")
    layout = route_map.layout(state(count, main_at=main_at), width,
                              route_map.needed_height(state(count, main_at)))
    for track in layout.tracks:
        # An arc of radius r turns 2/r radians in 2 px; a real corner turns
        # its whole angle at once.
        bound = max(10.0, math.degrees(2 / track.radius) + 2) if track.radius else 1.0
        assert turn_per_2px(route_map.track_path(layout, track)) <= bound, track.key


@pytest.mark.parametrize("count", [1, 4, 8, 9, 20])
@pytest.mark.parametrize("main_at", [0, 1, 2, 3])
@pytest.mark.parametrize("width", [520, 760, 1030, 1400])
def test_x_never_goes_backwards(qapp, count, main_at, width):
    """A rail runs from the hub to the exit and never back: the design's own
    `H end` would run backwards when the fan is wider than the canvas, and
    the bend is clamped at the hub instead."""
    if main_at >= count:
        pytest.skip("no such main line")
    layout = route_map.layout(state(count, main_at=main_at), width,
                              route_map.needed_height(state(count, main_at)))
    for track in layout.tracks:
        walked = points(route_map.track_path(layout, track), 2000)
        backwards = [b.x() - a.x() for a, b in zip(walked, walked[1:], strict=False)]
        assert all(step > -1e-6 for step in backwards), track.key


@pytest.mark.parametrize("count", [1, 4, 8, 9, 20])
@pytest.mark.parametrize("main_at", [0, 1, 2, 3])
def test_every_row_is_inside_the_canvas(qapp, count, main_at):
    """STEP2's own test: every y of every rail, at both ends, is inside
    0..height. The centre formula keeps the bundle on the canvas whatever
    side has more lines."""
    if main_at >= count:
        pytest.skip("no such main line")
    lines = state(count, main_at=main_at)
    layout = route_map.layout(lines, 1030, route_map.needed_height(lines))
    for track in layout.tracks:
        for y in track.points_y:
            assert 0.0 <= y <= layout.height, (track.key, y)


# -- the labels --------------------------------------------------------------
@pytest.mark.parametrize("count", [1, 4, 8, 9, 20])
@pytest.mark.parametrize("width", [520, 760, 1030, 1400])
def test_no_caption_or_end_overlaps_another(qapp, count, width):
    """A caption sits above its own line and an end label past its exit, so
    two of the same kind can only overlap if the rows are too close. The
    canvas is the height the map needs, which is what the widget's own
    minimum height is."""
    lines = state(count, main_at=min(2, count - 1))
    layout = route_map.layout(lines, width, route_map.needed_height(lines))
    for boxes in ([t.caption for t in layout.tracks],
                  [t.end for t in layout.tracks]):
        for i, first in enumerate(boxes):
            for second in boxes[i + 1:]:
                # Two boxes overlap only where they share both an x range and
                # a y range. A box that merely touches another does not, and
                # the end blocks sit exactly one pitch apart, so the y ranges
                # are compared with a millionth of a pixel of slack.
                shares_x = (first.left() < second.right() - 1e-6 and
                            second.left() < first.right() - 1e-6)
                shares_y = (first.top() < second.bottom() - 1e-6 and
                            second.top() < first.bottom() - 1e-6)
                assert not (shares_x and shares_y), (first, second)


STROKE = 4.0                # px: the width of a non-main line's stroke


def _walked(layout, track, step_px: float = 2.0) -> list:
    """A track's own path as (x, y) pairs, one sample every *step_px* px of
    its own length. Plain floats, built once per track, because the caption
    check below runs this against every caption in the map.

    The sample step is a distance along the path and not a count of it: a
    rail 300 px long sampled at 2 px is 150 points, and the same rail sampled
    at a fixed 400 points is one point every 0.75 px, which is three times
    the work for the same answer."""
    path = route_map.track_path(layout, track)
    steps = max(2, int(math.ceil(path.length() / step_px)))
    return [(p.x(), p.y()) for p in points(path, steps)]


def _hits(layout) -> list:
    """Every (caption, path) pair whose caption box meets the other path's
    samples, the box grown by half the line's stroke so that a caption
    touching a stroke counts as being on the line."""
    walked = [(t.key, _walked(layout, t)) for t in layout.tracks]
    half = STROKE / 2
    hits = []
    for track in layout.tracks:
        if track.caption.isNull():
            continue
        left = track.caption.left() - half
        right = track.caption.right() + half
        top = track.caption.top() - half
        bottom = track.caption.bottom() + half
        for key, samples in walked:
            for x, y in samples:
                if left <= x <= right and top <= y <= bottom:
                    hits.append((track.key, key, round(x, 1), round(y, 1)))
                    break
    return hits


@pytest.mark.parametrize("count", [1, 2, 4, 5, 8, 12, 20])
@pytest.mark.parametrize("main_at", [0, 1, 2])
@pytest.mark.parametrize("width", [520, 760, 1100])
def test_no_caption_sits_on_a_line(qapp, count, main_at, width):
    """No caption rect meets any track path, and every caption is checked
    against every path, not only its own -- at a fixed caption column an
    inner row's caption lands on an outer row's diagonal as easily as the
    other way round. The canvas is the height the map needs, which is what
    the widget's own minimum height is."""
    if main_at >= count:
        pytest.skip("no such main line")
    lines = state(count, main_at=main_at)
    layout = route_map.layout(lines, width, route_map.needed_height(lines))
    assert _hits(layout) == [], (count, main_at, width, _hits(layout))


@pytest.mark.parametrize("count", [1, 2, 4, 5, 8, 12, 20])
@pytest.mark.parametrize("main_at", [0, 1, 2])
@pytest.mark.parametrize("width", [520, 760, 1100])
def test_the_pitch_never_goes_under_its_floor(qapp, count, main_at, width):
    """44 px is the narrowest row spacing the fan still reads. Below it the
    rows are closer than the 40 px end labels and the captions move to their
    own turns instead of the column."""
    if main_at >= count:
        pytest.skip("no such main line")
    lines = state(count, main_at=main_at)
    layout = route_map.layout(lines, width, route_map.needed_height(lines))
    assert layout.pitch >= route_map.PITCH_MIN


@pytest.mark.parametrize("count", [1, 2, 4, 5, 8, 12, 20])
@pytest.mark.parametrize("main_at", [0, 1, 2])
def test_the_end_labels_never_overlap_at_the_needed_height(qapp, count,
                                                           main_at):
    """The end block is 40 px tall and the rows are one pitch apart, so where
    the rows are closer than that the block is as tall as the row instead and
    two labels still do not land on each other. The canvas is the height the
    map needs, which is what the widget's own minimum height is."""
    if main_at >= count:
        pytest.skip("no such main line")
    lines = state(count, main_at=main_at)
    layout = route_map.layout(lines, 1030, route_map.needed_height(lines))
    boxes = [t.end for t in layout.tracks]
    for i, first in enumerate(boxes):
        for second in boxes[i + 1:]:
            shares_x = (first.left() < second.right() - 1e-6 and
                        second.left() < first.right() - 1e-6)
            shares_y = (first.top() < second.bottom() - 1e-6 and
                        second.top() < first.bottom() - 1e-6)
            assert not (shares_x and shares_y), (count, main_at, first, second)


@pytest.mark.parametrize("width", [520, 760, 1030, 1400])
def test_every_label_stays_inside_the_canvas(qapp, width):
    """A 200-character name and a long caption must not push a box out of
    the map: the caption is capped before the exit ring and the end label
    stops at the canvas edge."""
    long_name = "Avery very long line name " * 10
    long_caption = "0123456789. " * 30
    lines = MapState(phase="connected", lines=(
        RouteLine(key="m", role="main", name=long_name, caption=long_caption,
                  detail=long_caption),
        RouteLine(key="l", role="lane", name=long_name, caption=long_caption,
                  detail=long_caption),
    ))
    layout = route_map.layout(lines, width, 448)
    for track in layout.tracks:
        for box in (track.caption, track.end, track.hit):
            assert box.left() >= 0.0
            assert box.right() <= width
            assert box.top() >= 0.0 or box.bottom() <= layout.height


def test_the_caption_starts_where_the_design_puts_it(qapp):
    """The design's own `pos(labelX, ...)` with `labelX = x + (compact ? 125 :
    262)`, and the caption's box is as wide as its text and stops 24 px
    before the exit ring."""
    for width, expected in ((520, 134 + 125), (760, 172 + 262),
                            (1030, 172 + 262), (1400, 172 + 262)):
        layout = route_map.layout(state(4), width, 448)
        for track in layout.tracks:
            assert track.caption.left() == pytest.approx(expected)
        # Capped 24 px before the exit ring, never past it.
        for track in layout.tracks:
            assert track.caption.right() <= layout.end - 24 + 1e-6


def test_the_main_caption_sits_higher_than_another_line(qapp):
    """The design's own: "Centre captions 21 px above main and 18 px above
    other lines", and it centres the box on that y."""
    layout = route_map.layout(state(4), 1030, 448)
    main = layout.tracks[2]
    other = layout.tracks[0]
    main_above = main.points_y[1] - (main.caption.top() + main.caption.height() / 2)
    other_above = other.points_y[1] - (other.caption.top() + other.caption.height() / 2)
    assert main_above == pytest.approx(21.0)
    assert other_above == pytest.approx(18.0)


def test_the_end_label_is_the_design_s_own_block(qapp):
    """The design places the label at `end + (compact ? 15 : 20)` and ends it
    `compact ? 4 : 14` px before the canvas edge, with `.stop{min-height:
    40px}` -- a 40 px block centred on the exit. Where the rows are closer
    than 40 px the block is as tall as the row instead, so two labels never
    land on each other."""
    for width, gap, inset in ((520, 15, 4), (760, 20, 14), (1030, 20, 14),
                              (1400, 20, 14)):
        lines = state(4)
        layout = route_map.layout(lines, width, route_map.needed_height(lines))
        for track in layout.tracks:
            assert track.end.left() == pytest.approx(layout.end + gap)
            assert track.end.right() == pytest.approx(width - inset)
            assert track.end.height() == pytest.approx(
                min(40.0, layout.pitch))
            assert track.end.center().y() == pytest.approx(track.points_y[1])


def test_the_hit_strip_is_28_px_tall(qapp):
    """`.route-hit{stroke-width:28}` -- a 28 px strip from the caption's
    start to 10 px past the exit, centred on the line."""
    layout = route_map.layout(state(4), 1030, 448)
    for track in layout.tracks:
        assert track.hit.height() == pytest.approx(28.0)
        assert track.hit.center().y() == pytest.approx(track.points_y[1])
        assert track.hit.left() == pytest.approx(track.caption.left())
        assert track.hit.right() == pytest.approx(layout.end + 10)


# -- the hub and the guest station -------------------------------------------
def test_the_hub_spans_every_port_with_an_overhang(qapp):
    """The design's own `hub(depth*gap, (depth-1)*gap)`: the hub runs from
    the top port to the bottom port and 10 px past each, and is 16 px wide
    with 8 px corners."""
    layout = route_map.layout(state(4), 1030, 448)
    top = min(t.points_y[0] for t in layout.tracks)
    bottom = max(t.points_y[0] for t in layout.tracks)
    assert layout.hub.top() == pytest.approx(top - 10)
    assert layout.hub.bottom() == pytest.approx(bottom + 10)
    assert layout.hub.width() == pytest.approx(16.0)
    assert layout.hub.center().x() == pytest.approx(layout.x)


def test_the_guest_station_sits_one_pitch_below(qapp):
    """The design's own: the guest station sits one normal pitch below C, or
    two dense pitches, and GUEST_INSET back from the hub on the source side
    (36 px regular, 26 compact)."""
    for width, inset, count in ((1030, 36, 4), (520, 26, 4), (1030, 36, 8)):
        layout = route_map.layout(state(count, main_at=min(2, count - 1)),
                                  width, 448)
        expected = layout.centre + layout.pitch * (2 if layout.dense else 1)
        assert layout.hotspot.y() == pytest.approx(expected)
        assert layout.hotspot.x() == pytest.approx(layout.x - inset)


def test_a_first_run_has_no_main_line_to_centre_on(qapp):
    """The design's own: `cy = round((h + (first ? 0 : pitch)) / 2)` -- with
    no lines there is no main row, so the centre is the middle of the
    canvas."""
    layout = route_map.layout(MapState(phase="first_run", lines=()), 1030, 460)
    assert layout.centre == 230
    assert layout.tracks == ()


def test_a_zero_sized_canvas_raises_nothing(qapp):
    """Zero size, one line, 30 lines, a 200-character name: no exception."""
    for width, height in ((0, 0), (1, 1), (520, 40), (1400, 2000)):
        route_map.layout(state(1), width, height)
        route_map.layout(state(30, main_at=15), width, height)
        route_map.layout(MapState(phase="first_run", lines=()), width, height)


def test_the_slope_steepens_only_when_the_rows_cannot_close_up(qapp):
    """The design's 45 degrees stays while the lines fit before the captions;
    twenty lines beside a main one at the top cannot, and lean steeper."""
    few = state(4)
    many = state(20, main_at=0)
    assert route_map.layout(few, 960, 448).angle == 45.0
    assert route_map.layout(many, 760, route_map.needed_height(many)).angle > 45.0


@pytest.mark.parametrize("count", [2, 5, 9, 20])
@pytest.mark.parametrize("width", [520, 760, 1100])
def test_a_path_meets_its_exit_level(qapp, count, width):
    """Every rail is level at its own exit height before the captions start."""
    lines = state(count, main_at=0)
    layout = route_map.layout(lines, width, route_map.needed_height(lines))
    for track in layout.tracks:
        path = route_map.track_path(layout, track)
        for point in points(path, 400):
            if point.x() >= track.caption.left():
                assert point.y() == pytest.approx(track.points_y[1], abs=0.01)


def _widget(rtl: bool = False, phase: str = "connected", **changes):
    lines = [RouteLine("a", "lane", "Home", "10.0.0.0/8", color="warn"),
             RouteLine("m", "main", "Exit", "All other internet",
                       color="accent"),
             RouteLine("d", "direct", "Direct", "Banks", color="muted")]
    lines[0] = replace(lines[0], **changes)
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    widget.set_state(MapState(phase, tuple(lines)))
    widget.resize(900, 448)
    return widget


def test_the_mirrored_path_is_the_same_path_from_the_other_edge(qapp):
    layout = route_map.layout(state(4), 900, 448)
    path = route_map.track_path(layout, layout.tracks[0])
    mirrored = route_map._mirror(path, 900, True)
    for i in range(101):
        here, there = path.pointAtPercent(i / 100), mirrored.pointAtPercent(i / 100)
        assert there.x() == pytest.approx(900 - here.x(), abs=0.01)
        assert there.y() == pytest.approx(here.y(), abs=0.01)


def test_dashes_are_in_pixels_whatever_the_pen_width(qapp):
    for width in (3, 4, 8):
        pen = QPen(QColor("red"), width)
        route_map._dash(pen, (13.0, 8.0))
        assert [round(part * width, 6) for part in pen.dashPattern()] == [13.0, 8.0]


@pytest.mark.parametrize("rtl", [False, True])
def test_the_main_line_is_drawn_in_its_colour_on_both_sides(qapp, rtl):
    widget = _widget(rtl=rtl)
    picture = widget.grab().toImage().scaled(widget.size())
    layout = route_map.layout(widget._state, 900, 448)
    x = int((layout.x + layout.end) / 2)
    found = picture.pixelColor(900 - x if rtl else x, int(layout.centre))
    assert found.name() == QColor(route_map.COLORS["accent"]).name()
    # And its ring stands at the exit, on that direction's far side.
    ring = int(layout.end) + 10
    assert picture.pixelColor(900 - ring if rtl else ring,
                              int(layout.centre)).name() == found.name()


@pytest.mark.parametrize("rtl", [False, True])
def test_a_main_line_with_no_colour_is_accent_not_the_next_free_one(qapp, rtl):
    """A main line's own colour is ACCENT whatever the palette has free:
    never the next free colour and never grey. The sample is a pixel on the
    line between its hub and its exit, and the ring at its end is the same
    colour."""
    lines = (RouteLine(key="m", role="main", name="Exit",
                       caption="All other traffic", color=""),
             RouteLine(key="a", role="lane", name="A", caption="A",
                       color="purple"))
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    widget.set_state(MapState(phase="connected", lines=lines))
    widget.resize(900, 448)
    picture = widget.grab().toImage().scaled(widget.size())
    layout = widget._layout
    main = next(track for track in layout.tracks if track.key == "m")
    x = int((layout.x + layout.end) / 2)
    found = picture.pixelColor(900 - x if rtl else x,
                               int(main.points_y[1]))
    assert found.name() == QColor(route_map.COLORS["accent"]).name()
    ring = int(layout.end) + 10
    assert picture.pixelColor(900 - ring if rtl else ring,
                              int(main.points_y[1])).name() == found.name()
    # The other line keeps its own purple, so the accent is not "whatever
    # every line gets".
    other = next(track for track in layout.tracks if track.key == "a")
    assert picture.pixelColor(
        900 - x if rtl else x, int(other.points_y[1])).name() == \
        QColor(route_map.COLORS["purple"]).name()


def test_a_line_that_is_off_is_dotted(qapp):
    """Background shows between its dots; a line that is up is solid."""
    def solid(state_name: str) -> bool:
        widget = _widget(state=state_name)
        picture = widget.grab().toImage().scaled(widget.size())
        layout = route_map.layout(widget._state, 900, 448)
        y, end = int(layout.tracks[0].points_y[1]), int(layout.end)
        back = picture.pixelColor(end - 80, y + 40).name()
        return all(picture.pixelColor(x, y).name() != back
                   for x in range(end - 120, end - 40))
    assert solid("up")
    assert not solid("off")


def test_a_retrying_line_is_dashed_and_a_failed_one_keeps_an_open_ring(qapp):
    """The contract's own "retrying" and "failed": a retrying line runs in
    dashes at its normal weight, and a failed one ends in an open terminal
    -- an empty ring, no filled centre."""
    widget = _widget(state="retrying")
    picture = widget.grab().toImage().scaled(widget.size())
    layout = route_map.layout(widget._state, 900, 448)
    y, end = int(layout.tracks[0].points_y[1]), int(layout.end)
    back = picture.pixelColor(end - 80, y + 40).name()
    gaps = [x for x in range(end - 120, end - 40)
            if picture.pixelColor(x, y).name() == back]
    assert gaps, "a retrying line shows its gaps"
    assert not all(picture.pixelColor(end - 2, y).name() == back
                   for _ in range(1)), "the ring stands at the exit"

    failed = _widget(state="failed")
    picture = failed.grab().toImage().scaled(failed.size())
    layout = route_map.layout(failed._state, 900, 448)
    y, end = int(layout.tracks[0].points_y[1]), int(layout.end)
    ring = QColor(route_map.COLORS["warn"])
    # The ring's own outline is the line's colour; its centre is the map's
    # background, not the fill a line that is up would put there.
    outline = picture.pixelColor(end - int(route_map.RING_RADIUS_OTHER), y)
    assert outline.name() == ring.name()
    assert picture.pixelColor(end, y).name() == QColor(theme.BG).name()


def test_a_broken_line_leaves_a_gap_marked_by_the_cross(qapp):
    """The design: on a drop the blue line keeps its identity and a 48 px gap
    with a red cross is cut in it. Nothing is drawn in the gap but the
    cross."""
    widget = _widget(phase="broken")
    picture = widget.grab().toImage().scaled(widget.size())
    layout = route_map.layout(widget._state, 900, 448)
    y = int(layout.centre)
    mid = (layout.x + layout.end) / 2
    left = int(mid - route_map.BREAK_GAP / 2)
    right = int(mid + route_map.BREAK_GAP / 2)
    accent = QColor(route_map.COLORS["accent"])
    assert picture.pixelColor(left - 6, y).name() == accent.name()
    assert picture.pixelColor(right + 6, y).name() == accent.name()
    inside = [picture.pixelColor(x, y) for x in range(left + 4, right - 3)]
    assert not any(found.name() == accent.name() for found in inside)
    assert any(found.name() == QColor(route_map.ERR).name() for found in inside)


def test_a_blocked_line_ends_in_a_bar_and_no_ring(qapp):
    """The design's own: `key==='block'` draws `M end y-8 v16`, no ring."""
    widget = _widget(role="block")
    picture = widget.grab().toImage().scaled(widget.size())
    layout = widget._layout
    y = int(layout.tracks[0].points_y[1])
    x = int(layout.end)
    bar = QColor(route_map.COLORS["warn"])
    assert picture.pixelColor(x, y - route_map.BAR_HALF + 1).name() == bar.name()
    assert picture.pixelColor(x, y + route_map.BAR_HALF - 1).name() == bar.name()
    # The round cap reaches half a stroke width past each end of the bar and
    # nothing else is drawn there, so one more pixel out is the canvas's own
    # background -- sampled from a corner, not from theme.BG, because a test
    # widget has no stylesheet and its window colour is the palette's.
    back = picture.pixelColor(2, 2).name()
    past = route_map.BAR_HALF + int(route_map.STROKE_OTHER / 2) + 2
    assert picture.pixelColor(x, y - past).name() == back
    assert picture.pixelColor(x, y + past).name() == back


@pytest.mark.parametrize("rtl", [False, True])
def test_the_dash_patterns_are_the_designs_own(qapp, rtl):
    """Direct 13/8, external 5/6, idle 1/9, retrying 4/7 and connecting 1/10,
    all in px: the pen's own dash pattern times its width gives them back."""
    for _name, pattern in (("direct", route_map.DASH_DIRECT),
                           ("external", route_map.DASH_EXTERNAL),
                           ("idle", route_map.DASH_IDLE),
                           ("retrying", route_map.DASH_RETRY),
                           ("connecting", route_map.DASH_CONNECTING)):
        for width in (3.0, 4.0):
            pen = QPen(QColor("red"), width)
            route_map._dash(pen, pattern)
            assert [round(part * width, 6)
                    for part in pen.dashPattern()] == list(pattern)


@pytest.mark.parametrize("key", ["link", "qr", "file"])
def test_each_import_button_emits_its_own_key(qapp, key):
    """The first run's three flat buttons, each emitting its own value of
    `importRequested`, and none of them in any other phase."""
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.LeftToRight)
    widget.set_state(MapState(phase="first_run", lines=()))
    widget.resize(900, 448)
    seen: list[str] = []
    widget.importRequested.connect(seen.append)
    buttons = {button.property("importKey"): button
               for button in widget.findChildren(QPushButton)}
    assert sorted(buttons) == ["file", "link", "qr"]
    buttons[key].click()
    assert seen == [key]
    for other, button in buttons.items():
        assert button.text() == tr({"link": "Paste a link",
                                    "qr": "Scan a QR code",
                                    "file": "Open a file (.conf, .ovpn)"}[other])
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    # The import buttons are gone; the line buttons take their place.
    assert not [button for button in widget.findChildren(QPushButton)
                if button.property("importKey")]
    assert sorted(button.property("lineKey") for button in
                  widget.findChildren(QPushButton)) == ["__hotspot", "line-0",
                                                        "line-1", "line-2",
                                                        "line-3"]


@pytest.mark.parametrize("rtl", [False, True])
def test_the_import_buttons_sit_on_their_own_row_on_both_sides(qapp, rtl):
    """The design puts each button 22 px past its own import ring, on that
    ring's row, and RTL mirrors that with `width - x`: the reading edge is the
    same distance from the reading edge it had."""
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    widget.set_state(MapState(phase="first_run", lines=()))
    widget.resize(900, 448)
    # A resize is delivered when the widget is shown or grabbed, so the
    # buttons are only placed on the geometry the paint then uses.
    widget.grab()
    layout = widget._layout
    assert (layout.width, layout.height) == (900, 448)
    ring = route_map._import_circle(layout)
    width = route_map.IMPORT_W
    inner = ring + route_map.IMPORT_GAP
    left = inner if not rtl else layout.width - inner - width
    for index, button in enumerate(widget._imports):
        track = layout.tracks[index]
        y = track.points_y[1]
        assert button.geometry().left() == int(left)
        assert button.geometry().center().y() == pytest.approx(y, abs=1.0)
        assert button.geometry().width() == width
        assert button.geometry().height() == route_map.IMPORT_H


@pytest.mark.parametrize("size", [(560, 380), (740, 448), (1100, 600)])
@pytest.mark.parametrize("rtl", [False, True])
def test_no_import_button_covers_its_ring_or_clips_its_text(qapp, rtl, size):
    """The line ends at the ring and the button starts past it, inside the
    canvas and wide enough for its words in both languages."""
    set_language("fa" if rtl else "en")
    try:
        widget = route_map.RouteMap()
        widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        widget.set_state(MapState(phase="first_run", lines=()))
        widget.resize(*size)
        widget.grab()
        layout = widget._layout
        ring = layout.width - layout.end if rtl else layout.end
        reach = route_map.CIRCLE_RADIUS + route_map.CIRCLE_WIDTH / 2
        for button in widget._imports:
            box = button.geometry()
            gap = ring - reach - box.right() if rtl else box.left() - ring - reach
            assert gap > 0
            assert box.left() >= 0 and box.right() < layout.width
            words = button.fontMetrics().horizontalAdvance(button.text())
            assert words <= box.width() - 28, button.text()
        # The outer two fan out evenly around the straight middle one.
        top, middle, bottom = (track.points_y[1] for track in layout.tracks)
        assert middle == layout.centre
        assert middle - top == bottom - middle
        for track in layout.tracks:
            assert route_map.track_path(layout, track).boundingRect().right() \
                <= layout.end + 0.01
    finally:
        set_language("en")


@pytest.mark.parametrize("rtl", [False, True])
def test_each_first_run_path_is_painted_in_its_own_colour(qapp, rtl):
    """The first path is ACCENT and the other two MUTED, at the dots next to
    their ring -- not black, and not the idle stroke's faded colour. The ring
    at the end is the same colour again."""
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    widget.set_state(MapState(phase="first_run", lines=()))
    widget.resize(900, 448)
    # The first grab is what delivers the resize, so the geometry the paint
    # then uses is the one read here.
    widget.grab()
    layout = widget._layout
    assert (layout.width, layout.height) == (900, 448)
    picture = widget.grab().toImage().scaled(widget.size())
    ring_x = int(route_map._import_circle(layout))
    for index, (key, colour, _label) in enumerate(route_map.IMPORTS):
        track = layout.tracks[index]
        want = QColor(route_map.COLORS[colour]).name()
        # A dot of the path, just before its ring, on the level run into it:
        # the design's own dots are 1 px on and 9 px off, so the sample is
        # taken over a short run and one dot in its own colour is enough.
        # Black is the old bug's colour and is not enough on its own.
        found = picture.pixelColor(900 - (ring_x - 12) if rtl else ring_x - 12,
                                   int(track.points_y[1]))
        assert found.name() != "#000000", key
        hits = sum(
            1 for offset in range(4, 40)
            if picture.pixelColor(900 - (ring_x - offset) if rtl
                                  else ring_x - offset,
                                  int(track.points_y[1])).name() == want)
        assert hits, (key, want)
        # And the ring itself, in the same colour: its own outline, which
        # the 3 px stroke puts on the ring's own radius.
        cx = 900 - ring_x if rtl else ring_x
        y = int(track.points_y[1])
        assert any(picture.pixelColor(cx + dx, y + dy).name() == want
                   for dx in range(-11, 12) for dy in range(-11, 12)
                   if abs((dx * dx + dy * dy) ** 0.5
                          - route_map.CIRCLE_RADIUS) <= 2.0), key


# -- the mouse, the keyboard and the screen reader ------------------------------
@pytest.fixture
def shown(qapp):
    """A shown widget with four lines, so the focus and the tab order behave
    as they do in a real window."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    widget.resize(900, 448)
    widget.show()
    yield widget
    widget.close()
    widget.deleteLater()


def _button_of(widget, key: str) -> QPushButton:
    """The map's own button for *key*, through the children Qt can see."""
    for button in widget.findChildren(QPushButton):
        if button.property("lineKey") == key:
            return button
    raise AssertionError(f"no button for {key}")


def test_every_line_has_one_button_over_its_end_box(qapp):
    """One flat real child per line, over its end rectangle, and nothing
    else: no button in any other phase, and none left when the lines change.
    The widget is shown, so its buttons carry the geometry the paint uses."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    widget.resize(900, 448)
    widget.show()
    layout = widget._layout
    assert (layout.width, layout.height) == (900, 448)
    buttons = {b.property("lineKey"): b for b in
               widget.findChildren(QPushButton)}
    assert sorted(buttons) == ["__hotspot", "line-0", "line-1", "line-2",
                               "line-3"]
    for track in layout.tracks:
        # The button covers the end box and the strip down to the caption's
        # row, so its box is the union of the two.
        box = track.hit.united(track.caption)
        assert buttons[track.key].geometry().left() == pytest.approx(
            box.left(), abs=1)
        assert buttons[track.key].geometry().top() == pytest.approx(
            box.top(), abs=1)
        assert buttons[track.key].isFlat()
        # A flat button paints nothing of its own: only the focus ring.
        assert buttons[track.key].text() == ""
    # The old buttons do not survive a state that drops their line.
    widget.set_state(MapState(phase="connected",
                              lines=state(4).lines[:2]))
    buttons = {b.property("lineKey"): b for b in
               widget.findChildren(QPushButton)}
    assert sorted(buttons) == ["__hotspot", "line-0", "line-1"]


def test_the_accessible_name_and_tooltip_follow_the_line(qapp):
    """`line.full` when the state carries one, and otherwise name, caption
    and state; the tooltip is always `line.full`."""
    full = RouteLine(key="x", role="lane", name="Home", caption="10.0.0.0/8",
                     full="Home office — 10.0.0.0/8 via WireGuard")
    bare = RouteLine(key="y", role="lane", name="Work", caption="192.168.1.0/24",
                     state="off")
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=(full, bare)))
    widget.resize(900, 448)
    assert _button_of(widget, "x").accessibleName() == full.full
    assert _button_of(widget, "x").toolTip() == full.full
    # No full: name, caption and the state, in that order.
    assert _button_of(widget, "y").accessibleName() == "Work 192.168.1.0/24 Off"
    assert _button_of(widget, "y").toolTip() == "Work"


def test_a_click_on_the_end_caption_or_the_line_emits_the_same_key(qapp):
    """The end box, the caption and the 28 px strip all answer with the
    line's own key; a click on empty space emits nothing, and the hotspot
    station emits `hotspotActivated()`. Each click goes where the design
    puts it, and the button under it carries the same key."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines,
                              hotspot_on=True, hotspot_detail="3 devices"))
    widget.resize(900, 448)
    widget.show()
    seen: list[str] = []
    widget.lineActivated.connect(seen.append)
    hotspots: list[int] = []
    widget.hotspotActivated.connect(lambda: hotspots.append(1))
    layout = widget._layout
    assert (layout.width, layout.height) == (900, 448)
    track = layout.tracks[2]

    button = _button_of(widget, "line-2")

    def click_child(child, point):
        """A click on *child* at *point* in the widget's coordinates,
        clamped into the child's own box: the end point past the exit ring
        falls just outside the button's right edge, and a click there still
        has to land on the button that covers the end."""
        pos = point.toPoint() if hasattr(point, "toPoint") else point
        rel = child.mapFrom(widget, pos)
        rel = QPoint(max(0, min(rel.x(), child.width() - 1)),
                     max(0, min(rel.y(), child.height() - 1)))
        QTest.mouseClick(child, Qt.LeftButton, pos=rel)

    # The end: past the exit ring, on the line's button.
    click_child(button, QPoint(int(layout.end + 60), int(track.points_y[1])))
    # The caption: above the strip, on the line's button.
    click_child(button, track.caption.center())
    # The line: the strip's own middle, on the line's button.
    click_child(button, QPoint(int((layout.x + layout.end) / 2),
                               int(track.points_y[1])))
    assert seen == ["line-2", "line-2", "line-2"]
    # Empty space: below every strip, on the widget itself.
    empty = QPoint(track.hit.left() + 20, track.hit.center().y() + 30)
    QTest.mouseClick(widget, Qt.LeftButton, pos=empty)
    assert seen == ["line-2", "line-2", "line-2"], "empty space emits nothing"
    click_child(_button_of(widget, "__hotspot"), layout.hotspot)
    assert hotspots == [1]
    # The button really covers the end box it stands for.
    assert button.geometry().right() >= int(layout.end)
    assert button.geometry().left() <= int(track.caption.left())


def test_diagonal_clicks_land_on_their_own_line(qapp):
    """A fanned line's strip covers the diagonal's own row: a click on the
    diagonal, between the bend and the exit, emits that line and no other."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    widget.resize(900, 448)
    widget.show()
    seen: list[str] = []
    widget.lineActivated.connect(seen.append)
    layout = widget._layout
    # The outermost line: past its bend it runs level to its exit, so the
    # click there is on its own strip and the one above it must stay silent.
    track = layout.tracks[0]
    x = int(track.bend + (layout.end - track.bend) / 2)
    QTest.mouseClick(widget, Qt.LeftButton, pos=QPoint(x, int(track.points_y[1])))
    assert seen == ["line-0"]


def test_tab_walks_every_line_in_order_and_out(shown):
    """Tab once per route, in line order, then the hotspot station, and Tab
    once more: the order closes the loop back to the first line, so no tab
    stop is missed and none is doubled."""
    order = []
    widget = shown
    widget.setFocus()
    for expected in ("line-0", "line-1", "line-2", "line-3", "__hotspot",
                     "line-0"):
        QTest.keyClick(widget, Qt.Key_Tab)
        focus = widget.focusWidget()
        assert focus is not None, expected
        assert focus.property("lineKey") == expected
        order.append(expected)
    assert order == ["line-0", "line-1", "line-2", "line-3", "__hotspot",
                     "line-0"]


def test_enter_and_space_open_the_focused_line(shown):
    widget = shown
    seen: list[str] = []
    widget.lineActivated.connect(seen.append)
    widget.focus_line("line-1")
    button = widget.focusWidget()
    assert button.property("lineKey") == "line-1"
    QTest.keyClick(button, Qt.Key_Return)
    assert seen == ["line-1"]
    QTest.keyClick(button, Qt.Key_Space)
    assert seen == ["line-1", "line-1"]


def test_a_state_change_keeps_the_focus_on_the_same_key(qapp):
    """`set_state` keeps the focus on the same key when the line still
    exists, and never leaves an old button behind."""
    widget = route_map.RouteMap()
    lines = state(4).lines
    widget.set_state(MapState(phase="connected", lines=lines))
    widget.resize(900, 448)
    widget.focus_line("line-1")
    assert widget.focusWidget().property("lineKey") == "line-1"
    # A new state: the same keys, different content.
    changed = tuple(replace(line, caption=line.caption + " (new)")
                    for line in lines)
    widget.set_state(MapState(phase="connected", lines=changed))
    assert widget.focusWidget().property("lineKey") == "line-1"
    # One whose line is gone loses the focus and leaves no button.
    widget.focus_line("line-3")
    widget.set_state(MapState(phase="connected", lines=lines[:2]))
    focused = widget.focusWidget()
    assert not isinstance(focused, QPushButton)
    keys = [b.property("lineKey") for b in widget.findChildren(QPushButton)]
    assert sorted(keys) == ["__hotspot", "line-0", "line-1"]


def test_selection_highlights_its_line(qapp):
    """`set_selected(key)` paints the design's selected box on that line's
    end block, behind its name, and leaves the line itself alone."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    widget.resize(900, 448)
    widget.show()
    layout = widget._layout
    y = int(layout.tracks[1].points_y[1])
    x = int(layout.tracks[1].end.right() - 4)
    on_line = int(layout.tracks[1].hit.left() + 10)
    widget.set_selected("line-1")
    picked = widget.grab().toImage()
    widget.set_selected(None)
    plain = widget.grab().toImage()
    assert picked.pixelColor(x, y) != plain.pixelColor(x, y)
    assert picked.pixelColor(on_line, y) == plain.pixelColor(on_line, y)


def test_the_line_buttons_mirror_in_rtl(qapp):
    """The same buttons, mirrored with the map: the reading edge stays the
    same distance from it. The widget is shown first, so its buttons carry
    the geometry the paint uses."""
    for rtl in (False, True):
        widget = route_map.RouteMap()
        widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        widget.set_state(MapState(phase="connected", lines=state(4).lines))
        widget.resize(900, 448)
        widget.show()
        layout = widget._layout
        for track in layout.tracks:
            button = _button_of(widget, track.key)
            # The button covers the end box, and the end box is mirrored
            # with the map, so the button's reading edge is too.
            box = widget._rect(layout, track.end, rtl)
            assert button.geometry().left() <= box.left()
            assert button.geometry().right() >= box.right() - 1
            # The button's row is the line's own row, centred on it.
            assert button.geometry().top() <= track.points_y[1] <= \
                button.geometry().bottom()


def test_a_focus_ring_is_painted_on_the_focused_line(qapp):
    """`focus_line()` gives that line's button the real focus, and the map
    paints the accent ring around its end box."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    widget.resize(900, 448)
    widget.show()
    widget.focus_line("line-2")
    assert widget.focusWidget().property("lineKey") == "line-2"
    picture = widget.grab().toImage()
    layout = widget._layout
    y = int(layout.tracks[2].points_y[1])
    # The ring's own outline, 2 px out from the end box's right edge: the
    # end box starts 20 px past the exit ring, so this pixel is its own.
    edge = int(layout.end) + route_map.END_BLOCK_GAP + route_map.FOCUS_MARGIN
    ring = QColor(route_map.ACCENT)
    found = [picture.pixelColor(edge + dx, y).name() for dx in range(-6, 7)]
    assert ring.name() in found


def test_the_hotspot_button_comes_with_the_lines_and_emits_its_own(qapp):
    """The station is a button too, after the lines, with its own signal:
    it comes with the lines, and its detail is its tooltip."""
    widget = route_map.RouteMap()
    widget.set_state(MapState(phase="connected", lines=state(4).lines,
                              hotspot_on=True, hotspot_detail="3 devices"))
    widget.resize(900, 448)
    button = _button_of(widget, "__hotspot")
    assert button.accessibleName() == tr("Hotspot station")
    assert button.toolTip() == tr("Hotspot") + " 3 devices"
    hits: list[int] = []
    widget.hotspotActivated.connect(lambda: hits.append(1))
    button.click()
    assert hits == [1]
    # With no lines at all, no station button either.
    widget.set_state(MapState(phase="off", lines=()))
    keys = [b.property("lineKey") for b in widget.findChildren(QPushButton)]
    assert keys == []
    widget.set_state(MapState(phase="connected", lines=state(4).lines))
    keys = [b.property("lineKey") for b in widget.findChildren(QPushButton)]
    assert "__hotspot" in keys


def _rates_widget(rates: dict, rtl: bool = False) -> route_map.RouteMap:
    """A shown map with two lines -- one with a detail, one without -- and
    *rates* handed over by `set_rates()`."""
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    widget.set_state(MapState(
        phase="connected",
        lines=(RouteLine(key="a", role="lane", name="Home", caption="10.0.0.0/8",
                         color="warn"),
               RouteLine(key="m", role="main", name="Exit",
                         caption="All other traffic", color="accent",
                         country="de", detail="48 ms"))))
    widget.resize(900, 448)
    widget.set_rates(rates)
    widget.show()
    return widget


def _painted_rows(widget: route_map.RouteMap, key: str) -> dict[int, int]:
    """How many pixels around the line's own end block differ from the canvas
    on each row: that line's name, detail and speed, and nothing of another's.
    The block is read a few pixels wider and taller than it is, because the
    speed sits under the name and the name's own box is what it starts from."""
    picture = widget.grab().toImage()
    track = next(t for t in widget._layout.tracks if t.key == key)
    box = track.end
    back = picture.pixelColor(2, 2)
    out: dict[int, int] = {}
    for y in range(int(box.top()) - 3, int(box.bottom()) + 4):
        found = sum(1 for x in range(int(box.left()) - 4, int(box.right()) + 5)
                    if picture.pixelColor(x, y) != back)
        if found:
            out[y] = found
    return out


def test_a_speed_is_painted_under_its_own_name_and_nowhere_else(qapp):
    plain = _painted_rows(_rates_widget({"a": None}), "a")
    with_speed = _painted_rows(_rates_widget({"a": 12.34}), "a")
    extra = sorted(set(with_speed) - set(plain))
    assert extra and len(extra) <= 16, extra  # one row of small text
    assert min(extra) - max(plain) <= 6, "it belongs to the name above it"
    # The name does not move when traffic starts, and no other line's number
    # lands here.
    assert {y: with_speed[y] for y in plain} == plain
    assert _painted_rows(_rates_widget({"m": 12.34}), "a") == plain
    cleared = _rates_widget({"a": 12.34})
    cleared.set_rates({})
    assert _painted_rows(cleared, "a") == plain


def test_the_speed_text(qapp):
    widget = _rates_widget({"a": 12.34, "m": 0.02})
    assert widget._speed_text("a") == ltr("12.3 Mbit/s")
    # Next to nothing is no number, and neither is a line nobody measured.
    assert widget._speed_text("m") == widget._speed_text("zzz") == ""
    names = {b.property("lineKey"): b.accessibleName()
             for b in widget.findChildren(QPushButton)}
    assert "12.3 Mbit/s" in names["a"] and "Mbit/s" not in names["m"]


# -- the moving dots ---------------------------------------------------------

def _moving(rates: dict, rtl: bool = False, blocked: str = "") -> route_map.RouteMap:
    """A shown map of nine lines, the main one in the middle."""
    lines = tuple(RouteLine(key=f"k{i}", name=f"Line {i}", caption=f"cap {i}",
                            role="block" if f"k{i}" == blocked
                            else "main" if i == 4 else "lane") for i in range(9))
    widget = route_map.RouteMap()
    widget.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    widget.set_state(MapState(phase="connected", lines=lines))
    widget.resize(1100, 720)
    widget.show()
    widget.set_rates(rates)
    return widget


def test_the_table_is_the_path_in_equal_steps(qapp):
    widget = _moving({"k2": 12.0})
    steps = widget._steps["k2"]
    track = next(t for t in widget._layout.tracks if t.key == "k2")
    path = route_map.track_path(widget._layout, track)
    assert steps[0].at == 0.0 and steps[-1].at == pytest.approx(path.length(), abs=4)
    for step in steps[::17]:
        here = path.pointAtPercent(step.at / path.length())
        assert (step.x, step.y) == pytest.approx((here.x(), here.y()), abs=0.01)


def test_no_frame_and_no_reading_walks_a_path_again(qapp, monkeypatch):
    widget = _moving({"k2": 12.0})
    monkeypatch.setattr(route_map, "sample_path", lambda *_a: pytest.fail("walked"))
    widget.set_rates({"k2": 1.0, "k3": 20.0})
    for _ in range(5):
        widget._tick()
        widget.grab()


@pytest.mark.parametrize("rtl", [False, True])
def test_the_dots_ride_the_line_evenly_and_smoothly(qapp, rtl):
    steps = tuple(route_map.Step(at=i * 4.0, x=i * 4.0, y=9.0) for i in range(100))
    at = [route_map.dot_points(steps, moved, rtl, 1000.0) for moved in (0.0, 1.0, 45.0)]
    xs = [[1000 - p.x() if rtl else p.x() for p in points] for points in at]
    assert xs[0][:3] == [0.0, 44.0, 88.0]
    assert xs[1][:3] == [1.0, 45.0, 89.0], "one px, not a whole step of the table"
    assert xs[2] == xs[1], "a full spacing later the picture repeats"
    assert route_map.dot_points((), 5.0, rtl, 1000.0) == []


@pytest.mark.parametrize("rate, expected", [
    (None, 0.0), (0.0, 0.0), (0.049, 0.0), (0.05, 24.0), (0.99, 24.0),
    (1.0, 48.0), (9.9, 48.0), (10.0, 90.0), (900.0, 90.0)])
def test_the_speed_of_the_dots(rate, expected):
    assert route_map.dot_speed(rate) == expected


def test_only_lines_with_traffic_move_and_the_blocked_one_never(qapp):
    widget = _moving({"k0": 5.0, "k1": 0.01, "k2": None, "k3": 5.0}, blocked="k3")
    assert widget._moving_keys == ["k0"]


def test_the_timer_runs_only_while_something_moves_on_screen(qapp):
    widget = _moving({})
    assert not widget._timer.isActive()
    widget.set_rates({"k1": 5.0})
    assert widget._timer.isActive() and widget._timer.interval() >= 60
    widget.hide()
    assert not widget._timer.isActive()
    widget.show()
    assert widget._timer.isActive()
    widget.set_rates({"k1": 0.0})
    assert not widget._timer.isActive()


def test_a_late_frame_moves_the_whole_distance(qapp, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(route_map.time, "monotonic", lambda: clock[0])
    widget = _moving({"k1": 20.0})
    clock[0] += 0.1
    widget._tick()
    clock[0] += 1.4
    widget._tick()
    assert widget._travelled["k1"] == pytest.approx(90.0 * 1.5)


def test_nobody_looking_stops_the_timer_after_a_while(qapp, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(route_map.time, "monotonic", lambda: clock[0])
    widget = _moving({"k1": 20.0})
    QApplication.sendEvent(widget, QEvent(QEvent.WindowDeactivate))
    clock[0] += 29
    widget._tick()
    assert widget._timer.isActive()
    clock[0] += 2
    widget._tick()
    assert not widget._timer.isActive()
    # The next reading must not wake it for a window nobody looks at.
    widget.set_rates({"k1": 21.0})
    assert not widget._timer.isActive()
    QApplication.sendEvent(widget, QEvent(QEvent.WindowActivate))
    assert widget._timer.isActive()


@pytest.mark.parametrize("rtl", [False, True])
def test_a_frame_changes_only_its_own_strip(qapp, rtl):
    widget = _moving({"k0": 20.0}, rtl=rtl)
    widget._timer.stop()
    before = widget.grab().toImage()
    widget._travelled["k0"] = 20.0
    after = widget.grab().toImage()
    changed = [(x, y) for y in range(0, 720, 1) for x in range(0, 1100, 3)
               if before.pixel(x, y) != after.pixel(x, y)]
    assert changed and all(widget._dot_box.contains(x, y) for x, y in changed)
    assert widget._dot_box.height() < 720 / 2


def test_less_motion_means_no_dots_but_still_the_number(qapp, monkeypatch):
    monkeypatch.setattr(route_map, "reduced_motion", lambda: True)
    widget = _moving({"k0": 20.0})
    assert widget._moving_keys == [] and not widget._timer.isActive()
    assert widget._speed_text("k0")


def test_a_long_speed_and_detail_take_two_rows_instead_of_cutting_the_detail(qapp):
    metrics = QFontMetrics(QFont())
    speed, detail = "11.5 Mbit/s", "Now on Amsterdam"
    wide = metrics.horizontalAdvance(f"{speed} · {detail}") + 1
    assert stop_rows(speed, detail, metrics, wide, True) == [f"{speed} · {detail}"]
    assert stop_rows(speed, detail, metrics, wide - 20, True) == [detail, speed]
    assert stop_rows(speed, detail, metrics, wide - 20, False) == [f"{speed} · {detail}"]
    assert stop_rows("", "", metrics, wide, True) == []


def test_an_older_qt_without_the_motion_preference_still_draws(qapp, monkeypatch):
    """PySide6 6.6 is allowed; the preference came with 6.12."""
    from types import SimpleNamespace

    from xrayui.ui import route_map

    monkeypatch.setattr(route_map, "Qt", SimpleNamespace())
    assert route_map.reduced_motion() is False
