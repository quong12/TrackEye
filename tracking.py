"""
Finger tracker: follows the tip of your index finger with the webcam
(MediaPipe Hand Landmarker, model file hand_landmarker.task next to this script).

Run:   py -3.12 tracking.py

Keys in the "cam" window:
    m   your finger drives the mouse (so TrackEye follows your finger too)
    q   quit (Esc or closing the window works too)

Pinch thumb and index together: the green circle fills and "PINCH" appears.
Hide your hand and the mouse is left alone.
"""

import ctypes
import math
import os
import time

try:
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
except ImportError as exc:
    raise SystemExit(f"{exc}\nRun it with Python 3.12, where OpenCV and MediaPipe are installed:\n"
                     "    py -3.12 tracking.py")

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

# ----------------------------------------------------------------- screen (Windows)
user32 = ctypes.windll.user32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # real pixels, not the 125 % scaled ones
except Exception:
    user32.SetProcessDPIAware()
SCREEN_W, SCREEN_H = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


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


def main():
    if not os.path.exists(MODEL_PATH):
        raise SystemExit(f"Model not found: {MODEL_PATH}\n"
                         "Put hand_landmarker.task in the same folder as tracking.py.")

    # 1. webcam
    cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
    if not cap.isOpened():
        raise SystemExit("Could not open the webcam (is another app using it? try CAMERA_INDEX = 1).")

    # 2. hand detector, in VIDEO mode (uses the previous frame to track faster)
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=MODEL_PATH),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.5,
        min_hand_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    detector = vision.HandLandmarker.create_from_options(options)
    connections = vision.HandLandmarksConnections.HAND_CONNECTIONS

    fx, fy = OneEuro(), OneEuro()
    sx = sy = 0.0                     # smoothed finger position (camera pixels)
    last = time.perf_counter()
    last_seen = -1.0                  # last time a hand was seen
    ts = 0                            # timestamp in ms, must always go up
    pinching = False
    follow_mouse = False
    fps = 0.0

    print(f"[TRACK] camera {CAMERA_INDEX} :: screen {SCREEN_W}x{SCREEN_H}")
    print("[TRACK] keys in the cam window: m = finger drives the mouse, q = quit")

    try:
        while True:
            ok, frame = cap.read()
            now = time.perf_counter()
            dt = max(now - last, 1e-3)
            last = now
            if not ok:
                print("[TRACK] the camera stopped sending images")
                break

            # 3. mirror the image (like a mirror, your right is on the right) and detect
            frame = cv2.flip(frame, 1)
            h, w = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            ts = max(ts + 1, int(now * 1000))
            result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
            visible = bool(result.hand_landmarks)

            if visible:
                # 4. the 21 points, from 0..1 to pixels, and the skeleton
                pts = [(int(p.x * w), int(p.y * h)) for p in result.hand_landmarks[0]]
                for c in connections:
                    cv2.line(frame, pts[c.start], pts[c.end], WHITE, 1, cv2.LINE_AA)
                for p in pts:
                    cv2.circle(frame, p, 3, GRAY, -1, cv2.LINE_AA)

                # 5. index tip, smoothed (filters restart when the hand comes back)
                x, y = pts[INDEX_TIP]
                if now - last_seen > LOST_AFTER:
                    fx.reset()
                    fy.reset()
                sx, sy = fx(x, dt), fy(y, dt)
                last_seen = now

                # 6. pinch: thumb-index gap divided by hand size, so distance to the camera does not matter
                hand_size = max(1.0, math.dist(pts[WRIST], pts[MIDDLE_BASE]))
                ratio = math.dist(pts[THUMB_TIP], pts[INDEX_TIP]) / hand_size
                if pinching and ratio > PINCH_OFF:
                    pinching = False
                elif not pinching and ratio < PINCH_ON:
                    pinching = True

                # raw tip (red dot) and smoothed tip (green circle, filled when pinching)
                cv2.circle(frame, (x, y), 4, RED, -1, cv2.LINE_AA)
                cv2.circle(frame, (int(sx), int(sy)), 14 if pinching else 10, GREEN,
                           -1 if pinching else 2, cv2.LINE_AA)
                if pinching:
                    label(frame, "PINCH", (int(sx) + 18, int(sy) - 18))
            else:
                pinching = False
                label(frame, "show your hand", (10, h - 14))

            # 7. finger -> mouse (only while a hand is visible)
            if follow_mouse and visible:
                user32.SetCursorPos(*to_screen(sx, sy, w, h))

            # zone used for the mouse: white when mouse control is on
            x0, y0, x1, y1 = ZONE
            cv2.rectangle(frame, (int(x0 * w), int(y0 * h)), (int(x1 * w), int(y1 * h)),
                          WHITE if follow_mouse else GRAY, 1)

            # 8. fps (smoothed) and status line
            fps = 1.0 / dt if fps == 0.0 else 0.9 * fps + 0.1 / dt
            label(frame, f"{fps:3.0f} fps  |  mouse {'ON' if follow_mouse else 'OFF'} (m)  |  q quit", (10, 22))

            cv2.imshow(WINDOW, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("m"):
                follow_mouse = not follow_mouse
                print(f"[TRACK] mouse control {'ON' if follow_mouse else 'OFF'}")
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        detector.close()
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
