# TrackEye

A close-up eye drawn with 12,432 ASCII glyphs that follows your index finger (webcam) or the mouse anywhere on the screen, in black and white, with a live info column (finger or mouse position, gaze angles, pupil, lid opening, threat, camera preview).

## Run

Windows, Python 3.12:

```
py -3.12 -m pip install numpy pygame opencv-python mediapipe
py -3.12 trackEye.py
```

- The camera view sits in the info column. Show your hand: the eye looks at the tip of your index finger. Hide it and the eye goes back to the mouse.
- Pinch thumb and index together, or left click, to make it blink. Keep the pinch (or the button) held and the eye stays shut until you let go.
- Keep the finger or cursor on the pupil for a second or two to trigger OVERDRIVE.
- Esc or the close button quits.
- `py -3.12 trackEye.py --mouse` keeps the webcam off. Without `opencv-python` and `mediapipe`, the eye simply follows the mouse and the camera box says why.
- In VS Code, the ▶ button uses the selected interpreter: pick Python 3.12 with Ctrl+Shift+P → *Python: Select Interpreter*.

The webcam needs `hand_landmarker.task` (the MediaPipe hand model) next to the scripts.

## Run on Ubuntu (Linux)

```
sudo apt install python3-venv
python3 -m venv ~/trackeye-venv
source ~/trackeye-venv/bin/activate
pip install numpy pygame opencv-python mediapipe
python3 trackEye.py
```

- Ubuntu refuses `pip install` outside a virtual environment, hence the venv. In each new terminal, run `source ~/trackeye-venv/bin/activate` again before `python3 trackEye.py`.
- On a Wayland session (Ubuntu's default), programs may not see the mouse outside their own windows: the eye follows the mouse only while it is over the TrackEye window. Your finger, through the webcam, works everywhere. To follow the mouse anywhere, log in with *Ubuntu on Xorg* if your Ubuntu still offers it (click your name on the login screen, then the gear at the bottom right).
- Segoe UI is a Windows font: Ubuntu Sans, Ubuntu or DejaVu Sans is used instead.
- If pip finds no `mediapipe` for your Python version, `python3 trackEye.py --mouse` still runs with the mouse.
- In `tracking.py`, `m` (your finger drives the mouse) only works on Xorg: Wayland does not let programs move the mouse.

## Finger tracker alone

```
py -3.12 tracking.py
```

Opens the camera view with the hand skeleton. In that window, `m` makes your finger drive the mouse and `q` quits.
