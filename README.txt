CAMERA OVERLAY

Funkcje:
- bezramkowe okno
- Always on Top
- przeciaganie lewym przyciskiem myszy
- skalowanie przez przeciaganie krawedzi lub rogow
- Esc zamyka aplikacje

Uruchomienie:
1. Zainstaluj Python 3.11 lub 3.12.
2. W tym katalogu wykonaj:
   pip install -r requirements.txt
3. Uruchom:
   python camera_overlay.py

Inna kamera:
   python camera_overlay.py 1
   python camera_overlay.py 2

Budowa EXE:
   build_exe.bat

Gotowy plik pojawi sie jako:
   dist\\CameraOverlay.exe

Uwaga:
Esc jest obslugiwany, gdy okno CameraOverlay ma fokus.
