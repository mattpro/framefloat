# FrameFloat

FrameFloat keeps your webcam visible in a frameless, always-on-top window on Windows. The preview resizes without stretching and camera frames stay on your PC.

**[Download FrameFloat.exe for Windows (64-bit)](https://github.com/mattpro/framefloat/releases/latest/download/FrameFloat.exe)** · [Release notes](https://github.com/mattpro/framefloat/releases/latest)

Open the downloaded EXE on Windows with a webcam connected. The standalone build includes its Python dependencies.

## Switch cameras

Right-click the preview and open **Camera**. Select **Camera 0** or **Camera 1** to switch in the same window. For another device, select **Other index…**. Camera indexes start at `0`.

## Resize and rotate the preview

Right-click the camera image to open **Preview size**. Choose Small (320 px), Medium (480 px), Default (640 px), Large (960 px), Extra large (1280 px), or **Custom size…**. The size is the preview's longest edge in screen pixels, independent of the capture resolution. Presets preserve the current window aspect ratio and fit the available screen.

Open **Rotation** to turn the preview clockwise or counterclockwise in 90° steps, or select 0°, 90°, 180°, or 270° directly. The window switches between landscape and portrait automatically. Mirroring remains horizontal in screen coordinates. Size and rotation stay unchanged when switching cameras.

Rotation is applied by the painter without allocating a separate rotated camera frame.

## Controls

| Input | Action |
| --- | --- |
| Drag the preview | Move the window |
| Drag an edge or corner | Resize |
| Right-click | Open the preview menu |
| `F` | Toggle FPS diagnostics |
| `M` | Mirror the preview |
| `Esc` | Close the focused window |

FrameFloat requests 1280 × 720 at 30 FPS with MJPEG. Press `F` to see the camera mode and measured frame rates. If the preview is blank, check Windows camera permissions and close other apps using the webcam.

You can also set the starting camera and capture mode from PowerShell in the folder containing the EXE.

```powershell
.\FrameFloat.exe --camera 1 --resolution 640x480 --fps 30 --stats
```

Add `--backend dshow` or `--backend msmf` to try a different Windows capture backend.

## Develop and build

Install Python 3.11 or newer on Windows. Run these commands from the repository folder.

```powershell
.\setup.bat
.\run.bat
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\build_exe.bat
```

The build produces `dist\FrameFloat.exe`.
