# FrameFloat

**Your camera. Always in view. Nothing in the way.**

A minimal floating webcam preview for Windows, inspired by picture-in-picture video players. FrameFloat keeps a live camera feed above your other applications without a title bar, toolbar, or permanent controls.

![Platform: Windows](https://img.shields.io/badge/platform-Windows-0078D4) ![Python: 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB) ![GUI: Qt](https://img.shields.io/badge/GUI-PySide6-41CD52)

## Features

- **Frameless, always-on-top** window with an unobstructed live preview.
- Drag the image to move the window; resize from any edge or corner.
- Aspect-preserving center crop: no stretched faces or letterboxing.
- Low-latency, event-driven video pipeline that keeps the newest frame only.
- DirectShow and Media Foundation capture backends, with automatic fallback on Windows.
- Configurable camera, capture resolution, frame rate and pixel format.
- Optional live FPS diagnostics and horizontal mirror mode.
- Local camera processing only; no recording, streaming or cloud service.
- Exit with **Esc** when the window is focused, or via its context menu.

## Quick start

**Requirements:** Windows 10/11, a supported webcam, and Python 3.11 or newer (64-bit recommended).

From the project directory, create an isolated Python environment and install dependencies:

```powershell
.\setup.bat
.\run.bat
```

The default capture request is **1280 x 720, 30 FPS, MJPEG**. The camera driver may negotiate a different mode. No fixed FPS is guaranteed.

### Controls

| Input | Action |
| --- | --- |
| Left-drag the image | Move the window |
| Drag an edge or corner | Resize |
| Right-click | Open the minimal settings menu |
| `F` | Toggle live performance diagnostics |
| `M` | Toggle mirror mode |
| `Esc` | Close FrameFloat (when focused) |

### Capture settings

Pass options directly through `run.bat`:

```powershell
.\run.bat --camera 1 --stats
.\run.bat --resolution 1280x720 --fps 60 --stats
.\run.bat --resolution 640x480 --fps 30 --backend dshow --stats
.\run.bat --backend msmf --format auto --stats
```

| Option | Default | Description |
| --- | --- | --- |
| `--camera N` | `0` | OpenCV camera device index |
| `--resolution WxH` | `1280x720` | Requested capture dimensions |
| `--fps N` | `30` | Requested capture frame rate |
| `--backend auto\|dshow\|msmf` | `auto` | DirectShow first, then Media Foundation, then OpenCV automatic selection |
| `--format mjpg\|yuy2\|auto` | `mjpg` | Requested camera pixel format; `auto` leaves the choice to the driver |
| `--stats` | Off | Show real-time capture and paint statistics |
| `--mirror` | Off | Horizontally flip the preview |

Legacy syntax (`.\run.bat 1`) remains supported. Camera selection is by index at launch, not a live device picker. Restart the application to change capture settings.

## Performance by design

FrameFloat separates camera acquisition from the Qt GUI thread. It never maintains an unbounded queue of decoded frames, so a busy renderer does not build up seconds of stale video.

```text
 Camera / driver      Background capture         GUI thread
       |                      |                       |
       +---- read() --------->|                       |
                              |-- replace latest ---->|
                              |   frame + wake-up     |
                              |                       +-- borrowed BGR QImage
                              |                       +-- direct clipped paint
                              |                       +-- floating window
```

The application coalesces notifications while the GUI is busy. Unlike a periodic polling loop, it does not repeatedly convert and copy the same camera frame. The renderer wraps a contiguous BGR buffer in a `QImage`, retains its owner until replacement, and draws a centered source crop directly into the window. Qt may still perform its own pixel-format conversion or resampling internally. Nearest-neighbor scaling is intentional for the low-overhead preview.

A camera request for MJPEG can reduce USB bandwidth relative to uncompressed YUY2, but decoding consumes CPU. The best setting depends on the webcam and its driver. FrameFloat reports the negotiated format rather than assuming a request was honored. OpenCV's buffer-size hint is best-effort.

### Understand the diagnostics

Press `F` to enable the overlay:

| Metric | Meaning |
| --- | --- |
| **Capture FPS** | Measured rate of successfully decoded frames received by the worker |
| **Paint FPS** | Measured rate of unique frames drawn in `paintEvent`, not monitor refresh rate |
| **Resolution / format / backend** | Actual frame dimensions and driver-reported FOURCC/backend |
| **Requested / driver FPS** | Requested FPS versus the rate reported by OpenCV; not a measurement |
| **Skipped** | Captured frame sequences superseded before their first paint |
| **Frame age** | Time since the current frame returned from OpenCV; excludes unknown sensor and driver latency |

### Troubleshooting low FPS

1. Press `F` and compare **Capture FPS** with **Paint FPS**.
2. If capture FPS is low, test `--backend dshow` versus `--backend msmf`, or request `--format auto`.
3. Try `--resolution 640x480 --fps 30`. If the rate improves, test a higher mode supported by your camera.
4. If capture is fast but painting is slow, reduce the preview window size, close GPU/CPU-intensive applications and compare again.
5. Check Windows camera privacy permissions and close other applications using the camera. Some webcams also reduce their actual frame rate in low light due to exposure settings.

If the driver stops returning frames, the application shows a status message and preserves the last available image. Some camera drivers can block during opening or reading; the window does not wait indefinitely for that thread on exit.

## Build a standalone executable

Run this on Windows:

```powershell
.\build_exe.bat
```

PyInstaller packages the app into `dist\FrameFloat.exe`. This is a one-file, windowed build; the first launch can take a little longer while it unpacks dependencies. To pass options:

```powershell
.\dist\FrameFloat.exe --camera 1 --fps 60 --stats
```

The executable is not cross-compiled in this repository. Build and verify it on the target Windows machine before distributing it.

## Development

```powershell
.\setup.bat
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

```text
camera_overlay.py       Qt window, direct rendering, controls and CLI
camera_capture.py       Capture configuration, worker and backend fallback
framefloat_core.py      Latest-frame mailbox, rate measurement and crop geometry
requirements.txt        Runtime dependencies
requirements-build.txt  PyInstaller build dependencies
setup.bat               Create a local virtual environment
run.bat                 Launch from source
build_exe.bat           Build a standalone Windows executable
tests/                  Mailbox, capture, geometry and offscreen Qt smoke tests
.github/workflows/      Windows CI checks
```

Automated tests use synthetic frames rather than a real webcam. Actual camera FPS, driver negotiation and desktop compositor behavior must be checked on the target Windows computer. The default preview is rectangular; there is no global hotkey or camera recording.

## Project status

A small desktop utility focused on a responsive, distraction-free local preview. The current version prioritizes predictable frame delivery, a minimal interface and easy performance debugging over recording or broadcasting features.
