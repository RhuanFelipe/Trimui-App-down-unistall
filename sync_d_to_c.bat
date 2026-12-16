@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sync_d_to_c.ps1" -Watch
