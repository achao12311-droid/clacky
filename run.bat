@echo off
cd /d "%~dp0"
python -c "import numpy, sounddevice, pynput, customtkinter, soundfile, pystray, PIL" 2>nul || python -m pip install -r requirements.txt
start "" pythonw -m clacky
