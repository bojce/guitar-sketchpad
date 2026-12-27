@echo off
rem Guitar SketchPad with typed commands
title Guitar SketchPad
chcp 65001 >nul
doskey sp="%~dp0python\python.exe" -I "%~dp0run.py" $*
cd /d "%USERPROFILE%"
echo Guitar SketchPad. Type sp and a command, for example:
echo   sp devices          list audio devices
echo   sp record           (inside a jam's folder)
echo   sp help             all commands
cmd /k
