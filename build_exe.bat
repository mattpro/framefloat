@echo off
python -m pip install -U pyinstaller
pyinstaller --noconfirm --onefile --windowed --name CameraOverlay camera_overlay.py
pause
