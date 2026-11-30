@echo off
rem Start DataGraph. Drag a .dgp file onto this file to open it.
cd /d "%~dp0"
start "" pythonw -m dgapp %*
