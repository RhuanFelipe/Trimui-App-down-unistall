#!/bin/sh
export PATH="/mnt/SDCARD/System/bin:$PATH"
export LD_LIBRARY_PATH="/mnt/SDCARD/System/lib:/usr/trimui/lib:$LD_LIBRARY_PATH"

APP_DIR="/mnt/SDCARD/Apps/BaixarPort"
LOG_FILE="$APP_DIR/last_run.log"

python3 "$APP_DIR/baixar_port.py" 2>"$LOG_FILE"
killall -2 SimpleTerminal 2>/dev/null
