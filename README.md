# ironman-hud

Control your Windows volume with hand gestures through an Iron Man-inspired holographic HUD. Your webcam tracks your hand: pinch your thumb and index finger, hold briefly, then move your hand up or down to change the system volume.

**Current focus: gesture-based volume control.** `ironman-hud` is intended to grow into a broader interactive HUD with more controls over time. Volume control is the first implemented system interaction.

## What it does now

- Adjusts the Windows master volume for your current speakers or headphones using a pinch-and-drag gesture.
- Tracks 21 hand landmarks in real time using MediaPipe and a webcam.
- Displays a palm-anchored holographic HUD and a volume panel showing the current level and gesture state.
- Supports background volume control without a HUD window, so you can use gestures while working in other apps.
- Requires a deliberate pinch hold before adjusting volume, stops when you release or tracking is lost, and preserves the device's mute setting.
- Lets you pause volume gestures with **V** or run the visual HUD alone with `--no-volume`.

## Holographic HUD

The interface includes rotating cyan rings, a spinning orange plasma orb, orange finger energy paths, joint markers, and a thumb-angle gauge. The original HUD UI is credited below.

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

Each gesture adjustment shows a cyan bar with the direction and percentage near
the bottom of the active display. It works over desktop apps in either launch
mode and fades after 1.5 seconds. Clicks pass through to the app underneath.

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

### Helmet foundation (Phase 1)

Run the rotating 3D shell sample over your webcam from the project directory:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-helmet.txt
.\run.bat --helmet-preview
```

The sample stays in the center while it rotates so you can inspect its depth,
lighting and edges. It shares the HUD camera and appears in screenshots and
video exports. Press **Q** or **Esc** in the window to exit. Face fitting and
the headphone assembly animation are planned for later phases.

The optional helmet is under `holo/helmet/`. It does not change the normal
volume launcher. `model.py` defines poses, colors and animation states;
`controller.py` is the shared activation/animation clock; `ports.py` defines
the future tracker, input and renderer boundaries. Voice and earcup inputs
are not implemented yet.

Run the read-only camera/hand/HUD baseline from the repository:

```powershell
.\.venv\Scripts\python.exe -m holo.helmet.benchmark --camera 0 --frames 120 --report captures/baseline.json
```

Omit `--camera 0` for synthetic frames. This check does not change system
volume or save camera images. It measures the existing async hand pipeline
and HUD compositing without a display window. It reports fresh inference
results separately from detections; zero detections does not verify a live
hand gesture. Audio state is read before/after when the endpoint is available.

On the development machine, two 120-frame camera runs at 960x540 measured
6.17 and 6.87 loop FPS (HUD composition mean 150.23 and 135.34 ms).
Both produced fresh inference results and preserved audio state; neither
observed a hand. These are baseline measurements, not final helmet FPS.
Existing volume behavior is checked separately with:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Existing components

- `main.py` entry point, webcam and video loop
- `holo/tracker.py` MediaPipe hand landmark tracking
- `holo/gestures.py` gestures and hand metrics
- `holo/volume.py` Windows audio access, pinch-and-drag volume control, and volume panel
- `holo/hud.py` the HUD drawing
- `holo/fx.py` drawing helpers and glow compositing
- `holo/display.py` window handling
- `run.bat` setup and HUD launcher
- `run-background.bat` background volume-control launcher
- `tests/test_volume.py` volume gesture behavior checks

## UI credits

Original holographic HUD UI by [tubakhxn](https://github.com/tubakhxn): `dev/creator=tubakhxn`.

This project builds on [Holographic Hand Tracking HUD](https://github.com/tubakhxn/holo-hand-tracking-hud), adding Windows volume control and background operation. The original MIT license and copyright notice are preserved in [LICENSE](LICENSE).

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
