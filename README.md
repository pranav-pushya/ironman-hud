# Holographic Hand Tracking HUD

dev/creator=tubakhxn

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

## Keys

`Q` / `Esc` quit | `H` HUD on/off | `L` joint circles | `E` extras | `M` mirror | `F` flip-check reverse | `S` screenshot (saved to `captures/`)

## Options

- `python main.py --camera 1` use another webcam
- `python main.py --quality 1` more accurate but slower hand model
- `python main.py --video clip.mp4 --out result.mp4` render a video file without a webcam
- `--show`, `--no-mirror`, `--width`, `--height`

## Fork it

1. Make a GitHub account and open the project page.
2. Click **Fork** (top right) to copy the project to your own account.
3. Clone your copy:

```
git clone https://github.com/YOUR-USERNAME/Holographic_Hand_Tracking_HUD.git
cd Holographic_Hand_Tracking_HUD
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
