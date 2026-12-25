"""The Routes map's geometry and its widget.

Every number here is the design's own. `layout()` and `track_path()` are pure:
tests check their numbers without pixels. The `RouteMap` widget paints them,
mirrors the coordinates for Persian with `W - x`, and carries one flat button
per line so the map can be clicked, tabbed through and read aloud.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, replace

from PySide6.QtCore import (
    QEvent,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from ..i18n import ltr, tr
from . import flags, theme
from .routes_model import MapState, RouteLine
from .theme import ACCENT, ERR, MUTED, TEXT, WARN

# A line's state as the accessible name reads it.
STATE_WORDS = {"up": "Up", "off": "Off", "connecting": "Connecting",
               "retrying": "Retrying", "failed": "Failed",
               "blocked": "Blocked"}

# The design's own sizes.
COMPACT_WIDTH = 700        # px: below this the map is the compact layout
HUB_X = 172                # px: the computer's hub, regular
HUB_X_COMPACT = 134        # px: the same, compact
EXIT_INSET = 164           # px: the exit's distance from the right edge
EXIT_INSET_COMPACT = 120   # px: the same, compact
CAPTION_START = 262        # px: the caption's start, past the hub
CAPTION_START_COMPACT = 125
PITCH_MAX = 104            # px: the widest normal row spacing
PITCH_MAX_COMPACT = 67     # px: the same, compact
PITCH_DENSE = 54           # px: the dense layout's fixed row spacing
MIN_ROWS = 4               # rows: the height is divided by four
BEND_FIRST = 48            # px: the first bend's distance from the hub
BEND_FIRST_COMPACT = 20
STAGGER = 30               # px: each row further from the main line bends later
STAGGER_COMPACT = 16
RADIUS_MAX = 32            # px: the widest turn radius
RADIUS_MAX_COMPACT = 16
GAP_NORMAL = 12            # px: the hub's port spacing, regular
GAP_DENSE = 10             # px: the same, dense
HUB_WIDTH = 16             # px: the hub's width
HUB_OVERHANG = 10          # px: the hub reaches this far past each outer port
END_BLOCK_GAP = 20         # px: between the exit ring and that block
END_BLOCK_GAP_COMPACT = 15
END_BLOCK_INSET = 14       # px: from the block's far edge to the widget's edge
END_BLOCK_INSET_COMPACT = 4
END_BLOCK_HEIGHT = 40      # px: the design's own `.stop{min-height:40px}`
CAPTION_BEFORE_MAIN = 21   # px: a caption's height above its line
CAPTION_BEFORE_OTHER = 18  # px: the same for another line
CAPTION_END_CLEARANCE = 24  # px: a caption stops this far before the exit ring
TURN_CLEARANCE = 3          # px: every turn ends this far before the captions
STAGGER_MIN = 6             # px: bends closer than this need a steeper slope
PITCH_MIN = 44              # px: the narrowest row spacing the fan still reads
HIT_HEIGHT = 28            # px: the design's `.route-hit{stroke-width:28}`
HIT_PAST_EXIT = 10         # px: the hit strip reaches this far past the exit
DENSE_LIMIT = 5            # lines: more than this, or more than 3 above or
DENSE_ABOVE_BELOW = 3      # below the main line, and the map goes dense
GUEST_INSET = 36           # px: the guest station's distance back from the hub
GUEST_INSET_COMPACT = 26
# The caption's text size, the design's own, in px.
TEXT_BODY = 13             # px: `.caption`, and every name but the main one

# -- the widget's paint numbers ----------------------------------------------
HUB_CORNER = 8             # px: `.hub`'s rx, 8 px on a 16 px wide hub
HUB_STROKE = 2.5           # px: the hub's own outline
PORT_RADIUS_MAIN = 3.5     # px: the main line's port dot
PORT_RADIUS_OTHER = 2.0    # px: another line's port dot
STROKE_MAIN = 8.0          # px: the main line's stroke
STROKE_OTHER = 4.0         # px: every other line's
STROKE_IDLE = 3.0          # px: the idle 60%-opacity stroke
RING_RADIUS_MAIN = 10.0    # px: the main line's end ring
RING_RADIUS_OTHER = 7.0    # px: another line's end ring
RING_WIDTH_MAIN = 5.0      # px: its outline
RING_WIDTH_OTHER = 3.0     # px: the same
RING_FILL_MAIN = 4.0       # px: the filled centre meaning active
RING_FILL_OTHER = 2.5      # px: the same
DASH_DIRECT = (13.0, 8.0)  # px: direct: 13 px dashes, 8 px gaps
DASH_EXTERNAL = (5.0, 6.0)  # px: external: 5 px dashes, 6 px gaps
DASH_IDLE = (1.0, 9.0)     # px: idle: 1 px dashes, 9 px gaps
DASH_RETRY = (4.0, 7.0)    # px: a line that is retrying its own exit
DASH_CONNECTING = (1.0, 10.0)  # px: a line that is connecting
IDLE_OPACITY = 0.6         # the idle stroke's opacity
FEEDER_WIDTH = 4.0         # px: the guest station's feeder stroke
FEEDER_RADIUS = 20.0       # px: the feeder's elbow radius, regular
FEEDER_RADIUS_COMPACT = 14.0  # px: the same, compact
SOURCE_RADIUS = 7.0        # px: the guest station's circle
SOURCE_WIDTH = 3.0         # px: its stroke
SOURCE_DOT = 2.5           # px: the filled centre when it is on
BREAK_GAP = 48             # px: the gap a broken main line cuts
CROSS = 6                  # px: the red cross's arms, 12 px each way
BAR_HALF = 8               # px: the blocked bar, 16 px tall
FOCUS_WIDTH = 2.0          # px: the focus ring's outline
FOCUS_MARGIN = 2           # px: the focus ring's outline sits this far out
HOVER_OPACITY = 0.08       # the design's `.route-hit:hover{stroke-opacity:.08}`
HOVER_RADIUS = 6           # px: `.stop{border-radius:6px}` on the hover fill
CAPTION_TEXT_MAIN = 17.0   # px: `.stop.main strong`, the main line's name
CAPTION_TEXT_OTHER = 13.0  # px: every other name
CAPTION_SMALL = 11.5       # px: `.stop small`, `.guest small`
CAPTION_PADDING = 4        # px: `.caption{padding-inline:4px}`
CAPTION_RADIUS = 5         # px: `.caption{border-radius:5px}`
STOP_RADIUS = 6            # px: `.stop{border-radius:6px}`
STOP_PADDING = 4           # px: `.stop{padding-inline:4px}`
FLAG_W = 20                # px: flags.FLAG_W, drawn at its own size
FLAG_H = 15                # px: flags.FLAG_H
FLAG_GAP = 6               # px: `.stop strong{gap:6px}`
IMPORT_W = 220             # px: `.import{width:min(220px,38%)}`
IMPORT_H = 38              # px: `--button:38px`, the design's button height
IMPORT_GAP = 22            # px: the button's own distance past the ring
IMPORT_INSET = 16          # px: the least room between a button and the edge
CIRCLE_RADIUS = 8          # px: the first run's open ring
CIRCLE_WIDTH = 3.0         # px: its stroke
# -- the moving dots ----------------------------------------------------------
DOT_SPACING = 44.0         # px: between two dots of one line
DOT_STEP = 4.0             # px: the sampling step of a line's own path
DOT_SLOW = 0.05            # Mbit/s: below this a line does not move at all
DOT_SPEED_SLOW = 24.0      # px per second: under 1 Mbit/s
DOT_SPEED_MID = 48.0       # px per second: 1 Mbit/s up to 10
DOT_SPEED_FAST = 90.0      # px per second: 10 Mbit/s and more
DOT_SIZE = 3               # px: a dot's diameter on an ordinary line
DOT_SIZE_MAIN = 5          # px: the same on the main line
DOT_FRAME_MS = 67          # ms: the animation's own timer, 15 frames a second
DOT_IDLE_MS = 30_000       # ms: the window inactive this long and the timer stops
# The line colours, from theme.py and the settings icon tiles' own hexes.
COLORS: dict[str, str] = {
    "accent": ACCENT,
    "purple": "#bf5af2",
    "warn": WARN,
    "pink": "#ff375f",
    "indigo": "#5e5ce6",
    "teal": "#64d2ff",
    "muted": MUTED,
}
# An empty colour takes the first free of these, in this order. A line of the
# main role takes ACCENT instead, whatever colour is free.
FREE_COLORS = ("purple", "pink", "indigo", "warn")

# -- while a ticket is being dragged (the design's own numbers) --------------
PICK_DIM = 0.32             # a not-allowed line's opacity while picking
PICK_EXTRA = 2.0            # px: the hovered allowed line's extra width

# The three first-run import paths, the design's own order, colour and wording:
# "link" is the app's accent button, the other two are plain ones.
IMPORTS = (("link", "accent", "Paste a link"),
           ("qr", "muted", "Scan a QR code"),
           ("file", "muted", "Open a file (.conf, .ovpn)"))


@dataclass(frozen=True)
class Track:
    """One line's place on the map, in reading direction (left to right)."""

    key: str               # the RouteLine's key, so a click finds its line
    points_y: tuple[float, float]   # y at the hub, then y at the exit
    bend: float            # px: x of the first bend; the main line's is `end`
    radius: float          # px: the turn radius; 0 for a straight line
    caption: QRectF        # the caption's box, on the line
    end: QRectF            # the name and detail's box, past the exit
    hit: QRectF            # the strip a click on the line hits


@dataclass(frozen=True)
class MapLayout:
    """One whole map's geometry. `width`/`height` are the canvas the caller
    gave; every other number is inside it."""

    width: int
    height: int
    x: float               # px: the hub's x, measured from the reading edge
    end: float             # px: the exits' x, measured from the reading edge
    centre: float          # px: y of the main line
    pitch: float           # px: between two exits
    gap: float             # px: between two ports on the hub
    compact: bool          # the narrow layout
    dense: bool            # the many-lines layout
    angle: float           # degrees: the slope between the two turns
    tracks: tuple[Track, ...]
    hub: QRectF            # the computer's hub
    hotspot: QPointF       # the guest station's centre


def _dense(state: MapState) -> bool:
    """More than five lines, or the main line more than three rows from the
    top or the bottom, and the dense layout is the only one that holds them."""
    if len(state.lines) > DENSE_LIMIT:
        return True
    for index, line in enumerate(state.lines):
        if line.role == "main":
            return max(index, len(state.lines) - 1 - index) > DENSE_ABOVE_BELOW
    return False


def _pitch(state: MapState, height: int, dense: bool, compact: bool) -> int:
    """The row spacing the height allows, before the width has its say:
    `min(54, floor((h-24)/8))` px dense and a cap of 104 (67 compact)
    otherwise, never closer than the end labels can stand."""
    if dense:
        pitch = min(PITCH_DENSE, (height - 24) // 8)
    else:
        rows = max(len(state.lines), MIN_ROWS)
        pitch = min(PITCH_MAX_COMPACT if compact else PITCH_MAX,
                    (height - 16) // rows)
    return max(pitch, PITCH_MIN)


def _radius(offset: float, radius_max: float, angle: float) -> float:
    """The turn radius: two arcs may not climb more than the rail does."""
    return min(radius_max, offset,
               offset / (2 * (1 - math.cos(math.radians(angle)))))


def _run(offset: float, radius_max: float, angle: float) -> float:
    """How far right a rail travels between its bend and its last level part:
    two arcs and the slope between them, for a slope of `angle` degrees."""
    radius = _radius(offset, radius_max, angle)
    turn = math.radians(angle)
    slope = offset - 2 * radius * (1 - math.cos(turn))
    return 2 * radius * math.sin(turn) + slope / math.tan(turn)


def _fit(pitch: int, gap: float, depth: int, room: float, stagger: float,
         radius_max: float) -> tuple[int, float, float]:
    """The row spacing, the step between bends and the slope at which every
    rail is level again within `room` px of the first bend, so none runs
    through a caption. The design's own numbers when they fit; otherwise the
    rows close up first, then the bends, and only then the slope steepens."""
    def fits(pitch_: int, stagger_: float, angle: float) -> bool:
        return all((depth - k) * stagger_ + _run(k * (pitch_ - gap), radius_max, angle)
                   <= room for k in range(1, depth + 1))

    for closer in range(pitch, min(pitch, PITCH_MIN) - 1, -1):
        if fits(closer, stagger, 45.0):
            return closer, stagger, 45.0
    closer = min(pitch, PITCH_MIN)
    for step in range(int(stagger), STAGGER_MIN - 1, -1):
        if fits(closer, step, 45.0):
            return closer, float(step), 45.0
    for step in range(STAGGER_MIN, 0, -1):
        for angle in range(50, 90, 5):
            if fits(closer, step, float(angle)):
                return closer, float(step), float(angle)
    return closer, 1.0, 85.0


def needed_height(state: MapState) -> int:
    """The height the map needs to draw *state* at its own pitch.

    Dense: `24 + 54 * (rows + 1)` px, the rows plus the 24 px the design
    keeps for the hub's overhang. Not dense: at least the height at which
    the normal pitch reaches its cap, `4 * 104 + 16 = 432` px, and more when
    there are more rows than that cap allows."""
    rows = len(state.lines)
    if _dense(state):
        # The dense pitch is `min(54, floor((h-24)/8))`, so the height that
        # lets it reach 54 px is `24 + 54 * (rows + 1)`; below that the map
        # would be drawn at a pitch under the floor.
        return 24 + PITCH_DENSE * (rows + 1)
    # Four rows at the cap is the design's own case; more rows than that
    # need more height than the cap allows, and the pitch never goes below it.
    return max(MIN_ROWS, rows) * PITCH_MAX + 16


def _caption_metrics(base: QFont | None = None) -> QFontMetrics:
    """The caption's own font, from the widget's (the Persian window has
    another one). The design's 13 is pixels, not points, so the font is sized
    in pixels and the measured box matches the design's."""
    font = QFont(base) if base is not None else QFont()
    font.setPixelSize(TEXT_BODY)
    return QFontMetrics(font)


def layout(state: MapState, width: int, height: int,
           font: QFont | None = None) -> MapLayout:
    """The whole map's geometry for *state* inside `width` x `height` px.

    Order in, order out: `tracks` is in the same order as `state.lines`, and
    a line's place never changes when its state changes."""
    dense = _dense(state)
    compact = width < COMPACT_WIDTH
    x = float(HUB_X_COMPACT if compact else HUB_X)
    end = float(width - (EXIT_INSET_COMPACT if compact else EXIT_INSET))
    gap = float(GAP_DENSE if dense else GAP_NORMAL)
    main_index = next((i for i, line in enumerate(state.lines)
                       if line.role == "main"), None)
    if main_index is None:
        # A first run has no main line to centre on, so its rows start at
        # the middle of the canvas.
        depth = len(state.lines) // 2
    else:
        above, below = main_index, len(state.lines) - 1 - main_index
        # The design's own bend depth: the larger of the two sides, so the
        # outermost line bends at the first bend distance and none of them
        # bends left of the hub.
        depth = max(above, below)
    first = BEND_FIRST_COMPACT if compact else BEND_FIRST
    room = (CAPTION_START_COMPACT if compact else CAPTION_START) \
        - TURN_CLEARANCE - first
    pitch, stagger, angle = _fit(
        _pitch(state, height, dense, compact), gap, depth, room,
        STAGGER_COMPACT if compact else STAGGER,
        RADIUS_MAX_COMPACT if compact else RADIUS_MAX)
    pitch = float(pitch)
    # The main line stays in the middle and the bundle grows toward whichever
    # side has more lines, so no row leaves the canvas.
    lean = 0 if main_index is None else above - below
    centre = float(round(height / 2 + lean * pitch / 2))
    # The rows are numbered from the main line, so a row's offset is its own
    # place relative to it: the main line is 0 and the others are signed.
    offsets = [index - main_index if main_index is not None else index
               for index in range(len(state.lines))]

    metrics = _caption_metrics(font)
    label_x = x + (CAPTION_START_COMPACT if compact else CAPTION_START)
    end_left = end + (END_BLOCK_GAP_COMPACT if compact else END_BLOCK_GAP)
    end_right = float(width - (END_BLOCK_INSET_COMPACT if compact else END_BLOCK_INSET))

    tracks: list[Track] = []
    for index, line in enumerate(state.lines):
        offset = offsets[index]
        exit_y = centre + offset * pitch
        hub_y = centre + offset * gap
        # The main line is straight. The others turn first the farther out
        # they go, so the bundle keeps its order.
        bend, radius = end, 0.0
        if offset:
            bend = x + first + (depth - abs(offset)) * stagger
            radius = _radius(
                abs(exit_y - hub_y),
                float(RADIUS_MAX_COMPACT if compact else RADIUS_MAX), angle)
        caption = _caption_rect(label_x, exit_y, line.caption, metrics,
                                offset == 0, end)
        tracks.append(Track(
            key=line.key,
            points_y=(hub_y, exit_y),
            bend=bend,
            radius=radius,
            caption=caption,
            # The design's block is 40 px; where the rows are closer than
            # that -- a narrow canvas with many lines -- it is as tall as the
            # row, so two labels never land on each other.
            end=QRectF(end_left, exit_y - min(END_BLOCK_HEIGHT, pitch) / 2,
                       end_right - end_left, min(END_BLOCK_HEIGHT, pitch)),
            hit=QRectF(label_x, exit_y - HIT_HEIGHT / 2,
                       end + HIT_PAST_EXIT - label_x, HIT_HEIGHT),
        ))

    # The hub spans every port plus an overhang past each outer one:
    # `hub(depth*gap, (depth-1)*gap)`.
    top = min(t.points_y[0] for t in tracks) if tracks else centre
    bottom = max(t.points_y[0] for t in tracks) if tracks else centre
    hub = QRectF(x - HUB_WIDTH / 2, top - HUB_OVERHANG,
                 HUB_WIDTH, bottom - top + 2 * HUB_OVERHANG)
    # The guest station sits one pitch below the main line, or two in the
    # dense layout, and this far back from the hub on the source side.
    guest_x = x - (GUEST_INSET_COMPACT if compact else GUEST_INSET)
    guest_y = centre + (pitch * 2 if dense else pitch)
    return MapLayout(width=int(width), height=int(height), x=x, end=end,
                     centre=centre, pitch=pitch, gap=gap, compact=compact,
                     dense=dense, angle=angle, tracks=tuple(tracks), hub=hub,
                     hotspot=QPointF(guest_x, guest_y))


def stop_rows(speed: str, detail: str, metrics: QFontMetrics, width: float,
              tall: bool) -> list[str]:
    """The small rows under an end's name: speed and detail on one, or the
    detail above the speed when one row would cut it off. O(text)."""
    joined = " · ".join(filter(None, (speed, detail)))
    if tall and speed and detail and metrics.horizontalAdvance(joined) > width:
        return [detail, speed]
    return [joined] if joined else []


def _caption_rect(label_x: float, exit_y: float, text: str,
                  metrics: QFontMetrics, main: bool, end: float) -> QRectF:
    """The caption's box: it starts at `label_x`, is as wide as its text and
    stops `CAPTION_END_CLEARANCE` px before the exit ring, and the design
    centres it on the y `CAPTION_BEFORE_MAIN`/`CAPTION_BEFORE_OTHER` px above
    the line."""
    above = CAPTION_BEFORE_MAIN if main else CAPTION_BEFORE_OTHER
    text_width = metrics.horizontalAdvance(text) + 1
    room = max((end - CAPTION_END_CLEARANCE) - label_x, 0.0)
    width = min(text_width, room)
    height = metrics.height()
    return QRectF(label_x, exit_y - above - height / 2, width, height)


def track_path(layout_map: MapLayout, track: Track) -> QPainterPath:
    """The line's own path, in reading direction: level out of the hub, an arc
    onto the slope, an arc back, and level to the exit."""
    hub_y, exit_y = track.points_y
    path = QPainterPath(QPointF(layout_map.x, hub_y))
    if track.radius <= 0.0:
        path.lineTo(layout_map.end, exit_y)
        return path

    side = 1 if exit_y > hub_y else -1
    radius, angle = track.radius, layout_map.angle
    level = track.bend + _run(abs(exit_y - hub_y), radius, angle)
    # Qt's angles: 0 at three o'clock, counter-clockwise. A rail going down
    # leaves the top of its first circle (90) and lands on the bottom of its
    # second (270); one going up is the mirror of that. arcTo draws the slope
    # itself, as the line from one arc to the next.
    path.lineTo(track.bend, hub_y)
    path.arcTo(_arc_box(QPointF(track.bend, hub_y + side * radius), radius),
               side * 90.0, -side * angle)
    path.arcTo(_arc_box(QPointF(level, exit_y - side * radius), radius),
               -side * 90.0 - side * angle, side * angle)
    path.lineTo(layout_map.end, exit_y)
    return path


def _arc_box(centre: QPointF, radius: float) -> QRectF:
    return QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)


@dataclass(frozen=True)
class Step:
    """One place on a line's own path. `at` is the distance along the path in
    px, from the hub; the dots ride between two of these and are placed
    between them, so they move smoothly and not in steps."""

    at: float
    x: float
    y: float


def sample_path(path: QPainterPath, step: float = DOT_STEP) -> tuple[Step, ...]:
    """The path walked into equal steps of *step* px: a table a frame only
    reads, so no frame ever asks a QPainterPath where a point is. Every step
    is at least *step/2* px after the one before, so no two of them ever land
    on the same place."""
    length = path.length()
    if length <= 0.0:
        return ()
    count = max(1, int(math.ceil(length / step)))
    out: list[Step] = []
    previous = -math.inf
    for index in range(count + 1):
        at = min(index * step, length)
        if at - previous < step / 2:
            continue
        point = path.pointAtPercent(at / length)
        out.append(Step(at=at, x=point.x(), y=point.y()))
        previous = at
    return tuple(out)


def dot_points(steps: tuple[Step, ...], travelled: float,
               rtl: bool, width: float) -> list[QPointF]:
    """Where one frame's dots sit on one line: every `DOT_SPACING` px from the
    first one at `travelled mod DOT_SPACING` along the path toward the exit,
    each placed between the two table steps that hold it. `travelled` is the
    whole distance the line has moved, so a late frame lands where the clock
    says and never jumps. A frame only reads the table and interpolates."""
    if not steps or len(steps) < 2:
        return []
    every = max(1, int(DOT_SPACING / DOT_STEP))
    offset = travelled % DOT_SPACING
    index = int(offset / DOT_STEP)
    part = offset / DOT_STEP - index
    out: list[QPointF] = []
    while index < len(steps) - 1:
        first, second = steps[index], steps[index + 1]
        x = first.x + (second.x - first.x) * part
        y = first.y + (second.y - first.y) * part
        out.append(QPointF(width - x if rtl else x, y))
        index += every
    return out


def dot_speed(rate: float | None) -> float:
    """The px per second a line of *rate* Mbit/s moves its dots at: 24 under
    1, 48 from 1 to under 10 and 90 from 10. Under `DOT_SLOW` Mbit/s the line
    does not move at all, and one Xray does not carry shows nothing."""
    if rate is None or rate < DOT_SLOW:
        return 0.0
    if rate < 1.0:
        return DOT_SPEED_SLOW
    if rate < 10.0:
        return DOT_SPEED_MID
    return DOT_SPEED_FAST


def reduced_motion() -> bool:
    """Whether the system asks for less motion: Qt's own accessibility
    hint where it has one, and False wherever it gives no answer."""
    app = QGuiApplication.instance()
    # Qt before 6.12 has no such preference, and before 6.10 no such hints.
    preference = getattr(Qt, "MotionPreference", None)
    accessibility = getattr(app.styleHints(), "accessibility", None) if app else None
    if preference is None or accessibility is None:
        return False
    return getattr(accessibility(), "motionPreference", None) == preference.ReducedMotion


def _import_circle(map_layout: MapLayout) -> float:
    """The import ring's x, in reading direction: `round(w * .55)`, the
    design's own `dest`."""
    return float(round(map_layout.width * 0.55))


def _int_rect(box: QRectF) -> QRect:
    """A box as Qt's geometry wants it: integer pixels, and never empty."""
    return QRect(int(box.left()), int(box.top()),
                 max(1, int(round(box.width()))), max(1, int(round(box.height()))))


# -- the widget ---------------------------------------------------------------
class RouteMap(QWidget):
    """The Routes map: every line from this computer to one exit.

    `set_state(MapState)` fills it; the geometry comes from `layout()` above,
    the style from the design. RTL mirrors the coordinates with `width - x`,
    never the glyphs or the flags.
    """

    lineActivated = Signal(str)     # the key of the line that was opened
    hotspotActivated = Signal()     # the guest station was opened
    importRequested = Signal(str)   # "link" | "qr" | "file" on first run

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = MapState(phase="off", lines=())
        # A first run has no lines of its own, so its three prospective rows
        # come from here and are drawn on the map's own geometry: the middle
        # one straight, the other two fanned out around it.
        self._first_run_state = MapState(
            phase="first_run",
            lines=tuple(RouteLine(key=key,
                                  role="main" if index == 1 else "lane",
                                  name=label, caption=label, color=color)
                        for index, (key, color, label) in enumerate(IMPORTS)))
        self._layout: MapLayout | None = None
        self._selected: str | None = None
        self._focus_key: str | None = None
        self._imports: list[QPushButton] = []
        self._buttons: dict[str, QPushButton] = {}
        self._hover_key: str | None = None
        # While a ticket is being dragged: {line key: "" allowed, else why},
        # the hovered allowed line, and None when nothing is being dragged.
        self._pick: dict[str, str] | None = None
        self._pick_hover: str | None = None
        # key -> Mbit/s of that line, or None when Xray does not carry it.
        # The map never reads a counter of its own: the window hands it the
        # reading it already has.
        self._rates: dict[str, float | None] = {}
        # key -> that line's path sampled into equal steps. Rebuilt with the
        # layout, never in a frame: a frame only reads this table.
        self._steps: dict[str, tuple[Step, ...]] = {}
        # key -> px each of its dots has travelled toward the exit, from one
        # monotonic clock: a late frame lands where the clock says.
        self._travelled: dict[str, float] = {}
        # The keys whose dots move now, and the strip each of them can be on.
        # Both are worked out once per state or rate change, never per frame.
        self._moving_keys: list[str] = []
        self._dot_box = QRect()
        self._at: float | None = None
        self._idle_at: float | None = None
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.CoarseTimer)
        self._timer.setInterval(DOT_FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    # -- the state ---------------------------------------------------------
    def _styled(self) -> str:
        """The import buttons' own box, the design's `.import`: the theme's
        own button colours and its 7 px corners, the accent fill for the
        link one and a plain box for the other two. Set on each button so
        the map owns its three buttons and nothing else in the app changes.
        """
        return (
            "QPushButton{background:#3a3a3d;border:1px solid #48484c;"
            "border-radius:7px;padding:0 14px;color:" + TEXT + ";}"
            "QPushButton:hover{background:#444448;}"
            "QPushButton:pressed{background:#303033;}"
            "QPushButton[primary=\"true\"]{background:" + ACCENT + ";"
            "border:1px solid transparent;padding:0 16px;color:white;"
            "font-weight:600;}"
            "QPushButton[primary=\"true\"]:hover{background:#2b95ff;}"
            "QPushButton[primary=\"true\"]:pressed{background:#0070e0;}"
        )

    def set_state(self, state: MapState) -> None:
        """Take a new state and keep the same lines where they were."""
        self._state = state
        self.setMinimumHeight(needed_height(self._geometry_state()))
        focused = self.focusWidget()
        if self._focus_key and self._focus_key not in {line.key
                                                       for line in state.lines}:
            self._focus_key = None
        if self._selected and self._selected not in {line.key
                                                     for line in state.lines}:
            self._selected = None
        self._relayout()
        self._sync_buttons()
        self._sync_imports()
        self._sync_announce()
        self._sync_moving()
        # Keep the real focus on the same line when it still exists.
        if isinstance(focused, QPushButton) and focused in self._buttons.values():
            focused.setFocus()
        elif self._focus_key:
            button = self._buttons.get(self._focus_key)
            if button is not None:
                button.setFocus()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt convention
        """Place the buttons once the widget has its real size."""
        super().showEvent(event)
        if self._state.lines or self._state.phase == "first_run":
            self._relayout()
            if self._state.phase == "first_run":
                self._sync_imports()
            else:
                self._sync_buttons()
                self._sync_announce()
        self._sync_timer()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt convention
        """Nothing on screen to animate: the timer stops with the widget."""
        super().hideEvent(event)
        self._timer.stop()

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt convention
        """Minimised, restored, a new font or a new style: the geometry is
        re-read and the dots start or stop with what the system asks."""
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange) \
                and self._layout is not None:
            self._relayout()
            self.update()
        if event.type() == QEvent.WindowStateChange:
            self._sync_timer()

    def event(self, event) -> bool:
        """Whether anyone looks at the window. Qt sends these two here and
        never to changeEvent()."""
        if event.type() in (QEvent.WindowActivate, QEvent.WindowDeactivate):
            self._idle_at = (None if event.type() == QEvent.WindowActivate
                             else time.monotonic())
            self._sync_timer()
        return super().event(event)

    def set_rates(self, rates: dict[str, float | None]) -> None:
        """Take one line's speed per key and repaint. Nothing is relaid out:
        a speed never moves a line, and `routes_state.line_rates()` already
        decided which key carries which outbound's number. `set_rates({})`
        takes every number and every dot off the map again."""
        self._rates = dict(rates)
        for key in [key for key in self._travelled if not dot_speed(self._rates.get(key))]:
            self._travelled.pop(key, None)
        self._sync_moving()
        self._sync_announce()
        self._sync_timer()
        self.update()

    # -- the moving dots ----------------------------------------------------
    @property
    def lines(self) -> tuple[RouteLine, ...]:
        """The lines the map draws now, in drawing order."""
        return self._state.lines

    def _moving(self) -> list[str]:
        """The keys whose dots move: worked out by `_sync_moving()`, once per
        state or rate change and never in a frame."""
        return self._moving_keys

    def _speed_text(self, key: str) -> str:
        """The line's speed in words, "" while nothing worth a number moves."""
        rate = self._rates.get(key)
        return ltr(f"{rate:.1f} Mbit/s") if dot_speed(rate) else ""

    def _sync_moving(self) -> None:
        """Which lines' dots move, and the strip that holds them all. Once per
        reading or layout, so that a frame only moves dots. The Blocked line
        never moves: its bytes end there."""
        blocked = {line.key for line in self._state.lines if line.role == "block"}
        self._moving_keys = [] if reduced_motion() else [
            key for key, rate in self._rates.items()
            if dot_speed(rate) and key not in blocked and self._steps.get(key)]
        steps = [step for key in self._moving_keys for step in self._steps[key]]
        self._dot_box = QRect()
        if steps and self._layout is not None:
            left, right = min(s.x for s in steps), max(s.x for s in steps)
            top, bottom = min(s.y for s in steps), max(s.y for s in steps)
            if self.layoutDirection() == Qt.RightToLeft:
                left, right = self._layout.width - right, self._layout.width - left
            self._dot_box = QRect(int(left), int(top), int(right - left) + 1,
                                  int(bottom - top) + 1).adjusted(
                -DOT_SIZE_MAIN, -DOT_SIZE_MAIN, DOT_SIZE_MAIN, DOT_SIZE_MAIN)

    def _sync_timer(self) -> None:
        """One timer for the whole map, running only while a line moves, the
        widget is on screen and the system does not ask for less motion. It
        stops itself when none of that holds."""
        unseen = (self._idle_at is not None
                  and time.monotonic() - self._idle_at > DOT_IDLE_MS / 1000)
        if (self._moving_keys and self.isVisible() and not unseen
                and not self.window().isMinimized()):
            if not self._timer.isActive():
                self._at = time.monotonic()
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def _tick(self) -> None:
        """One frame: every moving line advances by its own speed over the
        time since the last frame, from one monotonic clock, and the map
        repaints. A frame that comes late moves the dots the whole way, so
        nothing ever jumps. A window that has been inactive for over
        `DOT_IDLE_MS` stops the timer: nobody is looking at it."""
        now = time.monotonic()
        elapsed = 0.0 if self._at is None else max(0.0, now - self._at)
        self._at = now
        if not self._moving_keys:
            self._timer.stop()
            return
        for key in self._moving_keys:
            self._travelled[key] = self._travelled.get(key, 0.0) \
                + dot_speed(self._rates.get(key)) * elapsed
        if self._idle_at is not None and now - self._idle_at > DOT_IDLE_MS / 1000:
            self._timer.stop()
            return
        self.update(self._dot_box)

    def _sync_announce(self) -> None:
        """A line's accessible name carries its speed and nothing of another
        line's, and only what changed is set: a screen reader reads the
        change once, never every reading of the counter."""
        for track in (self._layout.tracks if self._layout else ()):
            button = self._buttons.get(track.key)
            if button is None:
                continue
            line = self._line(track.key)
            name = " ".join(filter(None, (self._accessible_name(line),
                                          self._speed_text(track.key))))
            if button.accessibleName() != name:
                button.setAccessibleName(name)

    def set_selected(self, key: str | None) -> None:
        self._selected = key
        self.update()

    def selected(self) -> str | None:
        return self._selected

    def focus_line(self, key: str) -> None:
        """Remember the line with *key* as focused, when there is one, and
        give its button the real focus so the ring shows on it."""
        for line in self._state.lines:
            if line.key == key:
                self._focus_key = key
                button = self._buttons.get(key)
                if button is not None:
                    button.setFocus()
                self.update()
                return
        self._focus_key = None
        if self.focusWidget() in self._buttons.values():
            self.clearFocus()
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(700, self.minimumHeight())

    # -- while a ticket is being dragged ------------------------------------
    def line_at(self, pos: QPointF) -> str | None:
        """The key of the line under *pos* in this widget's own coordinates,
        or None: the same union of the hit strip, the caption and the end box
        a flat line button covers, and the hotspot station. A line under the
        cursor wins over one beside it, so overlapping strips answer the one
        whose exit is closest."""
        map_layout = self._layout
        if map_layout is None:
            return None
        rtl = self.layoutDirection() == Qt.RightToLeft
        best: tuple[float, str] | None = None
        for track in map_layout.tracks:
            if self._rect(map_layout, track.hit, rtl).contains(pos):
                # The exit's y is the row's own: closest wins.
                distance = abs(track.points_y[1] - pos.y())
                if best is None or distance < best[0]:
                    best = (distance, track.key)
        if best is not None:
            return best[1]
        if self._state.lines:
            guest = map_layout.hotspot
            box = QRectF(guest.x() - SOURCE_RADIUS, guest.y() - SOURCE_RADIUS,
                         2 * SOURCE_RADIUS, 2 * SOURCE_RADIUS)
            if self._rect(map_layout, box, rtl).contains(pos):
                return "__hotspot"
        return None

    def target_point(self, key: str) -> QPointF | None:
        """Where the wire ends on the line *key*: the exit ring's own point,
        in this widget's coordinates, mirrored with the map."""
        map_layout = self._layout
        track = next((t for t in map_layout.tracks if t.key == key), None) \
            if map_layout is not None else None
        if track is None:
            return None
        rtl = self.layoutDirection() == Qt.RightToLeft
        x = self._mx(map_layout, map_layout.end, rtl)
        return QPointF(x, track.points_y[1])

    def set_pick(self, eligible: dict[str, str] | None) -> None:
        """While a ticket is being dragged: *eligible* maps every line's key
        to "" when the ticket may go there, else to the reason it may not.
        None ends the pick and every line paints as it always does."""
        self._pick = dict(eligible) if eligible else None
        self._pick_hover = None
        self.update()

    def set_pick_hover(self, key: str | None) -> None:
        """The allowed line under the pointer, drawn thicker."""
        if key != self._pick_hover:
            self._pick_hover = key
            self.update()

    # -- the geometry ------------------------------------------------------
    def _geometry_state(self) -> MapState:
        """The state the geometry is built from: the three prospective rows
        of a first run, which the state's own lines may fill or leave empty,
        and whatever the state holds in any other phase."""
        if self._state.phase != "first_run":
            return self._state
        # A caller may hand a first run its own lines; the widget draws them
        # wherever they sit, and otherwise lays out its own three rows.
        return self._state if self._state.lines else self._first_run_state

    def _relayout(self) -> None:
        width = max(self.width(), 1)
        height = max(self.height(), 1)
        self._layout = layout(self._geometry_state(), width, height, self.font())
        if self._state.phase == "first_run":
            # Its lines stop at the ring, and the buttons take the rest.
            self._layout = replace(self._layout, end=_import_circle(self._layout))
        self._sample_steps()

    def _sample_steps(self) -> None:
        """Every line's path into its table of equal steps. This is the only
        place a QPainterPath is ever walked: a frame only reads the table."""
        map_layout = self._layout
        self._steps = {}
        if map_layout is None:
            return
        for track in map_layout.tracks:
            self._steps[track.key] = sample_path(track_path(map_layout, track))
        self._sync_moving()
        self._sync_timer()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().resizeEvent(event)
        if self._state.lines or self._state.phase == "first_run":
            self._relayout()
            if self._state.phase == "first_run":
                self._sync_imports()
            else:
                self._sync_buttons()
                self._sync_announce()

    # -- the line buttons ----------------------------------------------------
    def _line(self, key: str) -> RouteLine:
        return next(line for line in self._state.lines if line.key == key)

    def _accessible_name(self, line: RouteLine) -> str:
        """`line.full` when the state carries one, and otherwise the name,
        the caption and the state -- the design's own accessible name."""
        if line.full:
            return line.full
        return " ".join(filter(None, (line.name, line.caption,
                                      tr(STATE_WORDS.get(line.state,
                                                            line.state)))))

    def _tooltip(self, line: RouteLine) -> str:
        return line.full if line.full else line.name

    def _sync_buttons(self) -> None:
        """One flat button per line, over its end rectangle, plus one over
        the hotspot station. A button whose line is gone is destroyed, so no
        old button is ever left behind; the tab order is the line order.
        Each button's accessible name is the line's own plus its speed, so a
        screen reader reads the number with the line it belongs to."""
        map_layout = self._layout
        if self._state.phase == "first_run" or map_layout is None:
            for button in self._buttons.values():
                button.setParent(None)
                button.deleteLater()
            self._buttons = {}
            return
        rtl = self.layoutDirection() == Qt.RightToLeft
        for track in map_layout.tracks:
            line = self._line(track.key)
            # One button per line, covering the end box and the 28 px strip
            # down to the caption's row: a click on the line, its caption or
            # its exit all land on it, and one Tab reaches it.
            box = self._rect(map_layout, track.hit, rtl).united(
                self._rect(map_layout, track.caption, rtl))
            button = self._buttons.get(track.key)
            if button is None:
                button = self._line_button(track.key)
                self._buttons[track.key] = button
            # The design's own strip reaches 10 px past the exit ring, and
            # the end box reaches the exit ring, so the button covers the
            # whole of both: a click past the ring still lands on it.
            end_box = self._rect(map_layout, track.end, rtl)
            box = box.united(end_box)
            button.setGeometry(_int_rect(box))
            button.setToolTip(self._tooltip(line))
            button.setCursor(Qt.PointingHandCursor)
        self._sync_announce()
        for key in [key for key in self._buttons
                    if key != "__hotspot" and key not in
                    {track.key for track in map_layout.tracks}]:
            button = self._buttons.pop(key)
            button.setParent(None)
            button.deleteLater()
        if self._state.lines:
            # The station is a button too, whenever there are lines: the
            # design gives every line its own tab stop, and the station is
            # the ninth route's own place.
            self._sync_hotspot_button(map_layout, rtl)
        else:
            button = self._buttons.pop("__hotspot", None)
            if button is not None:
                button.setParent(None)
                button.deleteLater()

    def _line_button(self, key: str) -> QPushButton:
        """A flat, empty button over the line's hit strip: it paints nothing
        of its own, and the map paints the hover, the selection and the focus
        ring under it. Enter and Space both open it, so the button takes
        both keys itself."""
        button = QPushButton(self)
        button.setProperty("lineKey", key)
        button.setFlat(True)
        button.setFocusPolicy(Qt.TabFocus)
        button.setStyleSheet("QPushButton{background:transparent;border:none;"
                             "outline:none;}")
        button.clicked.connect(lambda _checked=False, which=key:
                               self.lineActivated.emit(which))
        return button

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        """Enter and Space open the focused line: a flat button swallows
        Space on its own, so both keys are answered here as well."""
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            focused = self.focusWidget()
            if isinstance(focused, QPushButton) and \
                    focused.property("lineKey") in self._buttons:
                focused.click()
                return
        super().keyPressEvent(event)

    def _sync_hotspot_button(self, map_layout: MapLayout, rtl: bool) -> None:
        """The station's own button: a box around the guest circle, so a tab
        reaches it and a click emits `hotspotActivated()`."""
        guest = map_layout.hotspot
        box = QRectF(guest.x() - SOURCE_RADIUS, guest.y() - SOURCE_RADIUS,
                     2 * SOURCE_RADIUS, 2 * SOURCE_RADIUS)
        button = self._buttons.get("__hotspot")
        if button is None:
            button = QPushButton(self)
            button.setProperty("lineKey", "__hotspot")
            button.setFlat(True)
            button.setFocusPolicy(Qt.TabFocus)
            button.setStyleSheet("QPushButton{background:transparent;"
                                 "border:none;outline:none;}")
            button.clicked.connect(self.hotspotActivated.emit)
            self._buttons["__hotspot"] = button
        button.setGeometry(_int_rect(self._rect(map_layout, box, rtl)))
        button.setAccessibleName(tr("Hotspot station"))
        detail = self._state.hotspot_detail or tr("Off")
        button.setToolTip(" ".join((tr("Hotspot"), detail)))
        button.setCursor(Qt.PointingHandCursor)

    def _hover_hit(self, pos: QPointF) -> str | None:
        """The key under *pos*: a line's end box or its 28 px strip, or the
        hotspot station. The buttons themselves answer for their own area."""
        map_layout = self._layout
        if map_layout is None:
            return None
        rtl = self.layoutDirection() == Qt.RightToLeft
        for track in map_layout.tracks:
            if self._rect(map_layout, track.hit, rtl).contains(pos):
                return track.key
        if self._state.hotspot_on or self._state.lines:
            guest = map_layout.hotspot
            box = QRectF(guest.x() - SOURCE_RADIUS, guest.y() - SOURCE_RADIUS,
                         2 * SOURCE_RADIUS, 2 * SOURCE_RADIUS)
            if self._rect(map_layout, box, rtl).contains(pos):
                return "__hotspot"
        return None

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().leaveEvent(event)
        if self._hover_key is not None:
            self._hover_key = None
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().mouseMoveEvent(event)
        key = self._hover_hit(event.position())
        if key != self._hover_key:
            self._hover_key = key
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt convention
        super().mousePressEvent(event)
        key = self._hover_hit(event.position())
        if key == "__hotspot":
            self.hotspotActivated.emit()
        elif key is not None:
            self.lineActivated.emit(key)

    # -- the first run's import buttons ------------------------------------
    def _sync_imports(self) -> None:
        """The three flat buttons of a first run, or none of them. Each sits
        on its own import line's row, 220 px wide or what is left of the row,
        its reading edge `IMPORT_GAP` px past that line's ring: to the ring's
        right in LTR, to its left in RTL, and vertically centred on it."""
        map_layout = self._layout
        if self._state.phase != "first_run" or map_layout is None:
            for button in self._imports:
                button.setParent(None)
                button.deleteLater()
            self._imports = []
            # Not a first run any more: the line buttons take over.
            self._sync_buttons()
            return
        rtl = self.layoutDirection() == Qt.RightToLeft
        ring = _import_circle(map_layout)
        width = min(IMPORT_W,
                    max(0, map_layout.width - IMPORT_INSET - IMPORT_GAP - int(ring)))
        tracks = map_layout.tracks
        for index, (key, _color, label) in enumerate(IMPORTS):
            if index >= len(tracks):
                continue
            y = tracks[index].points_y[1]
            # The ring's own x, mirrored, is the button's inner edge.
            inner = self._mx(map_layout, ring + IMPORT_GAP, rtl)
            left = inner if not rtl else inner - width
            button = self._import_button(key, label)
            button.setGeometry(int(left), int(y - IMPORT_H / 2), width, IMPORT_H)
            button.show()

    def _import_button(self, key: str, label_key: str) -> QPushButton:
        """One import button, made once and kept: the design's own button,
        the link one the app's accent button and the other two plain ones."""
        for button in self._imports:
            if button.property("importKey") == key:
                return button
        # Each label is a literal of its own, so the i18n coverage test sees
        # every one of them used.
        button = QPushButton(tr(label_key), self)
        button.setProperty("importKey", key)
        button.setProperty("primary", key == IMPORTS[0][0])
        button.setStyleSheet(self._styled())
        button.setFocusPolicy(Qt.StrongFocus)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, which=key:
                               self.importRequested.emit(which))
        self._imports.append(button)
        return button

    # -- painting ----------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt convention
        if self._layout is None or self._layout.width != self.width() \
                or self._layout.height != self.height():
            self._relayout()
        map_layout = self._layout
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Each text runs in its own direction; the boxes are already mirrored.
        painter.setLayoutDirection(Qt.LayoutDirectionAuto)
        rtl = self.layoutDirection() == Qt.RightToLeft
        self._paint_map(painter, map_layout, rtl)
        painter.end()

    def _paint_map(self, painter: QPainter, map_layout: MapLayout,
                   rtl: bool) -> None:
        state = self._state
        if state.phase == "first_run":
            self._paint_first_run(painter, map_layout, rtl)
            return
        # One painter path per track, in reading direction, then mirrored.
        self._paint_tracks(painter, map_layout, rtl)
        self._paint_hotspot(painter, map_layout, rtl)
        self._paint_hub(painter, map_layout, rtl)
        self._paint_ports(painter, map_layout, rtl)
        self._paint_labels(painter, map_layout, rtl)

    # -- reading-edge helpers ----------------------------------------------
    def _mx(self, map_layout: MapLayout, x: float, rtl: bool) -> float:
        return map_layout.width - x if rtl else x

    def _colour(self, line: RouteLine, free: list[str]) -> QColor:
        """The line's colour. A line of the main role is ACCENT whatever
        colour is free or named; any other line with no colour named takes
        the first free of the palette's, and then MUTED."""
        name = "accent" if line.role == "main" else line.color \
            or (free.pop(0) if free else "muted")
        return QColor(COLORS.get(name, COLORS["muted"]))

    def _rect(self, map_layout: MapLayout, box: QRectF, rtl: bool) -> QRectF:
        """The box mirrored with the map: its reading edge stays the same
        distance from the reading edge it had."""
        if not rtl:
            return box
        left = map_layout.width - box.right()
        return QRectF(left, box.top(), box.width(), box.height())

    # -- the parts ---------------------------------------------------------
    def _paint_first_run(self, painter: QPainter, map_layout: MapLayout,
                         rtl: bool) -> None:
        """The three prospective import lines, on the map's own geometry and
        painted like an idle one -- the idle dots at full opacity, the first
        in ACCENT and the other two in MUTED -- each ending in an open ring.
        The buttons over them are real children, `_sync_imports()`."""
        for key, color in self._first_run_colours():
            track = next(t for t in map_layout.tracks if t.key == key)
            pen = QPen(QColor(COLORS[color]), STROKE_IDLE)
            _dash(pen, DASH_IDLE)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(
                _mirror(track_path(map_layout, track), map_layout.width, rtl))
            # An open ring at the end, in the same colour: no centre fill,
            # because the line is only prospective.
            x = self._mx(map_layout, map_layout.end, rtl)
            y = track.points_y[1]
            painter.setPen(QPen(QColor(COLORS[color]), CIRCLE_WIDTH))
            painter.setBrush(QBrush(QColor(theme.BG)))
            painter.drawEllipse(QPointF(x, y), CIRCLE_RADIUS, CIRCLE_RADIUS)
        # The hub spans the three ports, and each port its own colour.
        self._paint_hub(painter, map_layout, rtl)
        for key, color in self._first_run_colours():
            track = next(t for t in map_layout.tracks if t.key == key)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(COLORS[color]))
            x = self._mx(map_layout, map_layout.x, rtl)
            painter.drawEllipse(QPointF(x, track.points_y[0]),
                                PORT_RADIUS_OTHER, PORT_RADIUS_OTHER)
        self._paint_origin(painter, map_layout, map_layout.centre, rtl)

    def _first_run_colours(self) -> list[tuple[str, str]]:
        """Each drawn row's own (key, colour name): the design's own colour
        for one of the three import keys, and the colour the map gives any
        other line for the rest."""
        named = {key: color for key, color, _label in IMPORTS}
        free = [name for name in FREE_COLORS if name not in named.values()]
        out = []
        for track in self._layout.tracks if self._layout else ():
            key = track.key
            if key in named:
                out.append((key, named[key]))
                continue
            line = next(other for other in self._geometry_state().lines
                        if other.key == key)
            color = "accent" if line.role == "main" else line.color \
                or (free.pop(0) if free else "muted")
            out.append((key, color))
        return out

    def _paint_tracks(self, painter: QPainter, map_layout: MapLayout,
                      rtl: bool) -> None:
        state = self._state
        used = {line.color for line in state.lines if line.color}
        free = [name for name in FREE_COLORS if name not in used]
        for track in map_layout.tracks:
            line = next(line for line in state.lines if line.key == track.key)
            color = self._colour(line, free)
            primary = line.role == "main"
            broken = state.phase == "broken" and primary
            connecting = state.phase == "connecting" and primary
            idle = line.state == "off"
            if track.key == self._hover_key:
                # The design's `.route-hit:hover{stroke:var(--text);
                # stroke-opacity:.08}`: the 28 px strip under the cursor.
                strip = self._rect(map_layout, track.hit, rtl)
                highlight = QColor(TEXT)
                highlight.setAlphaF(HOVER_OPACITY)
                painter.setPen(Qt.NoPen)
                painter.setBrush(highlight)
                painter.drawRoundedRect(strip, HOVER_RADIUS, HOVER_RADIUS)
            path = track_path(map_layout, track)
            mirrored = _mirror(path, map_layout.width, rtl)
            # While a ticket is being dragged the not-allowed lines go to 32
            # % and the hovered allowed one gains 2 px (the design's own).
            dimmed = self._pick is not None and \
                self._pick.get(track.key, "") != ""
            hovered_pick = self._pick_hover == track.key
            if dimmed:
                painter.setOpacity(PICK_DIM)
            if idle:
                painter.setOpacity(IDLE_OPACITY)
                pen = QPen(color, STROKE_IDLE)
                _dash(pen, DASH_IDLE)
            elif primary and connecting:
                painter.setOpacity(IDLE_OPACITY)
                pen = QPen(color, STROKE_OTHER)
                _dash(pen, DASH_CONNECTING)
            elif primary:
                pen = QPen(color, STROKE_MAIN)
            else:
                pen = QPen(color, STROKE_OTHER)
            if hovered_pick and not dimmed:
                pen.setWidth(pen.widthF() + PICK_EXTRA)
            if line.role == "direct" and not idle:
                _dash(pen, DASH_DIRECT)
            elif line.role == "external" and not idle:
                _dash(pen, DASH_EXTERNAL)
            # A line's own connecting or retrying dashes stay whatever the
            # map's phase is: those are states of the line, not of the map.
            if line.state == "retrying":
                _dash(pen, DASH_RETRY)
            elif line.state == "connecting":
                _dash(pen, DASH_CONNECTING)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            if broken:
                mid = (map_layout.x + map_layout.end) / 2
                y = track.points_y[1]
                left = self._mx(map_layout, mid - BREAK_GAP / 2, rtl)
                right = self._mx(map_layout, mid + BREAK_GAP / 2, rtl)
                hub_x = self._mx(map_layout, map_layout.x, rtl)
                exit_x = self._mx(map_layout, map_layout.end, rtl)
                painter.drawLine(QPointF(hub_x, y), QPointF(left, y))
                painter.drawLine(QPointF(right, y), QPointF(exit_x, y))
                x = self._mx(map_layout, mid, rtl)
                painter.setPen(QPen(QColor(ERR), 3))
                painter.drawLine(QPointF(x - CROSS, y - CROSS),
                                 QPointF(x + CROSS, y + CROSS))
                painter.drawLine(QPointF(x + CROSS, y - CROSS),
                                 QPointF(x - CROSS, y + CROSS))
            else:
                painter.drawPath(mirrored)
                if primary and not connecting and track.key not in self._moving_keys:
                    # Two directional cuts near the exit, in the background
                    # colour, as the design draws them: two chevrons. A line
                    # whose own dots move does not also carry these two: the
                    # moving dots say the same thing and the two together
                    # would cut the line twice.
                    y = track.points_y[1]
                    painter.setPen(QPen(QColor(theme.BG), 2))
                    for start in (map_layout.end - 48, map_layout.end - 41):
                        painter.drawPolyline(QPolygonF([
                            QPointF(self._mx(map_layout, start, rtl), y - 4),
                            QPointF(self._mx(map_layout, start + 4, rtl), y),
                            QPointF(self._mx(map_layout, start, rtl), y + 4)]))
            if idle:
                painter.setOpacity(1.0)
            if dimmed:
                painter.setOpacity(1.0)
            self._paint_dots(painter, map_layout, track, line, rtl)
            if track.key == self._selected:
                # The design's own `.stop.selected` box, behind the name.
                box = self._rect(map_layout, track.end, rtl)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(theme.LINE))
                painter.drawRoundedRect(box, HOVER_RADIUS, HOVER_RADIUS)
            if hovered_pick and not dimmed:
                # The hovered allowed line's end box, the design's SURFACE.
                box = self._rect(map_layout, track.end, rtl)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(theme.SURFACE))
                painter.drawRoundedRect(box, HOVER_RADIUS, HOVER_RADIUS)
            self._paint_end(painter, map_layout, track, line, color,
                            primary, idle, rtl)

    def _paint_dots(self, painter: QPainter, map_layout: MapLayout,
                    track: Track, line: RouteLine, rtl: bool) -> None:
        """The dots riding one line toward its exit. One `drawPoints()` per
        line with a round-cap pen: their places are read off the line's own
        table of steps and interpolated between two of them, so a frame never
        walks the path and the dots move smoothly and not in steps."""
        if track.key not in self._moving_keys:
            return
        steps = self._steps[track.key]
        points = dot_points(steps, self._travelled.get(track.key, 0.0),
                            rtl, float(map_layout.width))
        if not points:
            return
        painter.setOpacity(1.0)
        painter.setPen(QPen(QColor(TEXT), DOT_SIZE_MAIN if line.role == "main"
                            else DOT_SIZE, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawPoints(points)

    def _paint_end(self, painter: QPainter, map_layout: MapLayout,
                   track: Track, line: RouteLine, color: QColor,
                   primary: bool, idle: bool, rtl: bool) -> None:
        ring_x = self._mx(map_layout, map_layout.end, rtl)
        y = track.points_y[1]
        if track.key == self._focus_key:
            # The keyboard focus ring, the design's own `:focus-visible`
            # outline: 2 px of the accent around the end block.
            ring = self._rect(map_layout, track.end, rtl).adjusted(
                -FOCUS_MARGIN, -FOCUS_MARGIN, FOCUS_MARGIN, FOCUS_MARGIN)
            pen = QPen(QColor(ACCENT), FOCUS_WIDTH)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(ring, STOP_RADIUS, STOP_RADIUS)
        if line.role == "block":
            painter.setPen(QPen(color, STROKE_OTHER))
            painter.drawLine(QPointF(ring_x, y - BAR_HALF),
                             QPointF(ring_x, y + BAR_HALF))
            return
        radius = RING_RADIUS_MAIN if primary else RING_RADIUS_OTHER
        width = RING_WIDTH_MAIN if primary else RING_WIDTH_OTHER
        painter.setPen(QPen(color, width))
        painter.setBrush(QBrush(QColor(theme.BG)))
        painter.drawEllipse(QPointF(ring_x, y), radius, radius)
        if line.state == "failed":
            # A failed line keeps its own identity: an open terminal, an
            # empty ring, for a line that is not idle.
            return
        if not idle:
            fill = RING_FILL_MAIN if primary else RING_FILL_OTHER
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(ring_x, y), fill, fill)

    def _paint_hotspot(self, painter: QPainter, map_layout: MapLayout,
                       rtl: bool) -> None:
        state = self._state
        guest = map_layout.hotspot
        live = state.hotspot_on
        color = QColor(COLORS["teal"] if live else COLORS["muted"])
        if live:
            radius = FEEDER_RADIUS_COMPACT if map_layout.compact \
                else FEEDER_RADIUS
            feed = QPainterPath(guest)
            feed.lineTo(guest.x(), map_layout.centre + radius)
            feed.arcTo(_arc_box(QPointF(guest.x() + radius,
                                        map_layout.centre + radius),
                                radius), 180.0, -90.0)
            feed.lineTo(map_layout.x, map_layout.centre)
            pen = QPen(color, FEEDER_WIDTH)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(_mirror(feed, map_layout.width, rtl))
        painter.setPen(QPen(color, SOURCE_WIDTH))
        painter.setBrush(QBrush(QColor(theme.BG)))
        x = self._mx(map_layout, guest.x(), rtl)
        painter.drawEllipse(QPointF(x, guest.y()), SOURCE_RADIUS, SOURCE_RADIUS)
        if live:
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(x, guest.y()), SOURCE_DOT, SOURCE_DOT)

    def _paint_hub(self, painter: QPainter, map_layout: MapLayout,
                   rtl: bool) -> None:
        hub = self._rect(map_layout, map_layout.hub, rtl)
        painter.setPen(QPen(QColor(TEXT), HUB_STROKE))
        painter.setBrush(QBrush(QColor(theme.BG)))
        painter.drawRoundedRect(hub, HUB_CORNER, HUB_CORNER)
        # The hub's own stroke is the design's; the ports sit on it.

    def _paint_ports(self, painter: QPainter, map_layout: MapLayout,
                     rtl: bool) -> None:
        used = {line.color for line in self._state.lines if line.color}
        free = [name for name in FREE_COLORS if name not in used]
        for track in map_layout.tracks:
            line = next(line for line in self._state.lines
                        if line.key == track.key)
            color = self._colour(line, free)
            primary = line.role == "main"
            radius = PORT_RADIUS_MAIN if primary else PORT_RADIUS_OTHER
            x = self._mx(map_layout, map_layout.x, rtl)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(x, track.points_y[0]), radius, radius)

    def _paint_origin(self, painter: QPainter, map_layout: MapLayout,
                      centre: float, rtl: bool) -> None:
        """The "This computer" label beside the hub: the reading edge's own
        margin -- 10 px compact, 24 px regular -- on the hub's row."""
        font = QFont(self.font())
        font.setPixelSize(TEXT_BODY)
        font.setBold(True)
        metrics = QFontMetrics(font)
        text = tr("This computer")
        margin = 10 if map_layout.compact else 24
        y = centre - metrics.height() / 2
        painter.setFont(font)
        painter.setPen(QColor(TEXT))
        if not rtl:
            painter.drawText(QRectF(margin, y,
                                    map_layout.hub.left() - margin,
                                    metrics.height()),
                             Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignVCenter, text)
        else:
            # RTL: the same margin from the right edge, ending at the hub.
            hub_right = self._mx(map_layout, map_layout.hub.right(), rtl)
            painter.drawText(QRectF(hub_right, y,
                                    float(self.width()) - margin - hub_right,
                                    metrics.height()),
                             Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter, text)

    def _paint_labels(self, painter: QPainter, map_layout: MapLayout,
                      rtl: bool) -> None:
        """The captions, the origin and the end labels."""
        state = self._state
        for track in map_layout.tracks:
            line = next(line for line in state.lines if line.key == track.key)
            self._paint_caption(painter, map_layout, track, line, rtl)
        self._paint_origin(painter, map_layout, map_layout.centre, rtl)
        for track in map_layout.tracks:
            line = next(line for line in state.lines if line.key == track.key)
            self._paint_stop(painter, map_layout, track, line, rtl)
        if state.hotspot_on or state.lines:
            self._paint_guest_label(painter, map_layout, rtl)

    def _pick_reason(self, key: str) -> str:
        """Why the ticket may not go on *key*, "" when it may or when
        nothing is being dragged."""
        if not self._pick:
            return ""
        return self._pick.get(key, "")

    def _paint_caption(self, painter: QPainter, map_layout: MapLayout,
                       track: Track, line: RouteLine, rtl: bool) -> None:
        if track.caption.isNull() or track.caption.width() < 4:
            return
        font = QFont(self.font())
        font.setPixelSize(TEXT_BODY)
        painter.setFont(font)
        # A not-allowed line's caption is replaced by its reason, in MUTED
        # (the design's own); every other line keeps its own.
        reason = self._pick_reason(track.key)
        caption = reason if reason else line.caption
        painter.setPen(QColor(MUTED if reason or line.state == "off"
                              else TEXT))
        metrics = QFontMetrics(font)
        room = QRectF(track.caption)
        if reason:
            # A reason is read whole: it may run on towards the exit.
            room.setRight(max(room.right(), map_layout.end - 24))
        box = self._rect(map_layout, room, rtl)
        text = metrics.elidedText(caption, Qt.ElideRight,
                                  int(box.width()))
        align = Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter if rtl else Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignVCenter
        painter.drawText(box.adjusted(0, 0, 0, 0), align, text)

    def _paint_stop(self, painter: QPainter, map_layout: MapLayout,
                    track: Track, line: RouteLine, rtl: bool) -> None:
        """One end label: a flag, the name (elided) and the detail. The
        block is mirrored with the map; the flag and the glyphs keep their
        own direction, and the design reads the flag first, so the flag sits
        on the block's reading edge in both directions."""
        box = self._rect(map_layout, track.end, rtl)
        font = QFont(self.font())
        font.setPixelSize(int(CAPTION_TEXT_MAIN if line.role == "main"
                              else CAPTION_TEXT_OTHER))
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        # The reading edge of the block: its left in LTR, its right in RTL.
        start = box.left() + STOP_PADDING if not rtl \
            else box.right() - STOP_PADDING
        name_width = box.width() - 2 * STOP_PADDING
        flag_w = FLAG_W + FLAG_GAP if line.country else 0
        small = QFont(self.font())
        small.setPixelSize(CAPTION_SMALL)
        small_metrics = QFontMetrics(small)
        detail = line.detail if not map_layout.dense else ""
        speed = self._speed_text(line.key)
        rows = stop_rows(speed, detail, small_metrics, name_width,
                         box.height() >= END_BLOCK_HEIGHT)
        # The name and the detail are centred on the line together; a speed
        # without a detail sits under the name and does not move it.
        centred = len(rows) if detail else 0
        y = box.center().y() - (metrics.height() + centred * small_metrics.height()) / 2
        if line.country:
            pix = flags.flag_pixmap(line.country, FLAG_W, FLAG_H)
            if pix is not None:
                # The flag keeps its own left-to-right shape and sits
                # first, on the reading edge, as the design's `<strong>` does.
                fx = start - FLAG_W if rtl else start
                painter.drawPixmap(int(fx),
                                   int(y + (metrics.height() - FLAG_H) / 2),
                                   pix)
        text = line.name
        if " | " in text:
            text = text.split(" | ")[0]
        elided = metrics.elidedText(text, Qt.ElideRight,
                                    int(name_width - flag_w))
        painter.setPen(QColor(MUTED if line.state == "off" else TEXT))
        # The name runs after the flag in the reading direction: to its
        # right in LTR, to its left in RTL, and elided to what is left.
        text_width = name_width - flag_w
        tx = start + flag_w if not rtl else start - flag_w - text_width
        align = Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignVCenter if not rtl \
            else Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter
        painter.drawText(QRectF(tx, y, text_width, metrics.height()),
                         align, elided)
        painter.setFont(small)
        painter.setPen(QColor(MUTED))
        for index, row in enumerate(rows):
            painter.drawText(
                QRectF(start if not rtl else start - name_width,
                       y + metrics.height() + index * small_metrics.height(),
                       name_width, small_metrics.height()),
                align, small_metrics.elidedText(row, Qt.ElideRight, int(name_width)))

    def _paint_guest_label(self, painter: QPainter, map_layout: MapLayout,
                           rtl: bool) -> None:
        state = self._state
        guest = map_layout.hotspot
        font = QFont(self.font())
        font.setPixelSize(TEXT_BODY)
        font.setBold(True)
        name_metrics = QFontMetrics(font)
        small_font = QFont(self.font())
        small_font.setPixelSize(CAPTION_SMALL)
        small_metrics = QFontMetrics(small_font)
        text = tr("Hotspot")
        detail = state.hotspot_detail or tr("Off")
        margin = 10 if map_layout.compact else 24
        y = guest.y() - (name_metrics.height() + small_metrics.height()) / 2
        painter.setFont(font)
        painter.setPen(QColor(COLORS["teal"] if state.hotspot_on
                              else COLORS["muted"]))
        if not rtl:
            painter.drawText(QRectF(margin, y,
                                    float(self.width()) - margin,
                                    name_metrics.height()),
                             Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignVCenter, text)
        else:
            painter.drawText(QRectF(0, y, float(self.width()) - margin,
                                    name_metrics.height()),
                             Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter, text)
        painter.setFont(small_font)
        painter.setPen(QColor(MUTED))
        if not rtl:
            painter.drawText(QRectF(margin, y + name_metrics.height(),
                                    float(self.width()) - margin,
                                    small_metrics.height()),
                             Qt.AlignLeft | Qt.AlignAbsolute | Qt.AlignVCenter, detail)
        else:
            painter.drawText(QRectF(0, y + name_metrics.height(),
                                    float(self.width()) - margin,
                                    small_metrics.height()),
                             Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter, detail)


def _mirror(path: QPainterPath, width: int, rtl: bool) -> QPainterPath:
    """The path seen from the other edge: every x becomes `width - x`."""
    if not rtl:
        return path
    return QTransform(-1, 0, 0, 1, width, 0).map(path)


def _dash(pen: QPen, pattern: tuple[float, float]) -> None:
    """Dashes in px: Qt counts them in pen widths."""
    pen.setStyle(Qt.CustomDashLine)
    pen.setDashPattern([length / pen.widthF() for length in pattern])


