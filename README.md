# TrackEye

A close-up eye drawn with 12,432 ASCII glyphs that follows your index finger (webcam) or the mouse anywhere on the screen, in black and white, with a live info column (finger or mouse position, gaze angles, pupil, lid opening, threat, camera preview).

## Run

Windows, Python 3.12:

```
py -3.12 -m pip install numpy pygame opencv-python mediapipe
py -3.12 trackEye.py
```

- Show your hand to the webcam: the eye looks at the tip of your index finger. Hide it and the eye goes back to the mouse.
- Pinch thumb and index together, or left click, to make it blink.
- Keep the finger or cursor on the pupil for a second or two to trigger OVERDRIVE.
- `py -3.12 trackEye.py --mouse` keeps the webcam off. Without `opencv-python` and `mediapipe`, the eye simply follows the mouse.

The webcam needs `hand_landmarker.task` (the MediaPipe hand model) next to the scripts.

## Finger tracker alone

```
py -3.12 tracking.py
```

Opens the camera view with the hand skeleton. In that window, `m` makes your finger drive the mouse and `q` quits.
