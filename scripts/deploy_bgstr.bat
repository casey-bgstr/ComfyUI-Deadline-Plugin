@echo off
rem Deploy the BGSTR ComfyUI Deadline plugin to \\10.20.1.5\DeadlineRepository\custom\plugins\ComfyUI
rem Usage: deploy_bgstr.bat            (deploy)
rem        deploy_bgstr.bat -DryRun    (preview only)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy_bgstr.ps1" %*
set EXITCODE=%ERRORLEVEL%
if not "%EXITCODE%"=="0" echo Deploy FAILED (exit %EXITCODE%).
pause
exit /b %EXITCODE%
