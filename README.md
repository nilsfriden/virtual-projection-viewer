# <img src="docs/icon.png" width="48" align="top" alt=""> Virtual Projection Viewer

Preview NDI video projected onto a 3D room model, live.

A lightweight alternative to TouchDesigner for checking multi-surface projection layouts while you edit.

![Virtual Projection Viewer window](docs/screenshot.png)

## What it does

- Receives a live NDI video stream (DaVinci Resolve, Premiere, OBS, etc.)
- Maps the video as a texture onto a `.obj` 3D model of the room
- Gives you a Maya-style orbit camera to move around the space
- Has controls for the camera, the model's position, picture rotation, resolution and brightness
- Lists NDI sources as they appear, and reconnects to the last one by itself
- Includes a test pattern for checking a model without a source
- Remembers the model, source, camera and settings between sessions

## Download

Get the Windows or macOS zip from [Releases](../../releases). NDI is included.

The macOS app is not notarized. The first time, allow it under System Settings > Privacy & Security, and let it find devices on your local network so it can see NDI sources.

## Run from source

Needs Python 3.10 or later (3.12 recommended).

```bash
pip install -r requirements.txt
python main.py
python main.py --model room.obj
```

## Controls

| Input | Action |
|---|---|
| Alt + left drag | Orbit |
| Alt + middle drag | Pan |
| Alt + right drag, or scroll | Zoom |
| F | Fit the camera to the model |
| Escape | Quit |

On a Mac, Alt is the Option key.

On the sliders, Shift-drag is ten times finer, double-click resets, and you can click the value to type one.

## Build

```bash
pip install -r requirements.txt
pip install pyinstaller
.\build.bat       # Windows
./build_mac.sh    # macOS
```

## Files

```
main.py        Application loop, window, input handling
theme.py       Colors, fonts and widgets
renderer.py    OpenGL shaders, texture management, scene rendering
camera.py      Maya-style orbit camera (target + azimuth/elevation/distance)
ndi_input.py   NDI discovery and frame capture, test pattern
obj_loader.py  Wavefront .obj parser with bounding box calculation
settings.py    JSON settings persistence
```

## License

MIT. Inter, the font in `assets/fonts`, is under the SIL Open Font License.
