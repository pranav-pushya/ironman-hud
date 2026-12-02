# ironman-hud

Control your Windows volume with hand gestures through an Iron Man-inspired holographic HUD. Your webcam tracks your hand: pinch your thumb and index finger, hold briefly, then move your hand up or down to change the system volume.

The HUD supports gesture-based Windows volume control and an optional face-tracked 3D helmet.

## Wear the helmet

After the normal first-time setup, install the 3D renderer once and launch the HUD:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-helmet.txt
.\run.bat --helmet
```

Face the webcam. Any of these actions deploys the helmet or retracts it once closed:

- Press **J** in the HUD window.
- Say **“Jarvis”** on Windows after the terminal reports that the microphone is ready.
  The installed Windows speech recognizer listens locally on the default microphone.
  Use `--no-helmet-voice` to leave the microphone off.
- Tap **your right earcup twice** with your index finger in view of the webcam.
  Lift your finger visibly clear of the cup between taps and after the second tap.
  The gesture follows your physical right ear in either mirror setting.

Over 1.4 seconds the right
ear guard extends and the black side armor covers the headphones. The jaw
seats, the cheek plates swing inward to meet at the nose, and the hinged
brow closes over the eye sockets. The lenses light from the temples inward
after the brow locks.
The Windows preview plays mechanical cues. Add `--no-helmet-sound` to mute them.
Press **C** in the focused window to switch between **Brushed Silver** and
**Black Chrome**. To start in chrome, run
`run.bat --helmet --faceplate black-chrome`.

The helmet follows head turns, tilt and distance throughout the movement.
**G** shows the fit controls and marks each earcup center with your physical
right or left side, including in mirror mode. Hide the shell with J to check
those marks against the actual earcups.

With fit controls visible, **Tab** selects a dimension or offset. **[** and
**]** adjust it. Set the shell width and height facing forward, then turn
sideways to check depth. Use the ear span and offsets to align the crosses.
**K** saves your settings to `captures/helmet-fit.json` for the next run.
Dimensions use the face model's approximate centimetre scale. To use another
profile, pass `--helmet-fit path/to/profile.json`.

Pose estimation uses the installed MediaPipe face mesh on the unmirrored image
and the same camera projection as the 3D shell. The filter smooths small motions,
holds a missing observation for up to 150 ms, then hides the shell until the face
returns. The face shape and earcup offsets are estimates.

The original [helmet asset](holo/helmet/assets/helmet.glb) opens in Blender.
Its panels follow the three-quarter design contours. The ear guards, cheek
plates, brow and neck bands move independently. The two finishes use the
design sheet's sampled metal highlights and pick up reflections from the room.
Regenerate the mesh
from the repository root with `.\.venv\Scripts\python.exe tools/build_helmet.py`.
Video input and headless recording deploy the helmet on the first tracked face.
The built-in MP4 writer saves picture only. Rebuild the live sound cues with
`.\.venv\Scripts\python.exe tools/build_helmet_sounds.py`.
Voice and earcup input are enabled in the interactive webcam helmet preview.
File playback and unattended recording use the automatic deployment described above.

## What it does now

- Adjusts the Windows master volume for your current speakers or headphones using a pinch-and-drag gesture.
- Tracks 21 hand landmarks in real time using MediaPipe and a webcam.
- Displays a palm-anchored holographic HUD and a volume panel showing the current level and gesture state.
- Supports background volume control without a HUD window, so you can use gestures while working in other apps.
- Requires a deliberate pinch hold before adjusting volume, stops when you release or tracking is lost, and preserves the device's mute setting.
- Lets you pause volume gestures with **V** or run the visual HUD alone with `--no-volume --no-media`.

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
`run.bat --no-volume --no-media` for a visual-only HUD.
Processing prerecorded videos never changes device volume.

## Play/pause with two fingers

Hold **index and middle fingers still** in a peace sign with the ring and little
fingers folded for **0.6 seconds**. Playback toggles once. Lower the two fingers
or show an open palm for at least **0.35 seconds**, then repeat to toggle again.
Keeping the sign raised triggers once. Losing sight of the hand also keeps
the gesture latched until a visible release, preventing accidental repeats.

This works in both `run.bat` and `run-background.bat`. A floating **Play / pause**
confirmation appears when the command is sent. Windows routes the standard media
play/pause key to its selected media player, such as Spotify, a browser media
session for YouTube or Netflix, or a local player that supports media keys.
With several players open, Windows selects the recipient. Start playback in the
intended player first. Player support and browser media-key settings determine
whether a particular app responds.

Use `--no-media` to disable this gesture. Use `--no-volume --no-media` for a
visual-only HUD. Prerecorded video processing sends no media commands.

## Windows desktop gestures

Double-click `run-desktop.bat` to enable these gestures in the background, or
press **D** in the webcam HUD to toggle desktop controls. The regular background
launcher also accepts `--desktop`. Pinch volume, fist mute and peace-sign
playback work in the regular launchers.

The floating status card shows the pose the camera sees and tells you when to
hold, move or release. Action results appear in the same card. If the pose is
unclear or cropped, show one full hand with the wrist and fingertips in view.
An empty camera view stays quiet. Camera state changes show once in background
mode and appear in the HUD while the feed is blocked. If the webcam reports its
privacy shutter state, the app shows it directly. A sustained, nearly black feed
shows **Camera looks covered** when shutter reporting is unavailable.
To practice without changing your laptop settings, stop the running launcher
and double-click `run-gesture-check.bat`. It shows the camera and recognized
actions while keeping Windows controls untouched.

| Gesture | What it does |
| --- | --- |
| Closed fist for 1 second | Toggle Windows mute |
| Steady thumbs up or down for about ⅔ second, then keep holding | Raise or lower screen brightness in steps until you open your palm, lower your hand, or reach the display limit |
| Point with your index finger and move | Move the pointer relative to where it is. Lower your finger to reposition your hand. |
| Raise index and middle together, then move them up or down | Scroll in that direction in the foreground app or active browser tab. Start moving before holding still for play/pause. |
| Touch thumb to middle fingertip | Left-click. Keep the pinch away from your palm and hold briefly. |
| Hold out only your thumb and little finger for about 0.2 seconds | Right-click. A thumb-to-ring pinch still works. |
| Open palm, swipe left or right | Switch between running apps, grouped by their executable |
| Open palm, push toward the webcam | Minimize the foreground window. Keep your palm facing the camera and centered as you push. |
| Raise index, middle and ring fingers and hold still | Open Windows Task View after about 0.85 seconds |
| Raise the same three fingers and swipe left or right | Cycle individual windows, including multiple windows of the same app |

Form the pose and steady your hand for a moment before moving the pointer,
scrolling, swiping or pushing. For swipes, move sideways by about a palm width.
For clicks and mute, hold the pose steady until the command fires.
Keep the volume pinch steady before moving your hand up or down.
Between swipes and right-clicks, relax your hand or
take it out of view for half a second. Brightness uses the
display's Windows brightness interface, typically available on a laptop's
built-in panel. Keep the app running to use gestures over other apps.

For scrolling, start with the hand visible and move the two fingers vertically
by roughly half a palm width. Lower them to reset. Scrolling goes to the focused
window even if the pointer is over another app, and does not change tabs.
After scrolling, release the two-finger pose before using play/pause.

## Keys

`Q` / `Esc` quit | `D` desktop gestures on/off | `V` volume and mute gestures on/off | `H` HUD on/off | `L` joint circles | `E` extras | `M` mirror | `F` flip-check reverse | `S` screenshot (saved to `captures/`)

## Options

- `python main.py --camera 1` use another webcam
- `--quality 1` use the more accurate hand model (default in desktop and practice mode)
- `--quality 0` use the faster model if tracking is slow
- `python main.py --video clip.mp4 --out result.mp4` render a video file without a webcam
- `--show`, `--no-mirror`, `--width`, `--height`
- `--background` webcam gestures without the HUD window
- `--desktop` enable mouse, window and brightness gestures
- `--gesture-check` open the webcam preview to practice without sending system actions
- `--no-volume` disable system volume control
- `--no-media` disable peace-sign play/pause control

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
video exports. Press **Q** or **Esc** in the window to exit.

The optional helmet is under `holo/helmet/`. It does not change the normal
volume launcher. `model.py` defines poses, colors and animation states;
`controller.py` handles activation and animation timing for all three inputs.
`voice.py` listens for Jarvis, and `earcup.py` checks fingertip motion against the fitted right earcup.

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

The 12 reference landmark positions in `holo/helmet/tracking.py` are from
MediaPipe's [canonical face model](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/modules/face_geometry/data/canonical_face_model.obj),
distributed under the [Apache License 2.0](LICENSE-mediapipe).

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
