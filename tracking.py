"""
Finger tracker: follows the tip of your index finger with the webcam
(MediaPipe Hand Landmarker, model file hand_landmarker.task next to this script).

Run:   py -3.12 tracking.py      (Windows)
       python3 tracking.py       (Ubuntu / Linux)

Keys in the "cam" window:
    m   your finger drives the mouse (Linux: only on an X11 / Xorg session, Wayland forbids it)
    q   quit (Esc or closing the window works too)

Pinch thumb and index together: the green circle fills and "PINCH" appears.
Hide your hand and the mouse is left alone.

trackEye.py imports FingerTracker from here, so the eye can follow your finger directly.
"""

import ctypes
import ctypes.util
import math
import os
import time

try:
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
except ImportError as exc:
    if __name__ == "__main__":
        raise SystemExit(f"{exc}\nRun it with the Python where OpenCV and MediaPipe are installed:\n"
                         + ("    py -3.12 tracking.py" if os.name == "nt" else "    python3 tracking.py"))
    raise

# ----------------------------------------------------------------- settings
CAMERA_INDEX = 0                      # 0 = first webcam; try 1 if you have several
FRAME_W, FRAME_H = 640, 480
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand_landmarker.task")
WINDOW = "cam"

LOST_AFTER = 0.4                      # seconds without a hand before the smoothing restarts
PINCH_ON, PINCH_OFF = 0.25, 0.35      # pinch threshold (thumb-index gap / hand size), with hysteresis
ZONE = (0.2, 0.2, 0.8, 0.8)           # part of the image (x0, y0, x1, y1) mapped to the whole screen

# landmark numbers (MediaPipe gives 21 points per hand)
WRIST, THUMB_TIP, INDEX_TIP, MIDDLE_BASE = 0, 4, 8, 9

# colours are BGR in OpenCV
WHITE, GRAY, BLACK = (255, 255, 255), (130, 130, 130), (0, 0, 0)
RED, GREEN = (0, 0, 255), (0, 255, 0)

# ----------------------------------------------------------------- screen (Windows: Win32, Linux: X11)
IS_WINDOWS = os.name == "nt"
WAYLAND = not IS_WINDOWS and (os.environ.get("XDG_SESSION_TYPE") == "wayland" or "WAYLAND_DISPLAY" in os.environ)
user32 = x11 = x_display = None
if IS_WINDOWS:
    user32 = ctypes.windll.user32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # real pixels, not the 125 % scaled ones
    except Exception:
        user32.SetProcessDPIAware()
    SCREEN_W, SCREEN_H = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
else:
    try:
        x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        x11.XOpenDisplay.argtypes, x11.XOpenDisplay.restype = [ctypes.c_char_p], ctypes.c_void_p
        x11.XDefaultScreen.argtypes = x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XDisplayWidth.argtypes = x11.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x11.XDefaultRootWindow.argtypes, x11.XDefaultRootWindow.restype = [ctypes.c_void_p], ctypes.c_ulong
        x11.XWarpPointer.argtypes = ([ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong] + [ctypes.c_int] * 2
                                     + [ctypes.c_uint] * 2 + [ctypes.c_int] * 2)
        x_display = x11.XOpenDisplay(None)
    except (OSError, AttributeError):
        x11 = None
    if x_display:                                    # X11, or XWayland under Wayland: the whole screen
        _screen = x11.XDefaultScreen(x_display)
        SCREEN_W, SCREEN_H = x11.XDisplayWidth(x_display, _screen), x11.XDisplayHeight(x_display, _screen)
    else:
        SCREEN_W, SCREEN_H = 1920, 1080


def move_mouse(x, y):
    """Puts the mouse pointer there. Returns False where a program may not move it (Wayland, no X11)."""
    if IS_WINDOWS:
        return bool(user32.SetCursorPos(x, y))
    if not x_display or WAYLAND:
        return False
    x11.XWarpPointer(x_display, 0, x11.XDefaultRootWindow(x_display), 0, 0, 0, 0, x, y)
    x11.XFlush(x_display)
    return True


class OneEuro:
    """One Euro filter: smooths a lot when the finger is still, very little when it moves fast."""

    def __init__(self, min_cutoff=1.0, beta=0.01, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x = None
        self.dx = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, value, dt):
        if self.x is None:
            self.x = value
            return value
        speed = (value - self.x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self.dx = a_d * speed + (1 - a_d) * self.dx
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        a = self._alpha(cutoff, dt)
        self.x = a * value + (1 - a) * self.x
        return self.x

    def reset(self):
        self.x, self.dx = None, 0.0


def to_screen(x, y, w, h):
    """Camera pixel -> screen pixel. Only ZONE is used, so you reach the screen edges easily."""
    x0, y0, x1, y1 = ZONE
    u = min(max((x / w - x0) / (x1 - x0), 0.0), 1.0)
    v = min(max((y / h - y0) / (y1 - y0), 0.0), 1.0)
    return int(u * (SCREEN_W - 1)), int(v * (SCREEN_H - 1))


def label(img, text, org, scale=0.55):
    """White text with a black outline, readable on any background."""
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, BLACK, 3, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, WHITE, 1, cv2.LINE_AA)


class FingerTracker:
    """Webcam + hand detector + smoothing + pinch. Call step() once per camera image, then read:
    visible, sx/sy (smoothed index tip, camera pixels), pts (21 points), pinching, pinches, fps."""

    def __init__(self, camera_index=CAMERA_INDEX):
        if not os.path.exists(MODEL_PATH):
            raise RuntimeError(f"model not found: {MODEL_PATH}")

        # 1. webcam (DirectShow on Windows, Video4Linux on Linux)
        self.cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW if IS_WINDOWS else cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
        if not self.cap.isOpened():
            self.cap.release()
            raise RuntimeError(f"could not open camera {camera_index} (used by another app?)")

        # 2. hand detector, in VIDEO mode (uses the previous image to track faster)
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=MODEL_PATH),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        try:
            self.detector = vision.HandLandmarker.create_from_options(options)
        except Exception:
            self.cap.release()
            raise
        self.connections = vision.HandLandmarksConnections.HAND_CONNECTIONS

        self.fx, self.fy = OneEuro(), OneEuro()
        self.sx = self.sy = 0.0               # smoothed index tip (camera pixels)
        self.pts = []                         # the 21 hand points (camera pixels)
        self.w, self.h = FRAME_W, FRAME_H
        self.visible = False
        self.pinching = False
        self.pinches = 0                      # pinches since the start
        self.fps = 0.0
        self.last = time.perf_counter()
        self.last_seen = -1.0                 # last time a hand was seen
        self.ts = 0                           # timestamp in ms, must always go up

    def step(self, draw=True):
        """Reads and analyses one camera image. Returns it mirrored (annotated if draw), or None
        if the camera stopped sending images."""
        ok, frame = self.cap.read()
        now = time.perf_counter()
        dt = max(now - self.last, 1e-3)
        self.last = now
        if not ok:
            return None

        # 3. mirror the image (like a mirror, your right is on the right) and detect
        frame = cv2.flip(frame, 1)
        self.h, self.w = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        self.ts = max(self.ts + 1, int(now * 1000))
        result = self.detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self.ts)
        self.visible = bool(result.hand_landmarks)

        if self.visible:
            # 4. the 21 points, from 0..1 to pixels
            pts = [(int(p.x * self.w), int(p.y * self.h)) for p in result.hand_landmarks[0]]
            self.pts = pts

            # 5. index tip, smoothed (filters restart when the hand comes back)
            x, y = pts[INDEX_TIP]
            if now - self.last_seen > LOST_AFTER:
                self.fx.reset()
                self.fy.reset()
            self.sx, self.sy = self.fx(x, dt), self.fy(y, dt)
            self.last_seen = now

            # 6. pinch: thumb-index gap divided by hand size, so distance to the camera does not matter
            hand_size = max(1.0, math.dist(pts[WRIST], pts[MIDDLE_BASE]))
            ratio = math.dist(pts[THUMB_TIP], pts[INDEX_TIP]) / hand_size
            if self.pinching and ratio > PINCH_OFF:
                self.pinching = False
            elif not self.pinching and ratio < PINCH_ON:
                self.pinching = True
                self.pinches += 1
        else:
            self.pinching = False

        self.fps = 1.0 / dt if self.fps == 0.0 else 0.9 * self.fps + 0.1 / dt
        if draw:
            self.draw(frame)
        return frame

    def draw(self, frame):
        """Zone, skeleton, raw tip (red dot) and smoothed tip (green circle, filled when pinching)."""
        x0, y0, x1, y1 = ZONE
        cv2.rectangle(frame, (int(x0 * self.w), int(y0 * self.h)), (int(x1 * self.w), int(y1 * self.h)), GRAY, 1)
        if not self.visible:
            label(frame, "show your hand", (10, self.h - 14))
            return
        pts = self.pts
        for c in self.connections:
            cv2.line(frame, pts[c.start], pts[c.end], WHITE, 1, cv2.LINE_AA)
        for p in pts:
            cv2.circle(frame, p, 3, GRAY, -1, cv2.LINE_AA)
        cv2.circle(frame, pts[INDEX_TIP], 4, RED, -1, cv2.LINE_AA)
        sx, sy = int(self.sx), int(self.sy)
        cv2.circle(frame, (sx, sy), 14 if self.pinching else 10, GREEN, -1 if self.pinching else 2, cv2.LINE_AA)
        if self.pinching:
            label(frame, "PINCH", (sx + 18, sy - 18))

    def screen_point(self):
        """Smoothed index tip in screen pixels."""
        return to_screen(self.sx, self.sy, self.w, self.h)

    def close(self):
        self.detector.close()
        self.cap.release()


def main():
    try:
        tracker = FingerTracker()
    except RuntimeError as exc:
        raise SystemExit(f"[TRACK] {exc}")
    follow_mouse = False

    print(f"[TRACK] camera {CAMERA_INDEX} :: screen {SCREEN_W}x{SCREEN_H}")
    print("[TRACK] keys in the cam window: m = finger drives the mouse, q = quit")

    try:
        while True:
            frame = tracker.step()
            if frame is None:
                print("[TRACK] the camera stopped sending images")
                break
            h, w = frame.shape[:2]

            # 7. finger -> mouse (only while a hand is visible)
            if follow_mouse:
                x0, y0, x1, y1 = ZONE
                cv2.rectangle(frame, (int(x0 * w), int(y0 * h)), (int(x1 * w), int(y1 * h)), WHITE, 1)
                if tracker.visible:
                    move_mouse(*tracker.screen_point())

            # 8. status line
            label(frame, f"{tracker.fps:3.0f} fps  |  mouse {'ON' if follow_mouse else 'OFF'} (m)  |  q quit",
                  (10, 22))

            cv2.imshow(WINDOW, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("m"):
                follow_mouse = not follow_mouse
                if follow_mouse and not move_mouse(*tracker.screen_point()):
                    follow_mouse = False
                    print("[TRACK] this session does not let programs move the mouse (Wayland): "
                          'log in with "Ubuntu on Xorg" for that')
                else:
                    print(f"[TRACK] mouse control {'ON' if follow_mouse else 'OFF'}")
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        tracker.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
