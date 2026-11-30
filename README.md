# ironman-hud

An extensible sci-fi HUD for computer vision, gesture recognition, and interactive controls. The current version includes webcam hand tracking and optional Windows volume control, with room for more interactions.

## UI credits

Original holographic HUD UI by [tubakhxn](https://github.com/tubakhxn): `dev/creator=tubakhxn`.
Based on [Holographic Hand Tracking HUD](https://github.com/tubakhxn/holo-hand-tracking-hud). The original MIT license and copyright notice are included in `LICENSE`.

Real-time webcam hand tracking with a palm-anchored sci-fi holographic interface: rotating cyan rings, a spinning orange plasma orb, orange finger energy paths, joint markers and a thumb-angle gauge with a degree readout. Everything is computed live from 21 hand landmarks.

## How the outer circles work

| Thumb angle | What you see |
|---|---|
| below 20 deg | palm rings and the small gauge only |
| 20 to 60 deg | quarter arc, top bracket and slanted thumb bars |
| above 60 deg | full ring, three brackets, bottom and side bars, squares and diamond |

The outer circles hide when you pinch, point, make a fist or flip your hand so the back faces the camera. Press `F` if the flip check is reversed on your setup.

## Run (Windows 10/11)

1. Install Python 3.10 to 3.12 from python.org and tick "Add python.exe to PATH".
2. Double-click `run.bat`. The first run builds a virtual environment, installs the packages and downloads the hand model. Later runs start instantly.

Manual run in PowerShell:

```
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

## Windows volume gestures

Double-click `run.bat` for the HUD. Volume control works while the HUD is
focused, behind another app, or minimized. It changes the Windows master
volume for the current default output (speakers/headphones), not just this app.

1. Bring your hand into the camera view with your index finger reaching out.
2. Touch your thumb and index fingertips together and hold for about 0.35 seconds.
3. Keep pinching and move your whole hand **up** to increase volume or **down**
   to decrease it. The panel says `ADJUSTING` when engaged.
4. Release the pinch to stop. Pinch again to adjust from the current level.

The gesture starts from your current volume, with a small movement dead zone.
Losing tracking stops adjustment immediately; stale tracking times out after
0.25 seconds. Muting stays under your control: the gesture preserves the device's
mute setting. The panel displays `MUTED` when applicable.

Press **V** in the HUD window to pause/resume volume gestures. Press **Q** or
**Esc** there to quit. The HUD must have keyboard focus for these keys.
Volume gestures themselves work regardless of keyboard focus.

For webcam tracking **without a HUD window**, double-click `run-background.bat`
(or run `run.bat --background`). You can minimize its console and use other apps;
keep it running and keep the webcam available. To stop, restore the console and
press **Ctrl+C**, or close that console. Run one instance at a time.

The launcher installs new dependencies when `requirements.txt` changes. Use
`run.bat --no-volume` for the original HUD without device volume control.
Processing prerecorded videos never changes device volume.

## Keys

`Q` / `Esc` quit | `V` volume gestures on/off | `H` HUD on/off | `L` joint circles | `E` extras | `M` mirror | `F` flip-check reverse | `S` screenshot (saved to `captures/`)

## Options

- `python main.py --camera 1` use another webcam
- `python main.py --quality 1` more accurate but slower hand model
- `python main.py --video clip.mp4 --out result.mp4` render a video file without a webcam
- `--show`, `--no-mirror`, `--width`, `--height`
- `--background` webcam volume control without the HUD window
- `--no-volume` disable system volume control

## Fork it

1. Make a GitHub account and open the project page.
2. Click **Fork** (top right) to copy the project to your own account.
3. Clone your copy:

```
git clone https://github.com/YOUR-USERNAME/ironman-hud.git
cd ironman-hud
```

4. Create a branch, make your changes, then commit and push:

```
git checkout -b my-changes
git add .
git commit -m "describe your change"
git push origin my-changes
```

5. On GitHub click **Compare & pull request** to share your change back.

To start a new project from the files without forking, upload the folder to a new repository and keep the `dev/creator=tubakhxn` credit in the files.

## Project layout

- `main.py` entry point, webcam and video loop
- `holo/tracker.py` MediaPipe hand landmark tracking
- `holo/gestures.py` gestures and hand metrics
- `holo/hud.py` the HUD drawing
- `holo/fx.py` drawing helpers and glow compositing
- `holo/display.py` window handling

## Related reading (Wikipedia)

- [MediaPipe](https://en.wikipedia.org/wiki/MediaPipe)
- [OpenCV](https://en.wikipedia.org/wiki/OpenCV)
- [NumPy](https://en.wikipedia.org/wiki/NumPy)
- [Python (programming language)](https://en.wikipedia.org/wiki/Python_(programming_language))
- [Computer vision](https://en.wikipedia.org/wiki/Computer_vision)
- [Gesture recognition](https://en.wikipedia.org/wiki/Gesture_recognition)
- [Head-up display](https://en.wikipedia.org/wiki/Head-up_display)
- [Augmented reality](https://en.wikipedia.org/wiki/Augmented_reality)
- [Fork (software development)](https://en.wikipedia.org/wiki/Fork_(software_development))
- [Git](https://en.wikipedia.org/wiki/Git)
