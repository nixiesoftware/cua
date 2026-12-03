#!/usr/bin/env python3
"""Build the dotLottie source archive for ``foundation.system``.

``foundation.system`` draws the agent cursor as an ordinary system cursor: a
plain arrow at rest, a pointing hand while clicking, an I-beam while typing,
a closed hand while dragging and the four-way arrow while scrolling. No glow,
no float and no marks: each action is one still frame.

The shapes are Mocu's (https://github.com/sevmeyer/mocu-xcursor, by Severin
Meyer), dedicated to the public domain under CC0 1.0. Each source path below
is copied verbatim from Mocu's ``src/svg/<name>.svg`` with its hotspot, and
is drawn the way Mocu draws it: a faint shadow one unit down and right, a
two-unit dark outline, and the fill on top. The fill is the Cua blue palette
key, which the overlay replaces with the session's own colour, so two agents'
cursors stay apart and neither is mistaken for the person's pointer.

Regenerate both files from the Rust workspace:

    python3 crates/cursor-overlay/assets/build_system_theme.py
    cargo run -p cursor-theme-cli -- build \\
      crates/cursor-overlay/assets/foundation.system.lottie \\
      --output crates/cursor-overlay/assets/foundation.system.cua-theme
"""

from __future__ import annotations

import argparse
import math
import re
from pathlib import Path
from typing import Any

from build_default_theme import (
    BLUE,
    CANVAS,
    FPS,
    encoded_json,
    fill,
    lottie,
    path_shape,
    shape_layer,
    stroke,
    write_entry,
)

THEME_ID = "foundation.system"

# Mocu's cursors are drawn on a 24-unit grid, one unit to a pixel at the
# nominal size. The overlay shows the 128-unit canvas at 42 points, so a unit
# here is 3.5 canvas units, about 1.15 points: a shade larger than the
# system's own arrow, enough to read at a glance and no more.
UNIT = 3.5
# Every shape is placed so its own hotspot lands here.
HOTSPOT = (48.0, 48.0)

OUTLINE = [26 / 255, 27 / 255, 28 / 255, 1]
SHADOW = [10 / 255, 11 / 255, 12 / 255, 1]

# name: (Mocu path, Mocu hotspot)
SHAPES: dict[str, tuple[str, tuple[float, float]]] = {
    "default": (
        "m1 1v13.75l3.94-1.63 1.72 4.16 1.84-0.78-1.71-4.15 3.94-1.63z",
        (1, 1),
    ),
    "pointer": (
        "m7 2a1 1 0 0 0-1 1v11h-1v-4.5l-2 2c-0.5 0.5-0.5 1-0.25 1.5l2 4h9.5l1.75-3.5v-3.5"
        "a1 1 0 0 0-1-1v2h-1v-3a1 1 0 0 0-1-1h-1v3h-1v-3a1 1 0 0 0-1-1h-1v4h-1v-7"
        "a1 1 0 0 0-1-1z",
        (7, 2),
    ),
    "text": ("m9 4v1h2v13h-2v1h5v-1h-2v-13h2v-1z", (11.5, 11.5)),
    "grabbing": (
        "m7 5a1 1 0 0 0-1 1v8h-1v-4.5l-2 2c-0.5 0.5-0.5 1-0.25 1.5l2 4h9.5l1.75-3.5v-3.5"
        "a1 1 0 0 0-1-1v2h-1v-3a1 1 0 0 0-1-1h-1v3h-1v-3a1 1 0 0 0-1-1h-1v4h-1v-4"
        "a1 1 0 0 0-1-1z",
        (10, 10),
    ),
    "all-scroll": (
        "m11 1-3.5 4h7l-3.5-4zm-6 6.5-4 3.5 4 3.5v-7zm12 0v7l4-3.5-4-3.5z"
        "m-6 0.5a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3z"
        "m-3.5 9 3.5 4 3.5-4h-7z",
        (11, 11),
    ),
}

# Which system cursor each driver action shows.
ACTIONS: dict[str, str] = {
    "idle": "default",
    "observe": "default",
    "click": "pointer",
    "drag": "grabbing",
    "scroll": "all-scroll",
    "text": "text",
    "key": "default",
    "navigate": "default",
    "app": "default",
    "transfer": "default",
    "record": "default",
    "system": "default",
}

Point = tuple[float, float]

_TOKEN = re.compile(r"[MmLlHhVvCcAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _arc_to_cubics(p0: Point, rx: float, ry: float, phi: float, large: bool, sweep: bool, p1: Point):
    """SVG endpoint arc to cubic Béziers (SVG 1.1 appendix F.6.5), at most a
    quarter turn per segment."""
    if p0 == p1:
        return []
    if rx == 0 or ry == 0:
        return [(p0, p0, p1, p1)]
    rx, ry = abs(rx), abs(ry)
    cos_phi, sin_phi = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1p = cos_phi * dx + sin_phi * dy
    y1p = -sin_phi * dx + cos_phi * dy
    scale = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if scale > 1:
        rx, ry = rx * math.sqrt(scale), ry * math.sqrt(scale)
    numerator = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    denominator = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    factor = math.sqrt(max(0.0, numerator / denominator))
    if large == sweep:
        factor = -factor
    cxp, cyp = factor * rx * y1p / ry, -factor * ry * x1p / rx
    cx = cos_phi * cxp - sin_phi * cyp + (p0[0] + p1[0]) / 2
    cy = sin_phi * cxp + cos_phi * cyp + (p0[1] + p1[1]) / 2

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    theta = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    delta = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and delta > 0:
        delta -= 2 * math.pi
    elif sweep and delta < 0:
        delta += 2 * math.pi

    def at(t: float) -> Point:
        x, y = rx * math.cos(t), ry * math.sin(t)
        return (cos_phi * x - sin_phi * y + cx, sin_phi * x + cos_phi * y + cy)

    def derivative(t: float) -> Point:
        x, y = -rx * math.sin(t), ry * math.cos(t)
        return (cos_phi * x - sin_phi * y, sin_phi * x + cos_phi * y)

    count = max(1, math.ceil(abs(delta) / (math.pi / 2) - 1e-9))
    step = delta / count
    k = 4 / 3 * math.tan(step / 4)
    segments = []
    start = p0
    for index in range(count):
        t0, t1 = theta + index * step, theta + (index + 1) * step
        end = p1 if index == count - 1 else at(t1)
        d0, d1 = derivative(t0), derivative(t1)
        segments.append(
            (
                start,
                (start[0] + k * d0[0], start[1] + k * d0[1]),
                (end[0] - k * d1[0], end[1] - k * d1[1]),
                end,
            )
        )
        start = end
    return segments


def subpaths(d: str) -> list[tuple[list[Any], bool]]:
    """Parse the SVG path commands Mocu uses into subpaths of segments. A
    segment is ``("line", p0, p1)`` or ``("cubic", p0, c1, c2, p1)``."""
    tokens = _TOKEN.findall(d)
    out: list[tuple[list[Any], bool]] = []
    current: list[Any] = []
    closed = False
    position: Point = (0.0, 0.0)
    start: Point = (0.0, 0.0)
    index = 0
    command = ""

    def number() -> float:
        nonlocal index
        value = float(tokens[index])
        index += 1
        return value

    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
        elif command in ("M", "m"):
            # Coordinates after a moveto are implicit linetos.
            command = "L" if command == "M" else "l"
        relative = command.islower()
        base = position if relative else (0.0, 0.0)
        upper = command.upper()
        if upper == "Z":
            if position != start:
                current.append(("line", position, start))
            out.append((current, True))
            current, position = [], start
            continue
        if upper == "M":
            if current:
                out.append((current, closed))
            current = []
            x, y = number(), number()
            position = start = (base[0] + x, base[1] + y)
            continue
        if upper == "L":
            x, y = number(), number()
            target = (base[0] + x, base[1] + y)
            current.append(("line", position, target))
        elif upper == "H":
            x = number()
            target = ((position[0] if relative else 0.0) + x, position[1])
            current.append(("line", position, target))
        elif upper == "V":
            y = number()
            target = (position[0], (position[1] if relative else 0.0) + y)
            current.append(("line", position, target))
        elif upper == "C":
            values = [number() for _ in range(6)]
            c1 = (base[0] + values[0], base[1] + values[1])
            c2 = (base[0] + values[2], base[1] + values[3])
            target = (base[0] + values[4], base[1] + values[5])
            current.append(("cubic", position, c1, c2, target))
        elif upper == "A":
            rx, ry, rotation, large, sweep, x, y = (number() for _ in range(7))
            target = (base[0] + x, base[1] + y)
            for p0, c1, c2, p1 in _arc_to_cubics(
                position, rx, ry, math.radians(rotation), bool(large), bool(sweep), target
            ):
                current.append(("cubic", p0, c1, c2, p1))
        else:
            raise ValueError(f"unsupported path command {command!r}")
        position = target
    if current:
        out.append((current, closed))
    return out


def _canvas(point: Point, hotspot: Point, shift: float) -> Point:
    return (
        round(HOTSPOT[0] + (point[0] - hotspot[0] + shift) * UNIT, 3),
        round(HOTSPOT[1] + (point[1] - hotspot[1] + shift) * UNIT, 3),
    )


def _vector(start: Point, end: Point) -> Point:
    return (round((end[0] - start[0]) * UNIT, 3), round((end[1] - start[1]) * UNIT, 3))


def shapes_for(name: str, *, shift: float = 0.0) -> list[dict[str, Any]]:
    """Lottie path shapes for one Mocu cursor, in canvas units, its hotspot
    on ``HOTSPOT``; ``shift`` moves it down and right in Mocu units."""
    d, hotspot = SHAPES[name]
    shapes = []
    for number, (segments, closed) in enumerate(subpaths(d)):
        vertices = [_canvas(segments[0][1], hotspot, shift)]
        tangents_in: list[Point] = [(0.0, 0.0)]
        tangents_out: list[Point] = []
        for segment in segments:
            if segment[0] == "line":
                tangents_out.append((0.0, 0.0))
                end, incoming = segment[2], (0.0, 0.0)
            else:
                _, p0, c1, c2, end = segment
                tangents_out.append(_vector(p0, c1))
                incoming = _vector(end, c2)
            vertices.append(_canvas(end, hotspot, shift))
            tangents_in.append(incoming)
        tangents_out.append((0.0, 0.0))
        if closed and len(vertices) > 1 and vertices[-1] == vertices[0]:
            # The closing segment ends on the first vertex: fold it in.
            tangents_in[0] = tangents_in[-1]
            vertices.pop()
            tangents_in.pop()
            tangents_out.pop()
        shapes.append(
            path_shape(
                list(zip(vertices, tangents_in, tangents_out)),
                closed=closed,
                name=f"{name} {number}",
            )
        )
    return shapes


def cursor(name: str) -> dict[str, Any]:
    outline = 2 * UNIT
    layers = [
        shape_layer(1, f"{name} shadow", [*shapes_for(name, shift=1), fill(SHADOW, 10), stroke(SHADOW, outline, 10)], 1),
        shape_layer(2, f"{name} outline", [*shapes_for(name), fill(OUTLINE), stroke(OUTLINE, outline)], 1),
        shape_layer(3, f"{name} body", [*shapes_for(name), fill(BLUE)], 1),
    ]
    return lottie(f"cursor_{name}", 1, layers)


def build(output: Path) -> None:
    names = sorted(set(ACTIONS.values()))
    animations = {f"cursor_{name}": cursor(name) for name in names}
    standard_manifest = {
        "version": "2",
        "generator": "Foundation system cursor generator",
        "animations": [{"id": animation_id, "name": animation_id} for animation_id in animations],
    }
    semantic_manifest = {
        "schema": "cua.cursor-theme/2",
        "id": THEME_ID,
        "name": "Foundation System",
        "version": "1.0.0",
        "author": "Foundation; shapes from Mocu by Severin Meyer",
        "license": "CC0-1.0",
        "compatibility": {"profile": "cua-driver-actions-v2", "semantics": 2},
        "canvas": {"width": CANVAS, "height": CANVAS, "fps": FPS},
        "hotspot": {"x": int(HOTSPOT[0]), "y": int(HOTSPOT[1])},
        "actions": {
            action: {"animation": f"cursor_{name}", "still_frame": 0}
            for action, name in ACTIONS.items()
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    from zipfile import ZipFile

    with ZipFile(output, "w") as archive:
        write_entry(archive, "manifest.json", encoded_json(standard_manifest))
        write_entry(archive, "cua/theme.json", encoded_json(semantic_manifest))
        for animation_id, animation in animations.items():
            write_entry(archive, f"a/{animation_id}.json", encoded_json(animation))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name(f"{THEME_ID}.lottie"),
    )
    args = parser.parse_args()
    build(args.output.resolve())
    print(args.output.resolve())


if __name__ == "__main__":
    main()
