"""Itachi: TrackEye's ASCII eye, in the dark and in crimson.

It sleeps for the first 10 seconds (a red glow seeps between the lids towards the end), then opens.
Keep your finger or the cursor on its pupil and the strain builds: the veins fill, blood wells up along
the lower lid, the heart races, and it weeps blood that runs down the face. Look away and it stops;
the trails dry and fade.

Run: py -3.12 itachi.py            (webcam finger + mouse, like TrackEye)
     py -3.12 itachi.py --mouse    (mouse only, the webcam starts off)
C turns the webcam off and on again while it runs.

Needs trackEye.py next to it (and tracking.py + hand_landmarker.task for the finger).
"""
from __future__ import annotations

import math
import os
import sys
import threading
import time
from typing import List, Optional

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np
import pygame

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trackEye as te  # noqa: E402

WINDOW_SCALE = 0.5              # window width and height, relative to TrackEye's
GLYPH_SCALE = 0.75              # glyph size, relative to TrackEye's (smaller glyphs keep the eye detailed)


def scale_window(scale: float, glyph: float) -> None:
    """Shrinks TrackEye's window: its grid and every size derived from it, before anything is built."""
    cw, ch = max(5, round(te.CELL_W * glyph)), max(8, round(te.CELL_H * glyph))
    cols = round(te.COLS * te.CELL_W * scale / cw)
    rows = round(te.ROWS * te.CELL_H * scale / ch)
    te.COLS, te.ROWS, te.CELL_W, te.CELL_H = cols, rows, cw, ch
    te.WIDTH, te.HEIGHT = w, h = cols * cw, rows * ch
    te.PANEL_W = round(w * (1.0 - te.EYE_SHARE) / te.EYE_SHARE)
    te.WIN_W = w + te.PANEL_W
    te.EYE_CX, te.EYE_CY, te.HALF_W = 0.50 * w, 0.48 * h, 0.445 * w
    te.TILT, te.UPPER_H, te.LOWER_H = 0.050 * h, 0.300 * h, 0.240 * h
    te.GLOBE_CX, te.GLOBE_CY = te.EYE_CX, te.EYE_CY + 0.01 * h
    te.GLOBE_R = 1.08 * te.HALF_W
    if te.WINDOW_POS is not None:                  # Windows: centred in the work area
        avail_w, avail_h, (work, frame) = te.work_area()
        te.WINDOW_POS = (work.left - frame.left + max(0, (avail_w - te.WIN_W) // 2),
                         work.top - frame.top + max(0, (avail_h - h) // 2))


BASE_CELL_H = te.CELL_H         # TrackEye's glyph height on this screen
scale_window(WINDOW_SCALE, GLYPH_SCALE)
from trackEye import (CELL_H, CELL_W, COLS, CORNEA_VIEW, EYE_CX, EYE_CY, FPS, GAZE_GAIN, GAZE_MAX,  # noqa: E402
                      GAZE_RATE, GLOBE_CX, GLOBE_CY, GLOBE_R, HALF_W, HEIGHT, IRIS_PLANE, LID_MAX,
                      LIMBUS_HALF, PANEL_W, PUPIL_MAX, PUPIL_MIN, PUPIL_PROJ, PUPIL_RATE,
                      RHO_IRIS, ROWS, SHADOW_LO, SHADOW_UP, THREAT_FALL, THREAT_RISE, UPPER_H, LOWER_H, WIDTH,
                      WIN_W, smoothstep, value_noise)

ROW_K = ROWS / 74.0             # speeds given in TrackEye rows, for this grid

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
SEALED_S = 10.0                 # the eye stays shut this long after launch
OPEN_S = 2.6                    # then opens in this long: a crack, a hesitation, then wide
LEAK_FROM = 6.0                 # a red glow seeps between the shut lids from this second
BLINK_HZ, BLINK_W = 0.22, 0.02  # its own blinks: slower and heavier than TrackEye's
DWELL_S = 4.0                   # finger / cursor on the pupil this long and it weeps blood
RELAX_S = 7.0                   # the strain drains in this long once you look away
STOP_AT = 0.55                  # the weeping stops when the strain falls under this
TEAR_SPEED = (3.5, 7.0)         # TrackEye rows per second at the head of a tear, before its surges
MAX_TEARS = 9                   # trails at once, forks included
DRY_S = 9.0                     # a tear no longer fed dries in this long, then fades out
# The pattern: a black centre with a red dot and three black blades that leave it wide, sweep round
# and thin to a point running into the black rim (iris radii / radians)
CORE = (0.24, 0.09)             # centre radius = CORE[0] + CORE[1] x pupil size (it widens in the dark)
DOT = 0.065                     # red dot in the middle
BLADE_TIP = 0.97                # where the blades end, in the rim
BLADE_WIDTH = 0.82              # share of a third of the turn each blade covers at the centre
BLADE_TAPER = 1.1               # how it narrows towards the tip
BLADE_SWEEP, BLADE_BEND = 1.3, 2.2   # how far round the tip goes, and how late it turns
DARKNESS = 0.82                 # brightest grey on screen = 255 x DARKNESS (TrackEye's white is 240)
SCLERA = 1.0                    # white of the eye
VIGNETTE = (0.6, 1.2)           # the face fades into black between these distances from the eye

# Inks: TrackEye's four greys (dimmed) and four reds
INK_BLACK, INK_DARK, INK_GREY, INK_WHITE = 0, 1, 2, 3
RED_DEEP, RED, RED_BRIGHT, RED_HOT = 4, 5, 6, 7
LEVELS = np.array([0, 46, 100, 240, 100, 165, 225, 255], np.uint16)
INK_RGB = np.array([(0, 0, 0), (20, 20, 20), (54, 54, 54), (164, 164, 164),
                    (70, 3, 8), (128, 6, 14), (178, 12, 20), (235, 46, 44)], np.uint8)
SOURCES = ((-0.08, 0.10), (0.56, 0.05), (-0.42, 0.08))  # where tears start (u along the lid, jitter)
SCHEDULE = (0.0, 1.4, 3.6)                               # seconds after the weeping starts
G = {ch: ord(ch) - 32 for ch in "|/\\:.o0O~=-_'"}

# Info column, darker than TrackEye's
te.WHITE, te.GREY, te.DIM, te.FAINT = (176, 176, 176), (100, 100, 100), (52, 52, 52), (20, 20, 20)
te.PREVIEW_GREYS = [(round(i * 0.6),) * 3 for i in range(256)]
BLOOD, EMBER = (140, 12, 20), (210, 32, 36)


def build_colours() -> list:
    """8-bit palette: 0..127 dim greys, 128..255 blood reds (black at both ends)."""
    out = []
    for i in range(128):
        g = round(255 * DARKNESS * (i / 127) ** 1.25)
        out.append((g, g, g))
    for i in range(128):
        k = i / 127
        hot = float(smoothstep(0.82, 1.0, k))
        out.append((round(205 * k ** 1.15 + 30 * hot), round(6 * k + 40 * hot), round(14 * k + 30 * hot)))
    return out


def open_curve(t: float) -> float:
    """How far the lids are open (0..1) at time t: shut, a crack, a hesitation, then wide."""
    tau = t - SEALED_S
    if tau <= 0.0:
        return 0.0
    if tau < 0.5:
        return 0.22 * float(smoothstep(0.0, 1.0, tau / 0.5))
    if tau < 1.3:
        return 0.22 - 0.08 * float(smoothstep(0.5, 1.2, tau)) + 0.025 * math.sin(tau * 47.0) * (1.3 - tau)
    if tau < OPEN_S:
        x = (tau - 1.3) / (OPEN_S - 1.3)
        return 0.14 + 0.86 * (1.0 - (1.0 - x) ** 3)
    return 1.0


# --------------------------------------------------------------------------
# A tear: a trail of blood running down the face, cell by cell
# --------------------------------------------------------------------------
class Tear:
    def __init__(self, col: int, row: int, rng, t: float, lean: float = 0.0, depth: int = 0,
                 v0: Optional[float] = None) -> None:
        self.col0, self.row0, self.depth = col, row, depth
        self.fork = depth > 0                       # forks start on the face, not at the lid
        n = ROWS + 8
        self.path = np.empty(n, np.int32)           # column of the trail on each row
        x, bias = col, lean + rng.uniform(-0.12, 0.12)
        for r in range(n):
            if r > row and rng.random() < 0.17:     # blood follows the skin: a step aside now and then
                x = min(COLS - 2, max(1, x + (1 if rng.normal(bias, 0.6) > 0 else -1)))
            self.path[r] = x
        self.head = float(row)
        self.v0 = v0 if v0 is not None else rng.uniform(*TEAR_SPEED) * ROW_K
        self.w, self.phase = rng.uniform(1.3, 2.4), rng.uniform(0.0, 2 * math.pi)
        self.flow = self.dry = self.bulb = 0.0
        self.next_drop = t + 0.8

    def step(self, t: float, dt: float, feed: float, squeeze: float) -> None:
        rate = 0.35 if feed > self.flow else 2.5
        self.flow += (feed - self.flow) * -math.expm1(-dt / rate)
        if feed > 0.0:
            self.dry = max(0.0, self.dry - 1.5 * dt)         # fed again: the trail is wet again
        else:
            self.dry += dt / DRY_S * (1.0 - self.flow)
        surge = 0.2 + 1.6 * max(0.0, math.sin(self.w * t + self.phase)) ** 2   # blood runs in surges
        v = self.v0 * self.flow * surge * (1.0 + 2.5 * squeeze) / (1.0 + (self.head - self.row0) / (45.0 * ROW_K))
        self.head = min(ROWS + 6.0, self.head + v * dt)
        self.bulb = min(1.5, max(0.0, self.bulb + dt * (1.2 * self.flow - 0.4 * v)))  # swells while it waits


# --------------------------------------------------------------------------
# The eye
# --------------------------------------------------------------------------
class BloodEye(te.TrackEye):
    def __init__(self) -> None:
        super().__init__()
        atlas, chars = te.build_atlas()
        ink = (atlas.astype(np.uint16)[None] * LEVELS[:, None, None, None]) >> 9   # 0..127
        ink[4:] += 128                                                                 # reds: 128..255
        self.ink_atlas = ink.astype(np.uint8).reshape(len(LEVELS) * len(chars), CELL_H, CELL_W)
        self.ink_rows = [np.ascontiguousarray(self.ink_atlas[:, y]) for y in range(CELL_H)]
        self.colours = build_colours()
        # the lid edges are TrackEye's in rows: bring them back to TrackEye's share of the picture
        k = WINDOW_SCALE * BASE_CELL_H / CELL_H
        for name in ("th_up", "th_up_out", "th_lo", "th_lo_out"):
            setattr(self, name, getattr(self, name) * k)

        d = np.hypot((self.px - EYE_CX) / (0.56 * WIDTH), (self.py - EYE_CY) / (0.62 * HEIGHT))
        self.vignette = (1.0 - smoothstep(VIGNETTE[0], VIGNETTE[1], d)).astype(np.float32)
        u = self.u_col
        self.pool_shape = (np.maximum(np.exp(-((u + 0.06) / 0.36) ** 2), 0.85 * np.exp(-((u - 0.58) / 0.12) ** 2))
                           * (np.abs(u) < 0.95)).astype(np.float32)
        self.cols = np.arange(COLS)

        self.trng = np.random.default_rng()
        self.t_now = 0.0
        self.awake = self.ignite = self.leak = 0.0
        self.strain = self.near = 0.0
        self.crying, self.cry_t0, self.spawned, self.wept = False, -99.0, 0, 0
        self.squeeze, self.lid_was_open = 0.0, False
        self.tears: List[Tear] = []
        self.drops: list = []                       # [tear, row, speed]: beads sliding down a wet trail
        self.pool = np.zeros(COLS, np.float32)      # blood welling along the lower lid, per column
        self.rot = 0.0                              # turn of the iris notches
        self.beat, self.beat_t, self.beat_phase, self.beat_n = 0.0, -99.0, 0.0, 0
        self.lid_row = np.full(COLS, ROWS - 1, np.int32)    # first skin row under the lid, per column
        self.band_top = np.full(COLS, ROWS - 1, np.int32)   # first row of the lid margin under the eye
        self.band = np.zeros((ROWS, COLS), bool)
        self.pupil_scale = PUPIL_MAX                        # dark-adapted under the lids

    # -- state ---------------------------------------------------------------
    def update(self, t: float, dt: float, cursor, client):
        self.t_now = t
        cx0, cy0, sx, sy = client
        dx = cursor[0] - (cx0 + GLOBE_CX * sx)
        dy = cursor[1] - (cy0 + GLOBE_CY * sy)
        k = -math.expm1(-GAZE_RATE * dt)
        self.target_yaw = float(np.clip(dx * GAZE_GAIN, -GAZE_MAX, GAZE_MAX))
        self.target_pitch = float(np.clip(dy * GAZE_GAIN, -GAZE_MAX, GAZE_MAX))
        self.yaw += (self.target_yaw - self.yaw) * k
        self.pitch += (self.target_pitch - self.pitch) * k
        gx, gy = math.sin(self.yaw) * math.cos(self.pitch), math.sin(self.pitch)
        ppx = cx0 + (GLOBE_CX + GLOBE_R * PUPIL_PROJ * gx) * sx
        ppy = cy0 + (GLOBE_CY + GLOBE_R * PUPIL_PROJ * gy) * sy
        self.pupil_screen = (ppx, ppy)
        self.cursor_pupil_px = math.hypot(cursor[0] - ppx, cursor[1] - ppy)
        d = self.cursor_pupil_px / (HALF_W * sx)

        self.awake = open_curve(t)
        watching = self.awake >= 1.0
        self.near = near = (1.0 - float(smoothstep(0.08, 0.30, d))) if watching else 0.0
        if not watching:
            target = PUPIL_MAX
        elif self.crying:
            target = 0.8 * PUPIL_MIN
        else:
            target = PUPIL_MIN + (PUPIL_MAX - PUPIL_MIN) * float(smoothstep(0.05, 0.45, d))
        self.pupil_scale += (target - self.pupil_scale) * -math.expm1(-PUPIL_RATE * dt)
        self.threat = min(1.0, max(0.0, self.threat + dt * (THREAT_RISE * near - THREAT_FALL * (1 - near))))

        # strain: builds while you stare into the pupil, drains when you look away
        self.strain = min(1.0, max(0.0, self.strain + dt * (near / DWELL_S - (1.0 - near) / RELAX_S)))
        if self.strain >= 1.0 and not self.crying:
            self.crying, self.cry_t0, self.spawned = True, t, 0
        elif self.crying and self.strain < STOP_AT:
            self.crying = False

        self._heart(t, dt)
        boot = math.exp(-(t - SEALED_S - 1.6) / 0.7) if t > SEALED_S + 1.6 else 0.0
        spin = 0.10 + 5.0 * boot + 1.4 * self.strain + (2.2 + 3.0 * self.beat if self.crying else 0.0)
        self.rot += dt * spin
        self.ignite = float(smoothstep(SEALED_S + 1.3, SEALED_S + 2.9, t))
        self.leak = float(smoothstep(LEAK_FROM, SEALED_S, t) * (1.0 - smoothstep(0.0, 0.8, t - SEALED_S)))

        # lids: shut, then the opening, then slow heavy blinks
        self._update_lid_life(t, dt)
        t_open = SEALED_S + OPEN_S
        if t > t_open:
            phase = ((t - t_open) * BLINK_HZ) % 1.0
            base_open = LID_MAX * (1.0 - math.exp(-(((phase - 0.86) / BLINK_W) ** 2)))
        else:
            base_open = LID_MAX
        manual = self.manual_blink(t, dt)
        lid_open = float(np.clip(base_open * (1.0 - (manual if watching else 0.0)) * self.awake, 0.02, LID_MAX))
        shut = lid_open < 0.35 * LID_MAX
        if self.crying and shut and self.lid_was_open:      # a blink squeezes more blood out
            self.squeeze = 1.0
        self.lid_was_open = not shut
        self.squeeze *= math.exp(-dt / 0.5)

        self._weep(t, dt)
        return self.yaw, self.pitch, self.pupil_scale, lid_open, self.threat

    def _heart(self, t: float, dt: float) -> None:
        """Heartbeat: slow in its sleep, racing as the strain builds; drives the glow and the jolts."""
        if LEAK_FROM <= t < SEALED_S + 1.0:
            period = 1.4 - 0.65 * float(smoothstep(LEAK_FROM, SEALED_S, t))
        elif self.crying or self.strain > 0.25:
            period = 1.15 - 0.45 * (1.0 if self.crying else self.strain)
        else:
            period = 0.0
        if period > 0.0:
            self.beat_phase += dt / period
            if self.beat_phase >= 1.0:
                self.beat_phase -= 1.0
                self.beat_t, self.beat_n = t, self.beat_n + 1
        self.beat = math.exp(-(t - self.beat_t) / 0.11)

    def _weep(self, t: float, dt: float) -> None:
        rng = self.trng
        feed = 1.0 if self.crying else 0.0
        # blood wells up along the lower lid before it spills
        target = float(smoothstep(0.35, 1.0, self.strain)) * self.pool_shape
        for tear in self.tears:
            if tear.flow > 0.15 and not tear.fork:
                target = np.maximum(target, tear.flow * np.exp(-((self.cols - tear.col0) / 3.0) ** 2))
        rate = np.where(target > self.pool, 1.2, 1.0 / 7.0)
        self.pool += (target - self.pool) * -np.expm1(-dt * rate)

        if self.crying:                                     # new tears, one after the other
            since = t - self.cry_t0
            while self.spawned < len(SCHEDULE) and since >= SCHEDULE[self.spawned]:
                u0, jit = SOURCES[self.spawned]
                self.spawned += 1
                col = int(round((EYE_CX + (u0 + rng.uniform(-jit, jit)) * HALF_W) / CELL_W - 0.5))
                if any(abs(tr.col0 - col) < 4 and not tr.fork and tr.dry < 1.2 for tr in self.tears):
                    continue                                # an old trail there is fed again
                if len(self.tears) < MAX_TEARS:
                    self.tears.append(Tear(col, int(self.lid_row[col]), rng, t, lean=rng.uniform(-0.2, 0.2)))
                    self.wept += 1

        for tear in list(self.tears):
            tear.step(t, dt, feed, self.squeeze)
            if tear.flow > 0.35 and t >= tear.next_drop:   # a bead slides down the wet trail
                self.drops.append([tear, float(tear.row0), rng.uniform(16.0, 26.0) * ROW_K])
                tear.next_drop = t + rng.uniform(0.6, 1.6) / tear.flow
            if (tear.flow > 0.5 and tear.depth < 2 and tear.head - tear.row0 > 12 and len(self.tears) < MAX_TEARS
                    and rng.random() < dt * 0.12):        # the trail splits
                row = int(min(tear.head, ROWS - 1) - rng.uniform(3.0, 9.0))
                side = 1 if rng.random() < 0.5 else -1
                child = Tear(int(tear.path[row]) + side, row, rng, t, lean=0.4 * side, depth=tear.depth + 1,
                             v0=0.75 * tear.v0)
                child.flow = 0.6 * tear.flow
                self.tears.append(child)
            if tear.dry >= 2.0:
                self.tears.remove(tear)
        for drop in list(self.drops):
            tear = drop[0]
            drop[1] += drop[2] * dt
            if tear not in self.tears or drop[1] >= ROWS:
                self.drops.remove(drop)
            elif drop[1] >= tear.head and tear.head < ROWS - 0.5:     # joins the head: it lurches on
                tear.head += 0.8
                tear.bulb = min(1.5, tear.bulb + 0.5)
                self.drops.remove(drop)

    def blades(self, r: np.ndarray, ang: np.ndarray, core: float) -> np.ndarray:
        """The pattern's black: the centre disc and three blades. Each blade covers an angle that shrinks
        from the centre to its tip, and its leading edge spirals round, so the tip runs along the rim.
        The pattern repeats every third of a turn, so one modulo draws all three."""
        rn = np.clip(r / BLADE_TIP, 0.0, 1.0)
        width = (2.0 * math.pi / 3.0) * BLADE_WIDTH * (1.0 - rn) ** BLADE_TAPER
        lead = BLADE_SWEEP * rn ** BLADE_BEND
        turn = (ang - self.rot - lead) % (2.0 * math.pi / 3.0)
        return (r < core) | ((turn < width) & (r < BLADE_TIP))

    def glitch_level(self, t: float) -> float:
        """A jolt on each heartbeat while it weeps."""
        return 0.9 * self.beat if self.crying else 0.0

    def eye_state(self) -> str:
        t = self.t_now
        if t < SEALED_S:
            return f"sealed · opens in {SEALED_S - t:.1f} s"
        if t < SEALED_S + OPEN_S:
            return "opening"
        return "shut (held)" if self.held else "open"

    def mood(self) -> str:
        if self.t_now < SEALED_S:
            return "asleep"
        if self.crying:
            return "BLEEDING"
        if any(tr.flow > 0.1 for tr in self.tears):
            return "bleeding out"
        if self.tears:
            return "drying"
        if self.strain > 0.3:
            return "strained"
        return "watched" if self.near > 0.5 else "calm"

    # -- render --------------------------------------------------------------
    def render_frame(self, t, yaw, pitch, pupil_scale, lid_open, threat, glitch=0.0):
        px, py = self.px, self.py

        # 1. Eyelids (as TrackEye)
        y_up_open, y_lo_open, y_fold = self._lid_pose(yaw, pitch)
        k = lid_open / LID_MAX
        y_up = y_fold + (y_up_open - y_fold) * k
        y_lo = y_lo_open + (y_fold - y_lo_open) * 0.25 * (1.0 - k)
        c = COLS // 2
        self.opening = float((y_lo[c] - y_up[c]) / (UPPER_H + LOWER_H))
        skin_tone, skin_lev = self._skin_at(y_up_open - self.y_up_rest, y_lo_open - self.y_lo_rest)
        slit = self.in_span & (py > y_up - self.th_up_out) & (py < y_lo + self.th_lo_out)
        eye = self.in_span & (py > y_up + self.th_up) & (py < y_lo - self.th_lo) & self.sphere

        # 2. Globe, socket shading and the iris plane (as TrackEye)
        cyw, syw, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
        nx, ny, nz = self.nx, self.ny, self.nz
        a = cyw * nx - syw * nz
        dz = syw * nx + cyw * nz
        qx, qy, qz = a, cp * ny - sp * dz, sp * ny + cp * dz
        r_s = np.arctan2(np.hypot(qx, qy), qz) / RHO_IRIS
        d_up = np.maximum(0.0, py - (y_up + self.th_up))
        d_lo = np.maximum(0.0, (y_lo - self.th_lo) - py)
        occl = (-np.expm1(-d_up / (SHADOW_UP * HEIGHT))) ** 0.8 * (-np.expm1(-d_lo / (SHADOW_LO * HEIGHT))) ** 0.6
        light = self.shade * np.minimum(1.0, 0.22 + 1.05 * occl * self.curve)
        t_ray = CORNEA_VIEW * np.maximum(0.0, qz - IRIS_PLANE) / max(1e-3, cp * cyw)
        ix, iy = qx + t_ray * syw, qy + t_ray * sp * cyw
        r = np.hypot(ix, iy) / math.sin(RHO_IRIS)
        ang = np.arctan2(iy, ix)
        core = CORE[0] + CORE[1] * pupil_scale
        rc = np.minimum(r, 1.0)
        iu = ((0.5 + 0.5 * np.cos(ang) * rc) * 511.0).astype(np.int32)
        iv = ((0.5 + 0.5 * np.sin(ang) * rc) * 511.0).astype(np.int32)
        tex_red, tex_lum = self.iris_red[iv, iu], self.iris_lum[iv, iu]
        grain = (0.28 * np.sin(34.0 * ang + 1.6 * np.sin(24.0 * r))
                 + 0.18 * np.cos(57.0 * ang - 16.0 * r)
                 + 0.12 * np.sin(32.0 * r - 11.0 * ang))

        # 3. Red iris, darker towards its black rim, and the pattern on it: the black centre with its
        #    red dot and the three blades, turning slowly, faster as the strain builds
        fib = np.clip(tex_red + 0.22 * grain * smoothstep(0.25, 0.6, tex_red), 0.0, 1.0)
        ib = tex_lum * light * (1.0 + 0.18 * grain)
        heat = np.maximum(0.3, ib) * (0.92 + 0.25 * fib) * (1.0 - 0.30 * smoothstep(0.6, 1.0, r))
        blades = self.blades(r, ang, core)
        edge = (np.roll(blades, 1, 0) | np.roll(blades, -1, 0) | np.roll(blades, 1, 1)
                | np.roll(blades, -1, 1)) & ~blades       # a brighter red line along the black, so it reads
        heat = np.where(edge, np.maximum(heat, 0.66 + 0.2 * self.beat), heat)
        tone_i = np.select([heat > 0.86, heat > 0.62, heat > 0.36, heat > 0.10],
                           [RED_HOT, RED_BRIGHT, RED, RED_DEEP], INK_BLACK)
        front = self.ignite * 1.25 - 0.1               # the red spreads out from the centre as it wakes
        lit = r < front
        grey_i = np.select([ib > 0.55, ib > 0.2], [INK_GREY, INK_DARK], INK_BLACK)
        tone_i = np.where(lit, tone_i, grey_i)
        if 0.0 < self.ignite < 1.0:
            tone_i = np.where(np.abs(r - front) < 0.07, RED_HOT, tone_i)
        tone_i = np.where(blades, INK_BLACK, tone_i)
        dot = (r < DOT * (1.0 + 0.3 * self.beat)) & lit
        tone_i = np.where(dot, RED_HOT, tone_i)
        lev_i = np.where(dot, 1.0, np.where(lit, 0.45 + 0.55 * heat, 0.8 * ib))   # dense red, crisp black

        # 4. Sclera: white, shaded under the lids; thin red veins, more and redder as the strain builds
        vn = value_noise(qx * 7.0 + qz * 3.0 + 40.0, qy * 7.0 - qz * 2.0 + 40.0, 5)
        ridge = 1.0 - np.abs(2.0 * value_noise(qx * 4.5 + qz * 2.2 + 11.0, qy * 4.5 - qz * 1.6 + 7.0, 15) - 1.0)
        sb = light * (0.95 + 0.25 * (vn - 0.5)) * SCLERA
        vessel = ridge > 0.955 - 0.05 * self.corner
        tone_s = np.select([sb >= 0.62, sb >= 0.26, sb >= 0.08], [INK_WHITE, INK_GREY, INK_DARK], INK_BLACK)
        fill = vessel & (ridge > 0.993 - 0.03 * self.strain) & (sb >= 0.08)
        tone_s = np.where(fill, np.where(ridge > 0.997 - 0.012 * self.strain, RED, RED_DEEP), tone_s)
        sb = np.where(fill, np.minimum(sb, 0.55), sb)

        is_iris = r_s < 1.0
        tone = np.where(is_iris, tone_i, tone_s).astype(np.int8)
        lev = np.where(is_iris, lev_i, sb)

        # 5. Black rim round the iris
        lim = smoothstep(LIMBUS_HALF + 0.02, LIMBUS_HALF + 0.07, np.abs(r_s - 1.0))
        lev = lev * lim
        tone[lim < 0.35] = INK_BLACK
        lev = np.clip(lev + 0.14 * self.dither, 0.0, 1.0)

        # 6. One small white highlight on the cornea, up and left of the centre
        gx, gy = math.sin(yaw) * math.cos(pitch), math.sin(pitch)
        pcx, pcy = GLOBE_CX + GLOBE_R * PUPIL_PROJ * gx, GLOBE_CY + GLOBE_R * PUPIL_PROJ * gy
        hcx, hcy = GLOBE_CX + 0.8 * (pcx - GLOBE_CX), GLOBE_CY + 0.8 * (pcy - GLOBE_CY)
        ri = GLOBE_R * math.sin(RHO_IRIS)                 # iris radius, in pixels
        hrx, hry = max(1.2 * CELL_W, 0.09 * ri), max(1.0 * CELL_H, 0.06 * ri)
        e1 = ((px - (hcx - 0.36 * ri)) / hrx) ** 2 + ((py - (hcy - 0.40 * ri)) / hry) ** 2
        hl1 = eye & (e1 < 1.0)
        tone[hl1], lev[hl1] = INK_WHITE, (1.0 - 0.4 * e1)[hl1]

        # 7. Compose: a dark face fading into black, the black slit, the globe in the opening
        vig = self.vignette
        skin_tone = np.where(skin_tone == INK_BLACK, INK_BLACK, INK_DARK)     # the face: a faint dark texture
        skin_tone = np.where(vig + 0.15 * self.dither < 0.22, INK_BLACK, skin_tone)
        skin_lev = skin_lev * (0.25 + 0.6 * vig)
        tone_all = np.where(eye, tone, np.where(slit, INK_BLACK, skin_tone))
        lev_all = np.where(eye, lev, skin_lev)
        n = len(self.ramp)
        idx = np.clip((lev_all * (n - 1) + 0.5).astype(np.int32), 1, n - 1)
        self.gid[...] = np.where(tone_all == INK_BLACK, self.ramp[0], self.ramp[idx])
        self.tone[...] = tone_all
        self.pupil_mask = eye & is_iris & (r < core)

        # the lid margin under the eye: where blood wells up, and where tears start
        mid = 0.5 * (y_up + y_lo)
        band = slit & ~eye & (py > mid)
        has = band.any(axis=0)
        first = np.argmax(band, axis=0)
        last = ROWS - 1 - np.argmax(band[::-1], axis=0)
        fallback = np.clip((y_lo / CELL_H).astype(np.int32) + 1, 0, ROWS - 1)
        self.band = band
        self.band_top = np.where(has, first, fallback).astype(np.int32)
        self.lid_row = np.clip(np.where(has, last + 1, fallback), 0, ROWS - 1).astype(np.int32)

        if self.leak > 0.0:
            self._draw_leak(t, slit, mid)
        if self.pool.max() > 0.03:
            self._draw_pool(t)
        self._draw_tears(t, eye)
        if glitch > 0.25:
            self._jolt(glitch)
        return self.char_lut[self.gid], INK_RGB[self.tone]

    def _dense(self, level) -> np.ndarray:
        """Glyph ids from the density ramp for levels 0..1: blood is drawn with the same glyphs as the eye."""
        n = len(self.ramp)
        return self.ramp[np.clip((np.asarray(level) * (n - 1) + 0.5).astype(np.int32), 1, n - 1)]

    def _draw_leak(self, t: float, slit: np.ndarray, mid: np.ndarray) -> None:
        """Before it opens: a red line glowing between the shut lids, pulsing with its heart."""
        dist = np.abs(self.py - mid) / CELL_H
        glow = (self.leak * (0.45 + 0.55 * self.beat) * (1.0 - smoothstep(0.0, 0.8, np.abs(self.u)))
                * np.exp(-(dist / 1.3) ** 2) * (0.85 + 0.15 * np.sin(self.px * 0.05 + 3.0 * t)))
        m = slit & (glow > 0.06)
        g = glow[m]
        self.tone[m] = np.select([g > 0.75, g > 0.45, g > 0.2], [RED_HOT, RED_BRIGHT, RED], RED_DEEP)
        self.gid[m] = self._dense(np.clip(0.2 + 0.8 * g + 0.1 * self.dither[m], 0.0, 1.0))

    def _draw_pool(self, t: float) -> None:
        """Blood welling up along the lower lid, from the eye's edge down."""
        pool = self.pool[None, :]
        rel = self.row_idx - self.band_top[None, :]
        height = np.maximum(1, self.lid_row - self.band_top)[None, :]
        m = self.band & (rel < np.ceil(pool * height - 0.35)) & (pool > 0.05)
        top = m & (rel == 0)
        tone = np.where(pool > 0.6, RED, RED_DEEP)
        tone = np.where(top & (pool > 0.75), RED_BRIGHT, tone)
        shine = top & (pool > 0.5) & (np.sin(self.col_idx * 0.7 + 3.0 * t) > 0.9)
        tone = np.where(shine, RED_HOT, tone)
        self.tone[m] = tone[m]
        self.gid[m] = self._dense(np.clip(0.4 + 0.5 * pool + 0.12 * self.dither, 0.0, 1.0))[m]

    def _draw_tears(self, t: float, eye: np.ndarray) -> None:
        """Each trail two cells wide (dense red glyphs) in a black channel, a bead at its head,
        beads sliding down it while it is fed; dried trails thin to dots and fade."""
        gid, tone, vig, dither = self.gid, self.tone, self.vignette, self.dither
        blank = self.ramp[0]
        trails = []
        for tear in self.tears:
            top = tear.row0 if tear.fork else int(self.lid_row[tear.col0]) - 1
            bot = min(int(tear.head), ROWS - 1)
            if bot < top:
                continue
            rows = np.arange(max(0, top), bot + 1)
            cols = tear.path[rows]
            wet = max(0.0, 1.0 - tear.dry)
            w = wet * (0.5 + 0.5 * np.exp(-(tear.head - rows) / 10.0)) * (0.55 + 0.45 * vig[rows, cols])
            wide = (wet > 0.35) & ((rows - rows[0] < 2 + 7 * tear.flow) | (tear.head - rows < 3) | (w > 0.55))
            trails.append((tear, rows, cols, wet, w, wide))
            if wet > 0.3:                            # dark edges, so the trail reads on the face
                for side in (cols - 1, cols + np.where(wide, 2, 1)):
                    ok = (side >= 0) & (side < COLS)
                    ok[ok] &= ~eye[rows[ok], side[ok]]
                    gid[rows[ok], side[ok]], tone[rows[ok], side[ok]] = blank, INK_BLACK
        for tear, rows, cols, wet, w, wide in trails:
            tn = np.select([w > 0.78, w > 0.42], [RED_BRIGHT, RED], RED_DEEP)
            if tear.flow > 0.3:                      # wet glints running down
                tn = np.where(np.sin(rows * 0.85 - t * 11.0 + tear.phase) > 0.94, RED_HOT, tn)
            g = self._dense(np.clip(0.35 + 0.6 * w + 0.12 * dither[rows, cols], 0.0, 1.0))
            ok = ~eye[rows, cols]
            if tear.dry > 1.5:                       # dried: a faint dotted line, then nothing
                g = np.full_like(g, G["."])
                ok &= rows % 2 == 0
            elif tear.dry > 1.0:
                g = np.full_like(g, G[":"])
            gid[rows[ok], cols[ok]], tone[rows[ok], cols[ok]] = g[ok], tn[ok]
            c2 = cols + 1
            ok2 = wide & (c2 < COLS)
            ok2[ok2] &= ~eye[rows[ok2], c2[ok2]]
            g2 = self._dense(np.clip(0.25 + 0.5 * w + 0.12 * dither[rows, np.minimum(c2, COLS - 1)], 0.0, 1.0))
            gid[rows[ok2], c2[ok2]] = g2[ok2]
            tone[rows[ok2], c2[ok2]] = np.minimum(tn, RED)[ok2]
            if tear.head < ROWS and wet > 0.2:       # the bead at the head
                hr = int(tear.head)
                hc = int(tear.path[hr])
                if not eye[hr, hc]:
                    gid[hr, hc] = G["O"] if tear.bulb > 0.8 else G["0"]
                    tone[hr, hc] = RED_BRIGHT if wet > 0.5 else RED_DEEP
                    if tear.bulb > 1.1 and hr + 1 < ROWS:
                        gid[hr + 1, hc], tone[hr + 1, hc] = G["."], RED
        for tear, row, _ in self.drops:
            rr = int(row)
            if 0 <= rr < ROWS and rr > tear.row0 + 1:
                cc = int(tear.path[rr])
                if not eye[rr, cc]:
                    gid[rr, cc], tone[rr, cc] = G["0"], RED_HOT
                    cu = int(tear.path[rr - 1])
                    if not eye[rr - 1, cu]:
                        gid[rr - 1, cu], tone[rr - 1, cu] = G["|"], RED_HOT

    def _jolt(self, glitch: float) -> None:
        """A heartbeat jolt: a few bands of glyphs knocked sideways, the same ones for the whole beat."""
        rng = np.random.default_rng(self.beat_n * 7919 + 13)
        gid, tone = self.gid, self.tone
        for _ in range(1 + int(2 * glitch)):
            r0 = int(rng.integers(0, ROWS - 1))
            r1 = min(ROWS, r0 + int(rng.integers(1, 4)))
            sh = int(rng.integers(1, 3)) * (1 if rng.random() < 0.5 else -1)
            gid[r0:r1] = np.roll(gid[r0:r1], sh, axis=1)
            tone[r0:r1] = np.roll(tone[r0:r1], sh, axis=1)
            edge = slice(0, sh) if sh > 0 else slice(COLS + sh, COLS)
            gid[r0:r1, edge] = self.ramp[0]
            tone[r0:r1, edge] = INK_BLACK

    def draw(self, surface: pygame.Surface, glitch: float) -> None:
        cid = self.tone.astype(np.int32) * self.n_glyphs + self.gid
        for y in range(CELL_H):
            self.image_cells[:, y] = self.ink_rows[y][cid]
        img = self.image
        if glitch > 0.5:                              # a faint grey echo on the strongest beats
            s, gh = CELL_W, self.ghost
            gh.fill(0)
            grey = np.where(img < 128, img, 0).astype(np.uint8)
            np.right_shift(grey[:, :-s], 2, out=gh[:, s:])
            np.maximum(img, gh, out=img)
        frame = pygame.image.frombuffer(img, (WIDTH, HEIGHT), "P")
        frame.set_palette(self.colours)
        surface.blit(frame, (0, 0))


# --------------------------------------------------------------------------
# Info column
# --------------------------------------------------------------------------
class BloodPanel(te.InfoPanel):
    """TrackEye's column, made to fit the smaller window: fonts kept readable, fewer rows."""

    def __init__(self, width: int, height: int) -> None:
        super().__init__(width, height)
        k = min(height / 888.0, width / 448.0)
        small = max(11, round(19 * k))
        self.pad = max(14, self.pad)
        self.f_big = te.segoe(te.LIGHT_FONT, max(26, round(54 * k)))
        self.f_val = te.segoe(te.GLYPH_FONT, small)
        self.f_lab = te.segoe(te.LIGHT_FONT, small)
        self.row_h = round(self.f_val.get_linesize() * 1.2)
        pw = (width - 2 * self.pad) // 4 * 4
        self.preview_size = (pw, pw * 3 // 4)

    def _camera(self, y: int, cam: Optional[te.FingerState]) -> int:
        if cam is not None:
            return super()._camera(y, cam)
        pw, ph = self.preview_size
        box = pygame.Rect(self.pad - 1, y, pw + 2, ph + 2)
        pygame.draw.rect(self.surf, te.DIM, box, 1)
        lines = ("Camera off.", "Press C to turn it on.")
        ty = box.centery - len(lines) * self.row_h // 2
        for i, line in enumerate(lines):
            self._text(self.f_lab, line, te.WHITE if i == 0 else te.GREY, midtop=(box.centerx, ty))
            ty += self.row_h
        return box.bottom

    def _gauge(self, y: int, label: str, value: str, frac: float, colour) -> int:
        x = self.pad
        lab = self._text(self.f_lab, label, te.GREY, topleft=(x, y))
        val = self._text(self.f_val, value, colour, topright=(self.w - x, y))
        x0, x1, ym = lab.right + 16, val.left - 16, lab.centery + 1
        pygame.draw.line(self.surf, te.DIM, (x0, ym), (x1, ym))
        if frac > 0.0:
            pygame.draw.line(self.surf, colour, (x0, ym), (x0 + round((x1 - x0) * frac), ym), 2)
        return y + self.row_h

    def draw(self, eye: BloodEye, cursor, client, lid_open: float, blinks: int, fps: float,
             cam: Optional[te.FingerState] = None) -> None:
        s, x = self.surf, self.pad
        s.fill(te.BG)
        pygame.draw.line(s, te.FAINT, (0, 0), (0, self.h))
        gap = round(self.row_h * 0.9)

        if cam is not None and cam.point is not None:
            head = f"Finger  ·  camera {cam.fps:.0f} fps"
        elif cam is None or cam.status == "off":
            head = "Mouse"
        elif cam.status == "starting":
            head = "Mouse  ·  camera starting"
        else:
            head = "Mouse  ·  no hand in view"
        y = self._text(self.f_lab, head, te.GREY, topleft=(x, self.pad)).bottom
        y = self._pair(y, self.f_big, f"{cursor[0]:.0f}", f"{cursor[1]:.0f}", "x", "y") + gap // 2
        y = self._camera(y, cam) + gap

        y = self._row(y, "Gaze", f"{math.degrees(eye.yaw):+.1f}°   {math.degrees(eye.pitch):+.1f}°")
        centre = 2.0 * GLOBE_R * math.sin(RHO_IRIS) * (CORE[0] + CORE[1] * eye.pupil_scale)
        y = self._row(y, "Centre", f"Ø {centre:.0f} px")
        y = self._row(y, "Eye", eye.eye_state())
        y = self._gauge(y, "Strain", f"{eye.strain * 100:.0f} %", eye.strain, EMBER if eye.crying else BLOOD)
        running = sum(tr.flow > 0.1 for tr in eye.tears)
        tears = f"{running} running · {len(eye.tears) - running} drying" if eye.tears else "none"
        y = self._row(y, "Tears", tears)
        mood = eye.mood()
        if cam is not None and cam.pinching:
            mood += "  ·  pinch"
        self._text(self.f_lab, "State", te.GREY, topleft=(x, y))
        self._text(self.f_val, mood, EMBER if eye.crying else (BLOOD if eye.tears else te.WHITE),
                   topright=(self.w - x, y))

        self._text(self.f_lab, f"{fps:.0f} fps  ·  {blinks} blinks  ·  {eye.wept} tears",
                   te.DIM, bottomleft=(x, self.h - self.pad))


# --------------------------------------------------------------------------
# Main loop (TrackEye's, with this eye and this column)
# --------------------------------------------------------------------------
T_RED, T_GREY, T_DIM, T_RESET = "\x1b[31m", "\x1b[37m", "\x1b[90m", "\x1b[0m"


def make_icon() -> pygame.Surface:
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    pygame.draw.ellipse(icon, (70, 70, 70), (1, 8, 30, 16))
    pygame.draw.circle(icon, (170, 12, 20), (16, 16), 7)
    pygame.draw.circle(icon, (0, 0, 0), (16, 16), 3)
    return icon


def status_line(cursor, eye: BloodEye, finger: bool) -> str:
    tag = "[FINGER]" if finger else "[MOUSE] "
    colour = T_RED if eye.crying else (T_DIM if eye.t_now < SEALED_S else T_GREY)
    return (f"\r\x1b[2K{colour}{tag} x={cursor[0]:04d} y={cursor[1]:04d}  |  {eye.eye_state()}  |  "
            f"strain={eye.strain * 100:3.0f}%  |  {eye.mood()}{T_RESET}")


def main() -> None:
    te.enable_ansi()
    if te.WINDOW_POS is None:
        os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
    else:
        os.environ["SDL_VIDEO_WINDOW_POS"] = f"{te.WINDOW_POS[0]},{te.WINDOW_POS[1]}"
    pygame.init()
    pygame.display.set_caption("Itachi")
    pygame.display.set_icon(make_icon())
    screen = pygame.display.set_mode((WIN_W, HEIGHT))
    screen.fill(te.BG)
    pygame.display.flip()
    hwnd = pygame.display.get_wm_info().get("window")
    eye = BloodEye()
    panel = BloodPanel(PANEL_W, HEIGHT)

    print(f"{T_RED}[ENGINE] Itachi :: crimson ASCII eye ({ROWS * COLS:,} glyphs){T_RESET}")
    print(f"{T_GREY}[SLEEP]  shut for {SEALED_S:.0f} s  |  stare into the pupil {DWELL_S:.0f} s and it bleeds{T_RESET}")
    finger = None if "--mouse" in sys.argv[1:] else te.FingerHook(panel.preview_size)
    print(f"{T_GREY}[CAMERA] Finger Hook: {'starting...' if finger else 'OFF (--mouse)'}  |  C turns it "
          f"{'off' if finger else 'on'}{T_RESET}")
    closing: Optional[threading.Thread] = None     # a camera being released in the background

    clock = pygame.time.Clock()
    t0 = last = time.perf_counter()
    next_log = next_panel = 0.0
    mouse = cursor = (0, 0)
    cam: Optional[te.FingerState] = None
    pinches_seen, mouse_held = 0, False
    blinks, prev_open, was_crying = 0, 0.02, False
    running = True
    try:
        while running:
            now = time.perf_counter()
            t, dt, last = now - t0, min(now - last, 0.1), now
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_c:
                    if finger is not None:              # camera off: released in the background, no stall
                        closing = threading.Thread(target=finger.close, name="camera-off", daemon=True)
                        closing.start()
                        finger, cam = None, None
                        sys.stdout.write(f"\r\x1b[2K{T_GREY}[CAMERA] OFF  |  C turns it back on{T_RESET}\n")
                    else:                               # camera on again, once the old one is let go
                        if closing is not None:
                            closing.join(2.0)
                        finger, pinches_seen = te.FingerHook(panel.preview_size), 0
                        sys.stdout.write(f"\r\x1b[2K{T_GREY}[CAMERA] starting...  |  C turns it off{T_RESET}\n")
                    next_panel = 0.0
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    eye.start_blink(t)
                    mouse_held = True
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    mouse_held = False
            client = te.client_geometry(hwnd)
            mouse = te.cursor_pos(mouse, client)
            cursor = mouse
            if finger is not None:
                cam = finger.poll()
                for msg in cam.messages:
                    sys.stdout.write(f"\r\x1b[2K{T_GREY}[CAMERA] Finger Hook: {msg}{T_RESET}\n")
                if cam.point is not None:
                    cursor = cam.point
                if cam.pinches > pinches_seen:
                    eye.start_blink(t)
                pinches_seen = cam.pinches
            eye.held = mouse_held or (cam is not None and cam.pinching)
            yaw, pitch, pupil, lid_open, threat = eye.update(t, dt, cursor, client)
            blinks += lid_open < 0.1 <= prev_open
            prev_open = lid_open
            glitch = eye.glitch_level(t)
            eye.render_frame(t, yaw, pitch, pupil, lid_open, threat, glitch)
            eye.draw(screen, glitch)
            if t >= next_panel:
                panel.draw(eye, cursor, client, lid_open, blinks, clock.get_fps(), cam)
                next_panel = t + 1.0 / 20.0
            screen.blit(panel.surf, (WIDTH, 0))
            pygame.display.flip()
            if eye.crying != was_crying:
                word = "it bleeds" if eye.crying else "the bleeding stops"
                sys.stdout.write(f"\r\x1b[2K{T_RED}[BLOOD] {word}{T_RESET}\n")
                was_crying = eye.crying
            if t >= next_log:
                sys.stdout.write(status_line(cursor, eye, cam is not None and cam.point is not None))
                sys.stdout.flush()
                next_log = t + 1.0 / 12.0
            clock.tick(FPS)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(T_RESET + "\n")
        if finger is not None:
            finger.close()
        if closing is not None:
            closing.join(2.0)
        pygame.quit()


if __name__ == "__main__":
    main()
