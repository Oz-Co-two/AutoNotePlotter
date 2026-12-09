@echo off
rem License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
rem automap app (Auto Note Plotter) in the browser: start the server, then open http://127.0.0.1:8765/ once it answers.
rem Stop with stop.bat, the Quit button in the page, or by closing this window. The window app is the other .bat file.
rem Keep comments ASCII: with chcp 65001, cmd misreads lines after a non-ASCII comment line.
rem If an app with the same settings is already running, server.py does not start another one: it opens that app
rem (its tab or window) and exits with 0, or prints why and exits with 3 (the pause at the end keeps it readable).
chcp 65001 >nul
cd /d "%~dp0.."
echo Auto Note Plotter を起動しています…（パソコンを起動し直した直後などは 30 秒ほどかかることがあります。準備ができるとブラウザが開きます）
".venv\Scripts\python.exe" app\server.py %*
if errorlevel 1 pause
