"""TrackEye: a close-up spherical ASCII eye that follows your index finger (webcam) or the mouse,
in black and white, with a live info column.

Run: py -3.12 trackEye.py           (Windows, Python 3.12, numpy + pygame)
     py -3.12 trackEye.py --mouse   (mouse only, the webcam stays off)

With opencv-python + mediapipe installed and hand_landmarker.task next to this file, the webcam
starts in the background: the eye looks at your finger while a hand is in view, at the mouse
otherwise, and a thumb-index pinch makes it blink. Without them it simply follows the mouse.
"""
from __future__ import annotations

import ctypes
import math
import os
import random
import sys
import threading
import time
from collections import deque
from ctypes import wintypes
from typing import List, NamedTuple, Optional, Tuple

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np
import pygame


# --------------------------------------------------------------------------
# Win32: DPI, screen size, cursor and client area in the same coordinate space
# --------------------------------------------------------------------------
class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


user32 = ctypes.windll.user32
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()


def screen_layout(cols: int, rows: int, eye_share: float):
    """Largest cells (aspect ~0.7) that keep the window inside the work area.
    Returns (cell width, cell height, client area position)."""
    enable_dpi_awareness()
    work, frame = wintypes.RECT(), wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)        # SPI_GETWORKAREA
    user32.AdjustWindowRectEx(ctypes.byref(frame), 0x00CA0000, False, 0)  # title bar + borders
    avail_w = (work.right - work.left) - (frame.right - frame.left)
    avail_h = (work.bottom - work.top) - (frame.bottom - frame.top)
    cw = max(7, int(avail_w * eye_share / cols))
    ch = max(10, min(avail_h // rows, math.ceil(cw / 0.7)))
    win_w, win_h = round(cols * cw / eye_share), rows * ch
    pos = (work.left - frame.left + max(0, (avail_w - win_w) // 2),
           work.top - frame.top + max(0, (avail_h - win_h) // 2))
    return cw, ch, pos


# --------------------------------------------------------------------------
# Grid and proportions (all framing settings live here)
# --------------------------------------------------------------------------
COLS, ROWS = 168, 74                      # 12,432 cells
EYE_SHARE = 0.75                          # share of the window width taken by the eye
CELL_W, CELL_H, WINDOW_POS = screen_layout(COLS, ROWS, EYE_SHARE)  # 8 x 12 px on a 1920 x 1080 screen
WIDTH, HEIGHT = COLS * CELL_W, ROWS * CELL_H  # eye area
PANEL_W = round(WIDTH * (1.0 - EYE_SHARE) / EYE_SHARE)  # info column on the right
WIN_W = WIDTH + PANEL_W
FPS = 60

EYE_CX = 0.50 * WIDTH                     # midpoint of the corner line
EYE_CY = 0.48 * HEIGHT
HALF_W = 0.445 * WIDTH                    # half-width of the almond (~89 % of the grid)
TILT = 0.050 * HEIGHT                     # the corner line slopes down to the right
UPPER_H = 0.300 * HEIGHT                  # upper lid height when fully open
LOWER_H = 0.240 * HEIGHT                  # lower lid height
LID_POW = 0.7                             # envelope max(0, 1-u^2)**0.7
UPPER_SKEW, LOWER_SKEW = -0.12, 0.10      # asymmetry (upper peak to the left, lower dip to the right)
FOLD = 0.75                               # closing fold, between the corner line (0) and the lower lid (1)
LID_MAX = 0.88

GLOBE_CX, GLOBE_CY = EYE_CX, EYE_CY + 0.01 * HEIGHT
GLOBE_R = 1.08 * HALF_W                   # projected globe radius, in pixels
IRIS_FRAC = 0.58                          # iris diameter / almond width
RHO_IRIS = math.asin(IRIS_FRAC * HALF_W / GLOBE_R)  # angular radius of the iris
PUPIL_FRAC = 0.46                         # pupil radius / iris radius at pupil_scale = 1
LIMBUS_HALF = 0.050                       # limbus half-thickness (in iris radii, ~2 cells)
# Depth: the iris is a flat disc on the limbus plane, seen through the cornea bulge
IRIS_PLANE = math.cos(RHO_IRIS)           # depth of the iris plane along the gaze axis (globe radii)
CORNEA_VIEW = 0.75                        # apparent depth after refraction (1 = no cornea)
PUPIL_PROJ = 1.0 - CORNEA_VIEW * (1.0 - IRIS_PLANE)  # pupil screen offset / surface offset
SHADOW_UP = 0.11                          # upper lid shadow reach (fraction of HEIGHT)
SHADOW_LO = 0.05                          # lower lid shadow reach
SIDE_FALLOFF = 1.6                        # how fast the globe darkens as it curves away (n_z power)
_L = np.array([-0.45, -0.55, 0.70])
LIGHT = _L / np.linalg.norm(_L)

GAZE_GAIN, GAZE_MAX, GAZE_RATE = 0.00115, 0.5, 12.0
PUPIL_MIN, PUPIL_MAX, PUPIL_RATE = 0.20, 1.12, 7.0
BLINK_FREQ, BLINK_CENTER, BLINK_WIDTH = 0.40, 0.86, 0.032
CLICK_BLINK = 0.26                        # manual blink duration (s)
THREAT_RISE, THREAT_FALL = 0.75, 0.40     # per second
BURST_PERIOD = 1.25                       # half the blink period

# Lids that follow the eye: looking down drags the upper lid down with the cornea, looking up
# lifts it; the highest point of each lid slides towards the gaze. Values are fractions of lid height.
LID_FOLLOW_DOWN, LID_FOLLOW_UP = 0.34, 0.16  # upper lid at pitch = +max / -max
LID_FOLLOW_LOWER = 0.14                      # lower lid drops when looking down
LID_PEAK_SHIFT = 0.16                        # lid apex shift towards the gaze (in u)
LID_JITTER = 0.04                            # slow random drift of both lids
SQUINT_UP, SQUINT_LO = 0.32, 0.38            # lid height lost at a full squint
SQUINT_GAP = (3.5, 9.0)                      # seconds between squints
SQUINT_LEN = (0.7, 1.8)                      # squint duration
SQUINT_DEPTH = (0.35, 1.0)                   # squint strength
SKIN_PULL_UP, SKIN_PULL_LO = 0.18, 0.12      # how far the skin follows the lid edge (fraction of HEIGHT)

# Black and white inks: black, dark background grey, mid grey (iris bundles, corners), white
INK_BLACK, INK_DARK, INK_GREY, INK_WHITE = 0, 1, 2, 3
PALETTE = np.array([(0, 0, 0), (46, 46, 46), (100, 100, 100), (240, 240, 240)], np.uint8)
GREYS = [(i, i, i) for i in range(256)]   # palette of the eye's 8-bit surface
RAMP = " .:-=+*#%@A&8$"

# Segoe UI (the Windows font), for the glyphs and the info column
FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
GLYPH_FONT = "segoeui.ttf"                # Segoe UI
LIGHT_FONT = "segoeuil.ttf"               # Segoe UI Light


# --------------------------------------------------------------------------
# Numeric helpers
# --------------------------------------------------------------------------
def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


_LATTICES: dict = {}


def value_noise(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    lat = _LATTICES.get(seed)
    if lat is None:
        lat = _LATTICES[seed] = np.random.default_rng(seed).random((256, 256)).astype(np.float32)
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = x - x0, y - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    xi, yi = x0.astype(np.int64) & 255, y0.astype(np.int64) & 255
    xj, yj = (xi + 1) & 255, (yi + 1) & 255
    a, b, c, d = lat[yi, xi], lat[yi, xj], lat[yj, xi], lat[yj, xj]
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy


def fbm(x, y, seed: int, octaves: int = 4) -> np.ndarray:
    total, amp, norm = 0.0, 1.0, 0.0
    for o in range(octaves):
        f = 2.0 ** o
        total = total + amp * value_noise(x * f + 17.3 * o, y * f - 9.1 * o, seed + o)
        norm += amp
        amp *= 0.5
    return total / norm


def to_uniform(v: np.ndarray) -> np.ndarray:
    """Normalised rank in [0, 1]: a threshold reads as a fraction of the area."""
    ranks = np.empty(v.size, np.float32)
    ranks[np.argsort(v, axis=None)] = np.linspace(0.0, 1.0, v.size, dtype=np.float32)
    return ranks.reshape(v.shape)


def cell_hash(n: float) -> float:
    return (math.sin(n * 12.9898 + 78.233) * 43758.5453) % 1.0


def build_iris_texture(size: int = 512, seed: int = 7) -> Tuple[np.ndarray, np.ndarray]:
    """Off-white iris with ~18 irregular bundles streaked with fine fibres.
    Returns (bundle ink, luminance) as float32, radius 1 = limbus."""
    lin = (np.arange(size, dtype=np.float32) + 0.5) / size * 2.0 - 1.0
    X, Y = np.meshgrid(lin, lin)
    r, a = np.hypot(X, Y), np.arctan2(Y, X)
    rng = np.random.default_rng(seed)
    wob = fbm(X * 5 + 3, Y * 5 - 2, seed + 3, 3)
    n = 18
    centers = np.linspace(-math.pi, math.pi, n, endpoint=False) + rng.uniform(-0.13, 0.13, n)
    red = np.zeros_like(r)
    for i in range(n):
        width = rng.uniform(0.07, 0.19)
        r0, r1 = rng.uniform(0.08, 0.26), rng.uniform(0.70, 0.97)
        depth, curl = rng.uniform(0.7, 1.0), rng.uniform(-0.3, 0.3)
        da = (a - centers[i] - curl * (r - r0) - 0.25 * (wob - 0.5) + math.pi) % (2 * math.pi) - math.pi
        taper = 0.75 + 0.45 * np.clip((r - r0) / (r1 - r0), 0.0, 1.0)  # the bundle widens towards the limbus
        prof = np.exp(-(da / (width * taper)) ** 4)
        rad = smoothstep(r0 - 0.04, r0 + 0.07, r) * (1.0 - smoothstep(r1 - 0.16, r1, r))
        red = np.maximum(red, prof * rad * depth)
    fine = 0.5 + 0.5 * np.sin(a * 150.0 + 9.0 * wob)
    red *= 0.75 + 0.25 * fine
    thin = np.clip((np.sin(a * 97.0 + 6.0 * wob) - 0.92) / 0.08, 0.0, 1.0)
    red = np.maximum(red, 0.6 * thin * smoothstep(0.15, 0.35, r) * (1.0 - smoothstep(0.7, 0.92, r)))
    lum = 0.86 + 0.16 * fbm(X * 9, Y * 9, seed + 9, 3) - 0.22 * smoothstep(0.8, 1.0, r)
    return red.astype(np.float32), np.clip(lum, 0, 1).astype(np.float32)


# --------------------------------------------------------------------------
# Glyph atlas
# --------------------------------------------------------------------------
def segoe(file: str, size: int) -> pygame.font.Font:
    path = os.path.join(FONT_DIR, file)
    return pygame.font.Font(path, size) if os.path.exists(path) else pygame.font.SysFont("segoeui", size)


def build_atlas() -> Tuple[np.ndarray, list]:
    """Coverage masks (n, CELL_H, CELL_W) uint8 in Segoe UI. Glyphs wider than a cell
    are squeezed; all are centred on a shared baseline."""
    font = segoe(GLYPH_FONT, CELL_H + 1)
    chars = [chr(c) for c in range(32, 127)]
    atlas = np.zeros((len(chars), CELL_H, CELL_W), np.uint8)
    oy = (CELL_H - 2) - font.get_ascent()
    for i, ch in enumerate(chars):
        surf = font.render(ch, True, (255, 255, 255))           # 32-bit, coverage in alpha
        if surf.get_width() > CELL_W:
            surf = pygame.transform.smoothscale(surf, (CELL_W, surf.get_height()))
        a = pygame.surfarray.array_alpha(surf).T
        h, w = a.shape
        ox = (CELL_W - w) // 2
        sx0, dx0 = max(0, -ox), max(0, ox)
        sy0, dy0 = max(0, -oy), max(0, oy)
        cw, ch_ = min(w - sx0, CELL_W - dx0), min(h - sy0, CELL_H - dy0)
        if cw > 0 and ch_ > 0:
            atlas[i, dy0:dy0 + ch_, dx0:dx0 + cw] = a[sy0:sy0 + ch_, sx0:sx0 + cw]
    return atlas, chars


# --------------------------------------------------------------------------
# The eye
# --------------------------------------------------------------------------
class TrackEye:
    def __init__(self) -> None:
        self.yaw = self.pitch = 0.0
        self.pupil_scale = 1.0
        self.threat = 0.0
        self.overdrive = False
        self.blink_t0 = -10.0
        self.clicking = False
        self.target_yaw = self.target_pitch = 0.0
        self.pupil_screen = (0.0, 0.0)            # projected pupil centre, screen coordinates
        self.cursor_pupil_px = 0.0
        # lid life: random squints and a slow drift, independent of the blink
        self.rng = random.Random()
        self.squint = self.squint_amp = self.squint_len = 0.0
        self.squint_t0, self.squint_next = -10.0, self.rng.uniform(2.0, 5.0)
        self.lid_phase = [self.rng.uniform(0.0, 2.0 * math.pi) for _ in range(6)]
        self.lid_drift = (0.0, 0.0, 0.0)
        self.opening = 1.0                        # current opening / full opening, at the centre

        atlas, chars = build_atlas()
        self.n_glyphs = len(chars)
        self.char_lut = np.array(chars, dtype="<U1")
        cov = atlas.reshape(len(chars), -1).mean(axis=1)
        # coverage x grey level for each ink, laid out as (ink*glyph, CELL_H, CELL_W)
        levels = PALETTE[:, 0].astype(np.uint16)
        self.ink_atlas = ((atlas.astype(np.uint16)[None] * levels[:, None, None, None]) >> 8) \
            .astype(np.uint8).reshape(len(PALETTE) * len(chars), CELL_H, CELL_W)
        self.ink_rows = [np.ascontiguousarray(self.ink_atlas[:, y]) for y in range(CELL_H)]
        self.ramp = np.array(sorted((ord(c) - 32 for c in RAMP), key=lambda i: cov[i]), np.int16)
        self.gid_bar, self.gid_I = ord("|") - 32, ord("I") - 32
        self.gid_dash, self.gid_eq = ord("-") - 32, ord("=") - 32

        cols, rows = np.meshgrid(np.arange(COLS), np.arange(ROWS))
        self.px = ((cols + 0.5) * CELL_W).astype(np.float32)
        self.py = ((rows + 0.5) * CELL_H).astype(np.float32)
        self.row_idx, self.col_idx = rows, cols
        hsh = np.sin(cols * 12.9898 + rows * 78.233) * 43758.5453
        self.dither = (hsh - np.floor(hsh) - 0.5).astype(np.float32)  # fixed grain, does not flicker

        self._build_lids()
        self._build_sphere()
        self._build_skin()
        self.iris_red, self.iris_lum = build_iris_texture()

        self.gid = np.zeros((ROWS, COLS), np.int16)
        self.tone = np.zeros((ROWS, COLS), np.int8)
        self.image = np.zeros((HEIGHT, WIDTH), np.uint8)
        self.image_cells = self.image.reshape(ROWS, CELL_H, COLS, CELL_W)
        self.ghost = np.zeros_like(self.image)

    # -- fixed geometry -----------------------------------------------------
    def _build_lids(self) -> None:
        u = (self.px - EYE_CX) / HALF_W
        self.u = u
        self.in_span = np.abs(u) < 1.0
        base = np.maximum(0.0, 1.0 - u * u) ** LID_POW
        # rest pose, one value per column: the skin texture is laid out on it
        self.u_col = u[0]
        self.y0_col = EYE_CY + TILT * self.u_col
        self.y_up_rest, self.y_lo_rest, self.y_fold_rest = self._lid_curves(1.0, 1.0, 0.0)
        # black lid-edge bands (2 to 4 rows where thickest), ragged outline
        col_noise = fbm(self.px / 40.0, np.zeros_like(self.px) + 3.3, 41, 3)
        jit = self.dither * 0.9 * CELL_H
        self.th_up = CELL_H * (1.0 + 2.8 * base) * (0.75 + 0.5 * col_noise) + jit
        self.th_up_out = CELL_H * (0.4 + 1.2 * base) * (0.6 + 0.8 * col_noise) - jit * 0.5
        self.th_lo = CELL_H * (0.8 + 1.6 * base) * (1.25 - 0.5 * col_noise) + jit
        self.th_lo_out = CELL_H * (0.3 + 0.8 * base) * (0.7 + 0.6 * col_noise)
        self.corner = smoothstep(0.55, 1.0, np.abs(u))

    def _lid_curves(self, up_f: float, lo_f: float, shift: float):
        """Upper edge, lower edge and closing fold per column. up_f / lo_f scale each lid's
        height, shift slides both apexes sideways while the corners stay put."""
        u = self.u_col
        span = np.maximum(0.0, 1.0 - u * u)
        uw = u - shift * span
        base = np.maximum(0.0, 1.0 - uw * uw) ** LID_POW
        env_up = base * (1.0 + UPPER_SKEW * uw)
        env_lo = base * (1.0 + LOWER_SKEW * uw)
        y_up = self.y0_col - UPPER_H * up_f * env_up
        y_lo = self.y0_col + LOWER_H * lo_f * env_lo
        y_fold = self.y0_col + FOLD * LOWER_H * lo_f * env_lo
        return y_up, y_lo, y_fold

    def _lid_pose(self, yaw: float, pitch: float):
        """Lid heights from the gaze (lids ride on the cornea), the squint and a slow drift."""
        pn, yn = pitch / GAZE_MAX, yaw / GAZE_MAX
        up_f = 1.0 - (LID_FOLLOW_DOWN if pn > 0.0 else LID_FOLLOW_UP) * pn
        lo_f = 1.0 + LID_FOLLOW_LOWER * pn
        d_up, d_lo, d_shift = self.lid_drift
        up_f *= (1.0 - SQUINT_UP * self.squint) * (1.0 + d_up)
        lo_f *= (1.0 - SQUINT_LO * self.squint) * (1.0 + d_lo)
        return self._lid_curves(up_f, lo_f, LID_PEAK_SHIFT * yn + d_shift)

    def _skin_at(self, d_up: np.ndarray, d_lo: np.ndarray):
        """Skin texture dragged by the lid edges: rows near a lid move with it, far rows stay."""
        py = self.py
        above = py < self.y_fold_rest
        pull_up = d_up * np.exp(-np.maximum(0.0, self.y_up_rest - py) / (SKIN_PULL_UP * HEIGHT))
        pull_lo = d_lo * np.exp(-np.maximum(0.0, py - self.y_lo_rest) / (SKIN_PULL_LO * HEIGHT))
        shift = np.where(above, pull_up, pull_lo) / CELL_H
        src = np.clip(np.rint(self.row_idx - shift), 0, ROWS - 1).astype(np.intp)
        return self.skin_tone[src, self.col_idx], self.skin_lev[src, self.col_idx]

    def _build_sphere(self) -> None:
        x = (self.px - GLOBE_CX) / GLOBE_R
        y = (self.py - GLOBE_CY) / GLOBE_R
        rr = x * x + y * y
        self.sphere = rr < 1.0
        self.nx, self.ny = x, y
        self.nz = np.sqrt(np.clip(1.0 - rr, 0.0, 1.0))
        ndl = self.nx * LIGHT[0] + self.ny * LIGHT[1] + self.nz * LIGHT[2]
        self.shade = np.clip(0.30 + 0.85 * ndl, 0.0, 1.0).astype(np.float32)
        self.curve = (0.30 + 0.70 * self.nz ** SIDE_FALLOFF).astype(np.float32)  # surface turning away

    def _build_skin(self) -> None:
        px, py, u = self.px, self.py, self.u
        n_big = to_uniform(fbm(px / 95.0, py / 70.0, 11, 4))
        n_fine = to_uniform(fbm(px / 26.0, py / 20.0, 23, 3))
        n_mix = 0.62 * n_big + 0.38 * n_fine
        uc = np.clip(u, -1.4, 1.4)
        base = np.maximum(0.0, 1.0 - uc * uc) ** LID_POW
        y0 = EYE_CY + TILT * uc
        d_lo = (py - (y0 + LOWER_H * base * (1 + LOWER_SKEW * uc))) / HEIGHT
        d_up = ((y0 - UPPER_H * base * (1 + UPPER_SKEW * uc)) - py) / HEIGHT
        below, above = d_lo > 0, d_up > 0
        lid = ~below & ~above
        warp = 0.04 * (n_big - 0.5)
        folds_lo = np.sin((d_lo + warp) * 2 * math.pi * 8.0)
        folds_up = np.sin((d_up + warp) * 2 * math.pi * 5.0)
        corner = smoothstep(0.55, 1.1, np.abs(u))
        near_lo = np.exp(-((d_lo - 0.08) / 0.09) ** 2)
        # oblique cluster under the left corner
        ax = np.array([1.0, -0.62]) / math.hypot(1.0, -0.62)
        rx, ry = px - 0.14 * WIDTH, py - 0.80 * HEIGHT
        along, across = rx * ax[0] + ry * ax[1], -rx * ax[1] + ry * ax[0]
        blob = np.exp(-(along / (0.17 * WIDTH)) ** 2 - (across / (0.07 * HEIGHT)) ** 2)

        s_lo = n_mix + 0.16 * folds_lo + 0.22 * near_lo * (0.4 + 0.6 * corner) + 0.5 * blob
        s_up = n_mix + 0.10 * folds_up + 0.18 * corner * np.exp(-(d_up / 0.12) ** 2)

        tone = np.zeros((ROWS, COLS), np.int8)
        lev = np.zeros((ROWS, COLS), np.float32)
        dark = (below & (s_lo > 0.40)) | (above & (s_up > 0.40)) | (lid & (n_mix > 0.45))
        crim = (below & (n_fine > 0.93) & (s_lo > 0.6)) | (above & (n_fine > 0.95) & (s_up > 0.55))
        white = (below & (s_lo > 0.86)) | (above & (s_up > 0.93)) | (lid & (n_mix > 0.90))
        tone[dark], lev[dark] = INK_DARK, (0.45 + 0.5 * n_fine)[dark]
        tone[crim], lev[crim] = INK_GREY, 0.55
        tone[white], lev[white] = INK_WHITE, (0.80 + 0.2 * n_fine)[white]
        self.skin_tone, self.skin_lev = tone, lev

    # -- state -------------------------------------------------------------
    def start_blink(self, t: float) -> None:
        self.blink_t0 = t

    def manual_blink(self, t: float) -> float:
        tau = t - self.blink_t0
        self.clicking = 0.0 <= tau < CLICK_BLINK
        if not self.clicking:
            return 0.0
        return float(min(1.0, 1.7 * math.sin(math.pi * tau / CLICK_BLINK)))

    def update(self, t: float, dt: float, cursor, client):
        """cursor = screen (x, y); client = (x0, y0, sx, sy) client-area origin and scale."""
        cx0, cy0, sx, sy = client
        dx = cursor[0] - (cx0 + GLOBE_CX * sx)
        dy = cursor[1] - (cy0 + GLOBE_CY * sy)
        k = -math.expm1(-GAZE_RATE * dt)
        self.target_yaw = float(np.clip(dx * GAZE_GAIN, -GAZE_MAX, GAZE_MAX))
        self.target_pitch = float(np.clip(dy * GAZE_GAIN, -GAZE_MAX, GAZE_MAX))
        self.yaw += (self.target_yaw - self.yaw) * k
        self.pitch += (self.target_pitch - self.pitch) * k

        # projected pupil centre: R_y(yaw) @ R_x(-pitch) @ (0, 0, 1), pulled in by the iris depth
        gx, gy = math.sin(self.yaw) * math.cos(self.pitch), math.sin(self.pitch)
        ppx = cx0 + (GLOBE_CX + GLOBE_R * PUPIL_PROJ * gx) * sx
        ppy = cy0 + (GLOBE_CY + GLOBE_R * PUPIL_PROJ * gy) * sy
        self.pupil_screen = (ppx, ppy)
        self.cursor_pupil_px = math.hypot(cursor[0] - ppx, cursor[1] - ppy)
        d = self.cursor_pupil_px / (HALF_W * sx)
        target = PUPIL_MIN + (PUPIL_MAX - PUPIL_MIN) * float(smoothstep(0.05, 0.45, d))
        self.pupil_scale += (target - self.pupil_scale) * -math.expm1(-PUPIL_RATE * dt)

        near = 1.0 - float(smoothstep(0.08, 0.30, d))
        self.threat = min(1.0, max(0.0, self.threat + dt * (THREAT_RISE * near - THREAT_FALL * (1 - near))))
        if self.threat >= 1.0:
            self.overdrive = True

        self._update_lid_life(t, dt)

        phase = (t * BLINK_FREQ) % 1.0
        base_open = LID_MAX * (1.0 - math.exp(-(((phase - BLINK_CENTER) / BLINK_WIDTH) ** 2)))
        manual = self.manual_blink(t)
        lid_open = float(np.clip(base_open * (1.0 - manual), 0.02, LID_MAX))
        return self.yaw, self.pitch, self.pupil_scale, lid_open, self.threat

    def _update_lid_life(self, t: float, dt: float) -> None:
        """Random squints (smooth in, hold, smooth out) and a slow drift of both lids."""
        if t >= self.squint_next:
            self.squint_t0 = t
            self.squint_len = self.rng.uniform(*SQUINT_LEN)
            self.squint_amp = self.rng.uniform(*SQUINT_DEPTH)
            self.squint_next = t + self.squint_len + self.rng.uniform(*SQUINT_GAP)
        tau = t - self.squint_t0
        env = 0.0
        if 0.0 <= tau <= self.squint_len:
            env = float(smoothstep(0.0, 0.25, tau) * (1.0 - smoothstep(self.squint_len - 0.35, self.squint_len, tau)))
        self.squint += (self.squint_amp * env - self.squint) * -math.expm1(-10.0 * dt)
        p = self.lid_phase
        wave = [0.6 * math.sin(0.71 * t + p[2 * i]) + 0.4 * math.sin(1.93 * t + p[2 * i + 1]) for i in range(3)]
        self.lid_drift = (LID_JITTER * wave[0], LID_JITTER * 0.8 * wave[1], LID_JITTER * wave[2])

    def glitch_level(self, t: float) -> float:
        """OVERDRIVE bursts: every 1.25 s, every other one lands on the lid closure."""
        if not self.overdrive:
            return 0.0
        s = (t - BLINK_CENTER / BLINK_FREQ) / BURST_PERIOD
        k = math.floor(s + 0.5)
        off = (s - k) * BURST_PERIOD
        dur = 0.2 + 0.3 * cell_hash(k)
        if abs(off) > dur * 0.5:
            return 0.0
        return (0.45 + 0.55 * cell_hash(k * 7 + 3)) * (0.55 + 0.45 * cell_hash(k * 131 + math.floor(t * 24)))

    # -- render --------------------------------------------------------------
    def render_frame(
        self,
        t: float,
        yaw: float,
        pitch: float,
        pupil_scale: float,
        lid_open: float,
        threat: float,
        glitch: float = 0.0,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Renders the eye (74 x 168): a character grid and a uint8 RGB grid."""
        px, py = self.px, self.py

        # 1. Eyelids: corners fixed on screen, edges posed by the gaze, squint and drift
        y_up_open, y_lo_open, y_fold = self._lid_pose(yaw, pitch)
        k = lid_open / LID_MAX
        y_up = y_fold + (y_up_open - y_fold) * k
        y_lo = y_lo_open + (y_fold - y_lo_open) * 0.25 * (1.0 - k)
        c = COLS // 2
        self.opening = float((y_lo[c] - y_up[c]) / (UPPER_H + LOWER_H))
        skin_tone, skin_lev = self._skin_at(y_up_open - self.y_up_rest, y_lo_open - self.y_lo_rest)
        slit = self.in_span & (py > y_up - self.th_up_out) & (py < y_lo + self.th_lo_out)
        eye = self.in_span & (py > y_up + self.th_up) & (py < y_lo - self.th_lo) & self.sphere

        # 2. Globe: q = R_x(pitch) @ R_y(-yaw) @ n
        cyw, syw, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
        nx, ny, nz = self.nx, self.ny, self.nz
        a = cyw * nx - syw * nz
        dz = syw * nx + cyw * nz
        qx, qy, qz = a, cp * ny - sp * dz, sp * ny + cp * dz
        r_s = np.arctan2(np.hypot(qx, qy), qz) / RHO_IRIS   # on the sphere: 1 = limbus

        # Depth of the socket: each lid shades the ball below/above it, so the narrow corners
        # sink into shadow; the ball also darkens as its surface turns away from the viewer.
        d_up = np.maximum(0.0, py - (y_up + self.th_up))
        d_lo = np.maximum(0.0, (y_lo - self.th_lo) - py)
        occl = (-np.expm1(-d_up / (SHADOW_UP * HEIGHT))) ** 0.8 * (-np.expm1(-d_lo / (SHADOW_LO * HEIGHT))) ** 0.6
        light = self.shade * np.minimum(1.0, 0.22 + 1.05 * occl * self.curve)  # bright middle, deep sides

        # 3. Iris: a flat disc on the limbus plane, behind the cornea. Each screen ray enters
        #    the bulge at q and travels along d = M @ (0, 0, -1) down to the plane qz = IRIS_PLANE,
        #    so the iris slides against the limbus when the eye turns.
        t_ray = CORNEA_VIEW * np.maximum(0.0, qz - IRIS_PLANE) / max(1e-3, cp * cyw)
        ix, iy = qx + t_ray * syw, qy + t_ray * sp * cyw
        r = np.hypot(ix, iy) / math.sin(RHO_IRIS)
        ang = np.arctan2(iy, ix)
        rp = PUPIL_FRAC * pupil_scale
        warp_zone = np.clip((1.0 - r) / max(1e-3, 1.0 - rp), 0.0, 1.0)
        r_warp = np.clip(r * (1.0 + warp_zone * (1.0 / max(0.48, pupil_scale) - 1.0) * 0.52), 0.0, 1.0)
        iu = ((0.5 + 0.5 * np.cos(ang) * r_warp) * 511.0).astype(np.int32)
        iv = ((0.5 + 0.5 * np.sin(ang) * r_warp) * 511.0).astype(np.int32)
        tex_red, tex_lum = self.iris_red[iv, iu], self.iris_lum[iv, iu]
        grain = (0.28 * np.sin(34.0 * ang + 1.6 * np.sin(24.0 * r))
                 + 0.18 * np.cos(57.0 * ang - 16.0 * r)
                 + 0.12 * np.sin(32.0 * r - 11.0 * ang))
        iris_red = tex_red + 0.22 * grain * smoothstep(0.25, 0.6, tex_red)
        iris_b = tex_lum * light * (1.0 + 0.22 * grain) * (1.0 - 0.3 * np.exp(-((r - rp - 0.05) / 0.05) ** 2))

        # 4. Sclera: off-white, darker and sparser in the corners and under the upper lid.
        #    Vessels are drawn on the globe, so they bunch up where the ball curves away.
        vn = value_noise(qx * 7.0 + qz * 3.0 + 40.0, qy * 7.0 - qz * 2.0 + 40.0, 5)
        ridge = 1.0 - np.abs(2.0 * value_noise(qx * 4.5 + qz * 2.2 + 11.0, qy * 4.5 - qz * 1.6 + 7.0, 15) - 1.0)
        vessel = ridge > 0.955 - 0.05 * self.corner
        scl_b = light * (0.95 + 0.25 * (vn - 0.5))
        scl_red = 0.6 * self.corner + 0.45 * (1.0 - occl) + vessel + 0.2 * threat

        is_iris = r_s < 1.0
        b = np.where(is_iris, iris_b, scl_b)
        red = np.where(is_iris, iris_red, scl_red)

        # 5. Limbus: crisp black ring on the sphere
        b = b * smoothstep(LIMBUS_HALF, LIMBUS_HALF + 0.05, np.abs(r_s - 1.0))

        # 6. Soft-edged pupil, thin grey rim when strongly contracted
        pupil_a = smoothstep(rp - 0.025, rp + 0.025, r)
        b = b * pupil_a
        rim = (1.0 - smoothstep(0.35, 0.6, pupil_scale)) * np.exp(-((r - rp - 0.04) / 0.03) ** 2)
        red = np.maximum(red, rim * 1.2)
        pupil = eye & is_iris & (r < rp)

        # 7. Inks by threshold, density from the ramp
        tone = np.zeros((ROWS, COLS), np.int8)
        tone[b >= 0.10] = INK_DARK
        tone[b >= 0.28] = INK_GREY
        tone[(b >= 0.50) & (red < 0.5)] = INK_WHITE
        lev = np.clip(b + 0.14 * self.dither, 0.0, 1.0)

        # 8. Corneal highlights, up and left of the apparent pupil centre. They sit on the
        #    cornea, in front of the iris, so they lag behind the pupil when the eye turns.
        gx, gy = math.sin(yaw) * math.cos(pitch), math.sin(pitch)
        pcx, pcy = GLOBE_CX + GLOBE_R * PUPIL_PROJ * gx, GLOBE_CY + GLOBE_R * PUPIL_PROJ * gy
        hcx, hcy = GLOBE_CX + 0.8 * (pcx - GLOBE_CX), GLOBE_CY + 0.8 * (pcy - GLOBE_CY)
        pr = GLOBE_R * math.sin(RHO_IRIS) * rp
        hrx, hry = min(24.0, max(8.0, 0.22 * pr)), min(16.0, max(7.0, 0.17 * pr))
        e1 = ((px - (hcx - 0.25 * pr - 3)) / hrx) ** 2 + ((py - (hcy - 0.28 * pr - 3)) / hry) ** 2
        e2 = ((px - (hcx + 0.42 * pr)) / (1.4 * hrx)) ** 2 + ((py - (hcy + 0.34 * pr)) / (1.2 * hry)) ** 2
        hl1 = eye & (e1 < 1.0)
        hl2 = eye & (e2 < 1.0) & ~hl1 & (self.dither > 0.0)
        tone[hl2], lev[hl2] = INK_DARK, 0.45
        tone[hl1], lev[hl1] = INK_WHITE, (1.0 - 0.45 * e1)[hl1]

        # 9. Compose: skin, black slit, globe inside the opening
        tone_all = np.where(eye, tone, np.where(slit, INK_BLACK, skin_tone))
        lev_all = np.where(eye, lev, skin_lev)
        n = len(self.ramp)
        idx = np.clip((lev_all * (n - 1) + 0.5).astype(np.int32), 1, n - 1)
        self.gid[...] = np.where(tone_all == INK_BLACK, self.ramp[0], self.ramp[idx])
        self.tone[...] = tone_all
        self.pupil_mask = pupil

        if glitch > 0.0:
            self._glitch(t, glitch, ~(eye | slit))
        return self.char_lut[self.gid], PALETTE[self.tone]

    def _glitch(self, t: float, glitch: float, skin: np.ndarray) -> None:
        rng = np.random.default_rng(int(t * 24.0) & 0xFFFFFFFF)
        gid, tone = self.gid, self.tone
        # bright lines across the pupil
        rows = np.flatnonzero(self.pupil_mask.any(axis=1))
        if rows.size:
            for row in rng.choice(rows, size=min(rows.size, 1 + int(2 * glitch)), replace=False):
                m = self.pupil_mask[row] & (rng.random(COLS) < 0.8)
                gid[row, m] = self.gid_dash if rng.random() < 0.5 else self.gid_eq
                tone[row, m] = INK_WHITE
        # vertical streaks on the skin, mostly at the bottom
        starts = np.full(COLS, ROWS)
        cols = rng.integers(0, COLS, 4 + int(16 * glitch))
        starts[cols] = (ROWS * (0.45 + 0.5 * rng.random(cols.size) ** 0.5)).astype(int)
        streak = (self.row_idx >= starts[None, :]) & skin & (rng.random((ROWS, COLS)) < 0.85)
        gid[streak] = np.where(self.row_idx[streak] % 2 == 0, self.gid_bar, self.gid_I)
        tone[streak] = np.where(self.dither[streak] > -0.15, INK_WHITE, INK_GREY)
        # horizontal bands: glyphs and colours shifted together
        for _ in range(2 + int(4 * glitch)):
            r0 = int(rng.integers(0, ROWS - 1))
            r1 = min(ROWS, r0 + int(rng.integers(1, 5)))
            sh = int(rng.integers(2, 4 + int(16 * glitch))) * (1 if rng.random() < 0.5 else -1)
            gid[r0:r1] = np.roll(gid[r0:r1], sh, axis=1)
            tone[r0:r1] = np.roll(tone[r0:r1], sh, axis=1)
            edge = slice(0, sh) if sh > 0 else slice(COLS + sh, COLS)
            gid[r0:r1, edge] = self.ramp[0]
            tone[r0:r1, edge] = INK_BLACK

    def draw(self, surface: pygame.Surface, glitch: float) -> None:
        """Copies each glyph's grey mask into the 8-bit (H, W) image buffer, adds the offset
        echoes during bursts, then transfers the buffer in a single surface operation."""
        cid = self.tone.astype(np.int32) * self.n_glyphs + self.gid
        for y in range(CELL_H):
            self.image_cells[:, y] = self.ink_rows[y][cid]
        img = self.image
        if glitch > 0.0:
            s = CELL_W * (2 if glitch > 0.6 else 1)
            gh = self.ghost
            gh.fill(0)
            np.right_shift(img[:, :-s], 1, out=gh[:, s:])               # echo to the right, half intensity
            np.maximum(gh[:, :-s], img[:, s:] >> 2, out=gh[:, :-s])    # fainter echo to the left
            np.maximum(img, gh, out=img)
        frame = pygame.image.frombuffer(img, (WIDTH, HEIGHT), "P")
        frame.set_palette(GREYS)
        surface.blit(frame, (0, 0))


# --------------------------------------------------------------------------
# Finger hook: the webcam tracker (tracking.py) in a background thread
# --------------------------------------------------------------------------
PREVIEW_GREYS = [(i, i, i) for i in range(256)]


class FingerState(NamedTuple):
    status: str                     # "starting", "on" or "off"
    point: Optional[Tuple[int, int]]  # finger on the screen, None when no hand is in view
    pinches: int                    # pinches since the start (each new one blinks)
    pinching: bool
    fps: float                      # camera + detection rate
    preview: Optional[np.ndarray]   # small grey camera image with the hand drawn on it
    messages: List[str]             # status changes for the terminal


class FingerHook:
    """Runs FingerTracker (tracking.py) in its own thread, so the eye keeps 60 FPS while
    the camera and MediaPipe work at their own pace. The main loop polls the latest state."""

    def __init__(self, preview_size: Optional[Tuple[int, int]]) -> None:
        self.preview_size = preview_size
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._status, self._messages = "starting", []
        self._point, self._pinches, self._pinching, self._fps, self._preview = None, 0, False, 0.0, None
        self._thread = threading.Thread(target=self._run, name="finger-hook", daemon=True)
        self._thread.start()

    def _say(self, status: str, message: str) -> None:
        with self._lock:
            self._status = status
            self._messages.append(message)

    def _run(self) -> None:
        try:
            import tracking                       # OpenCV + MediaPipe are only loaded here
            tracker = tracking.FingerTracker()
        except Exception as exc:                  # package missing, no model, no camera...
            self._say("off", f"OFF ({exc})  |  following the mouse")
            return
        self._say("on", "ON  |  the eye follows your index finger  |  pinch = blink")
        try:
            while not self._stop.is_set():
                frame = tracker.step(draw=False)
                if frame is None:
                    self._say("off", "camera stopped  |  following the mouse")
                    break
                preview = self._preview_image(tracking, tracker, frame) if self.preview_size else None
                with self._lock:
                    self._point = tracker.screen_point() if tracker.visible else None
                    self._pinches, self._pinching = tracker.pinches, tracker.pinching
                    self._fps, self._preview = tracker.fps, preview
        except Exception as exc:
            self._say("off", f"error ({exc})  |  following the mouse")
        finally:
            tracker.close()
            with self._lock:
                self._point, self._pinching = None, False

    def _preview_image(self, tracking, tracker, frame) -> np.ndarray:
        cv2 = tracking.cv2
        pw, ph = self.preview_size
        g = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (pw, ph), interpolation=cv2.INTER_AREA)
        g >>= 1                                   # darker, so the hand lines stand out
        x0, y0, x1, y1 = tracking.ZONE            # the part of the image mapped to the screen
        cv2.rectangle(g, (round(x0 * pw), round(y0 * ph)), (round(x1 * pw), round(y1 * ph)), 70, 1)
        if tracker.visible:
            kx, ky = pw / tracker.w, ph / tracker.h
            pts = [(round(px * kx), round(py * ky)) for px, py in tracker.pts]
            for c in tracker.connections:
                cv2.line(g, pts[c.start], pts[c.end], 200, 1, cv2.LINE_AA)
            tip = (round(tracker.sx * kx), round(tracker.sy * ky))
            cv2.circle(g, tip, 4, 255, -1 if tracker.pinching else 1, cv2.LINE_AA)
        return g

    def poll(self) -> FingerState:
        with self._lock:
            messages, self._messages = self._messages, []
            return FingerState(self._status, self._point, self._pinches, self._pinching,
                               self._fps, self._preview, messages)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1.5)


# --------------------------------------------------------------------------
# Info column
# --------------------------------------------------------------------------
BG, WHITE, GREY, DIM, FAINT = (0, 0, 0), (236, 236, 236), (150, 150, 150), (78, 78, 78), (30, 30, 30)


class InfoPanel:
    """Mouse position and gaze state, in black and white Segoe UI Light."""

    def __init__(self, width: int, height: int) -> None:
        self.surf = pygame.Surface((width, height))
        self.w, self.h = width, height
        k = min(height / 888.0, width / 448.0)
        self.pad = round(40 * k)
        self.f_big = segoe(LIGHT_FONT, round(68 * k))
        self.f_mid = segoe(LIGHT_FONT, round(40 * k))
        self.f_val = segoe(GLYPH_FONT, round(19 * k))
        self.f_lab = segoe(LIGHT_FONT, round(19 * k))
        self.row_h = round(self.f_val.get_linesize() * 1.25)
        self.trail: deque = deque(maxlen=48)
        # gaze map square, and the camera preview in the free corner to its right (under the legend)
        self.map_side = min(width - 2 * self.pad, round(0.22 * height))
        self.legend_x = self.pad + self.map_side + round(self.pad * 0.6)
        pw = (width - self.pad - self.legend_x) // 4 * 4
        pw = min(pw, (self.map_side - 2 * self.row_h) * 4 // 3 // 4 * 4)
        self.preview_size = (pw, pw * 3 // 4) if pw >= 32 else None

    def _text(self, font, s: str, color, **anchor) -> pygame.Rect:
        img = font.render(s, True, color, BG)
        rect = img.get_rect(**anchor)
        self.surf.blit(img, rect)
        return rect

    def _row(self, y: int, label: str, value: str) -> int:
        x, right = self.pad, self.w - self.pad
        self._text(self.f_lab, label, GREY, topleft=(x, y))
        self._text(self.f_val, value, WHITE, topright=(right, y))
        return y + self.row_h

    def _pair(self, y: int, font, a: str, b: str, la: str, lb: str) -> int:
        x, half = self.pad, (self.w - 2 * self.pad) // 2
        r = self._text(font, a, WHITE, topleft=(x, y))
        self._text(font, b, WHITE, topleft=(x + half, y))
        self._text(self.f_lab, la, GREY, topleft=(x + 2, r.bottom - 4))
        r2 = self._text(self.f_lab, lb, GREY, topleft=(x + half + 2, r.bottom - 4))
        return r2.bottom

    def _gaze_map(self, y: int, eye: TrackEye, cam: Optional[FingerState]) -> int:
        side = self.map_side
        box = pygame.Rect(self.pad, y, side, side)
        s = self.surf
        pygame.draw.line(s, FAINT, (box.centerx, box.top), (box.centerx, box.bottom - 1))
        pygame.draw.line(s, FAINT, (box.left, box.centery), (box.right - 1, box.centery))
        pygame.draw.rect(s, DIM, box, 1)

        def at(yaw: float, pitch: float) -> Tuple[int, int]:
            return (round(box.centerx + yaw / GAZE_MAX * (side / 2 - 8)),
                    round(box.centery + pitch / GAZE_MAX * (side / 2 - 8)))

        self.trail.append(at(eye.yaw, eye.pitch))
        n = len(self.trail)
        for i, p in enumerate(self.trail):
            g = 40 + round(120 * i / max(1, n - 1))
            s.fill((g, g, g), (p[0], p[1], 2, 2))
        pygame.draw.circle(s, GREY, at(eye.target_yaw, eye.target_pitch), 8, 1)   # requested by the cursor
        pygame.draw.circle(s, WHITE, at(eye.yaw, eye.pitch), 5)                    # smoothed gaze
        lx = self.legend_x
        self._text(self.f_lab, "target", GREY, topleft=(lx, box.top))
        self._text(self.f_lab, "gaze", WHITE, topleft=(lx, box.top + self.row_h))
        if cam is not None and cam.status != "off" and self.preview_size:
            pw, ph = self.preview_size
            frame = pygame.Rect(0, 0, pw + 2, ph + 2)
            frame.bottomleft = (lx - 1, box.bottom)
            if cam.preview is not None:
                img = pygame.image.frombuffer(cam.preview, (pw, ph), "P")
                img.set_palette(PREVIEW_GREYS)
                s.blit(img, (frame.x + 1, frame.y + 1))
            pygame.draw.rect(s, WHITE if cam.point is not None else DIM, frame, 1)
        return box.bottom

    def draw(self, eye: TrackEye, cursor, client, lid_open: float, blinks: int, fps: float,
             cam: Optional[FingerState] = None) -> None:
        s, x = self.surf, self.pad
        s.fill(BG)
        pygame.draw.line(s, FAINT, (0, 0), (0, self.h))
        gap = round(self.row_h * 0.9)

        if cam is not None and cam.point is not None:
            head = f"Finger   ·   camera {cam.fps:.0f} fps"
        elif cam is None or cam.status == "off":
            head = "Mouse"
        elif cam.status == "starting":
            head = "Mouse   ·   camera starting"
        else:
            head = "Mouse   ·   no hand in view"
        y = self._text(self.f_lab, head, GREY, topleft=(x, self.pad)).bottom
        y = self._pair(y, self.f_big, f"{cursor[0]:.0f}", f"{cursor[1]:.0f}", "x", "y") + gap // 2
        ox, oy, sx, sy = client
        wx, wy = (cursor[0] - ox) / sx, (cursor[1] - oy) / sy
        inside = 0 <= wx < WIN_W and 0 <= wy < HEIGHT
        y = self._row(y, "In window", f"{wx:.0f}, {wy:.0f}" if inside else "outside")
        ex, ey = cursor[0] - (ox + GLOBE_CX * sx), cursor[1] - (oy + GLOBE_CY * sy)
        y = self._row(y, "From eye centre", f"{ex:+.0f}, {ey:+.0f}") + gap

        y = self._text(self.f_lab, "Gaze", GREY, topleft=(x, y)).bottom
        y = self._pair(y, self.f_mid, f"{math.degrees(eye.yaw):+.1f}°", f"{math.degrees(eye.pitch):+.1f}°",
                       "horizontal", "vertical") + gap // 2
        y = self._gaze_map(y, eye, cam) + gap

        pupil_d = 2.0 * GLOBE_R * math.sin(RHO_IRIS) * PUPIL_FRAC * eye.pupil_scale
        y = self._row(y, "Pupil centre", f"{eye.pupil_screen[0]:.0f}, {eye.pupil_screen[1]:.0f}")
        y = self._row(y, "Pupil", f"{eye.pupil_scale:.2f}×   Ø {pupil_d:.0f} px")
        y = self._row(y, "Cursor → pupil", f"{eye.cursor_pupil_px:.0f} px")
        y = self._row(y, "Lid opening", f"{eye.opening * 100:.0f} %")
        # threat gauge: thin line between label and value
        lab = self._text(self.f_lab, "Threat", GREY, topleft=(x, y))
        val = self._text(self.f_val, f"{eye.threat * 100:.0f} %", WHITE, topright=(self.w - x, y))
        x0, x1, ym = lab.right + 16, val.left - 16, lab.centery + 1
        pygame.draw.line(s, DIM, (x0, ym), (x1, ym))
        if eye.threat > 0.0:
            pygame.draw.line(s, WHITE, (x0, ym), (x0 + round((x1 - x0) * eye.threat), ym), 2)
        y += self.row_h
        state = "[CLICK!]" if eye.clicking else ("OVERDRIVE" if eye.overdrive else "calm")
        if eye.squint > 0.15 and not eye.clicking:
            state += "  ·  squint"
        if cam is not None and cam.pinching:
            state += "  ·  pinch"
        self._row(y, "State", state)

        self._text(self.f_lab, f"{fps:.0f} fps   ·   {blinks} blinks   ·   {ROWS * COLS:,} glyphs",
                   DIM, bottomleft=(x, self.h - self.pad))


def enable_ansi() -> None:
    k32 = ctypes.windll.kernel32
    handle = k32.GetStdHandle(-11)
    mode = wintypes.DWORD()
    if k32.GetConsoleMode(handle, ctypes.byref(mode)):
        k32.SetConsoleMode(handle, mode.value | 0x0004)


def cursor_pos(last):
    p = POINT()
    return (p.x, p.y) if user32.GetCursorPos(ctypes.byref(p)) else last


def client_geometry(hwnd):
    origin, rect = POINT(0, 0), wintypes.RECT()
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    sx = (rect.right / WIN_W) if rect.right else 1.0
    sy = (rect.bottom / HEIGHT) if rect.bottom else 1.0
    return origin.x, origin.y, sx, sy


def make_icon() -> pygame.Surface:
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    pygame.draw.ellipse(icon, (236, 236, 236), (1, 8, 30, 16))
    pygame.draw.circle(icon, (120, 120, 120), (16, 16), 7)
    pygame.draw.circle(icon, (0, 0, 0), (16, 16), 4)
    return icon


# --------------------------------------------------------------------------
# Main loop
# --------------------------------------------------------------------------
T_WHITE, T_GREY, T_BOLD, T_RESET = "\x1b[97m", "\x1b[37m", "\x1b[1;97m", "\x1b[0m"


def mouse_line(cursor, yaw, pitch, pupil, eye: TrackEye, finger: bool = False) -> str:
    suffix = "  [CLICK!]" if eye.clicking else ("  [OVERDRIVE]" if eye.overdrive else "")
    color = T_BOLD if eye.overdrive else T_GREY
    tag = "[FINGER]" if finger else "[MOUSE] "
    return (f"\r\x1b[2K{color}{tag} x={cursor[0]:04d} y={cursor[1]:04d}  |  "
            f"yaw={yaw:+.2f}  pitch={pitch:+.2f}  |  pupil={pupil:.2f}{suffix}{T_RESET}")


def main() -> None:
    enable_ansi()
    os.environ["SDL_VIDEO_WINDOW_POS"] = f"{WINDOW_POS[0]},{WINDOW_POS[1]}"
    pygame.init()
    pygame.display.set_caption("TrackEye")
    pygame.display.set_icon(make_icon())
    screen = pygame.display.set_mode((WIN_W, HEIGHT))
    screen.fill(BG)
    hwnd = pygame.display.get_wm_info()["window"]
    eye = TrackEye()
    panel = InfoPanel(PANEL_W, HEIGHT)

    print(f"{T_WHITE}[ENGINE] TrackEye :: 3D Spherical Ink ASCII ({ROWS * COLS:,} glyphs){T_RESET}")
    print(f"{T_GREY}[SHADER] Gothic 3-Tone Xerox Ramp  |  {FPS:.1f} FPS  |  Cursor Hook: ON{T_RESET}")
    finger = None if "--mouse" in sys.argv[1:] else FingerHook(panel.preview_size)
    print(f"{T_GREY}[CAMERA] Finger Hook: {'starting...' if finger else 'OFF (--mouse)'}{T_RESET}")

    clock = pygame.time.Clock()
    t0 = last = time.perf_counter()
    next_log = next_panel = 0.0
    mouse = cursor = (0, 0)
    cam: Optional[FingerState] = None
    pinches_seen = 0
    blinks, prev_open = 0, LID_MAX
    running = True
    try:
        while running:
            now = time.perf_counter()
            t, dt, last = now - t0, min(now - last, 0.1), now
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    eye.start_blink(t)
                    next_log = 0.0
            mouse = cursor_pos(mouse)
            cursor = mouse
            if finger is not None:
                cam = finger.poll()
                for msg in cam.messages:
                    sys.stdout.write(f"\r\x1b[2K{T_GREY}[CAMERA] Finger Hook: {msg}{T_RESET}\n")
                    next_log = 0.0
                if cam.point is not None:          # a hand is in view: the eye looks at the finger
                    cursor = cam.point
                if cam.pinches > pinches_seen:     # new pinch = blink, like a left click
                    eye.start_blink(t)
                    next_log = 0.0
                pinches_seen = cam.pinches
            client = client_geometry(hwnd)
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
            if t >= next_log:
                on_finger = cam is not None and cam.point is not None
                sys.stdout.write(mouse_line(cursor, yaw, pitch, pupil, eye, on_finger))
                sys.stdout.flush()
                next_log = t + 1.0 / 12.0
            clock.tick(FPS)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(T_RESET + "\n")
        if finger is not None:
            finger.close()
        pygame.quit()


if __name__ == "__main__":
    main()
