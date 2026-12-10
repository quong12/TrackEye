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

## Itachi

```
py -3.12 itachi.py
```

TrackEye's eye in the dark and in red, in a window half TrackEye's size: a face that is only a faint dark texture, a white eye with thin red veins, a red iris with a black rim. It follows your finger or the mouse like TrackEye, with the same info column.

- At launch the eye is shut. From the 6th second a red glow seeps between the lids, pulsing faster and faster; at 10 seconds it opens: a crack, a hesitation, then wide, and the red spreads through the iris from the centre out.
- The iris carries the three-blade pattern in black: a black centre with a red dot, and three blades that leave it wide, sweep round and thin to a point running into the black rim. It turns slowly, and the centre widens in the dark like a pupil.
- Keep your finger or the cursor on the centre: the strain builds (`Strain` in the column), the pattern turns faster, the veins fill, blood wells up along the lower lid and its heart starts to race. After 4 seconds it weeps blood: tears run down the face in surges, beads slide down them, the trails split, a blink squeezes more out, and each heartbeat jolts the picture.
- Look away and it stops a few seconds later; the trails dry, thin to dots and fade.

Click or pinch to blink (held = shut), `C` turns the webcam off (the eye follows the mouse) and on again, `py -3.12 itachi.py --mouse` starts with it off, Esc quits. `WINDOW_SCALE` (window size, 1 = TrackEye's), `GLYPH_SCALE`, `SEALED_S`, `DWELL_S`, `RELAX_S`, `MAX_TEARS`, `DRY_S`, `DARKNESS`, the `BLADE_*` shape of the pattern and the other settings at the top of `itachi.py` tune it. Needs `trackEye.py` next to it (and, for the finger, the same files as TrackEye).

## Finger tracker alone

```
py -3.12 tracking.py
```

Opens the camera view with the hand skeleton. In that window, `m` makes your finger drive the mouse and `q` quits.
