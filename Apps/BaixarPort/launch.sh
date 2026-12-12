#!/bin/sh
export PATH="/mnt/SDCARD/System/bin:$PATH"
export LD_LIBRARY_PATH="/mnt/SDCARD/System/lib:/usr/trimui/lib:$LD_LIBRARY_PATH"
export PYSDL2_DLL_PATH="/usr/trimui/lib"
export PYTHONPATH="/mnt/SDCARD/Apps/PortMaster/PortMaster/exlibs:$PYTHONPATH"
export SDL_GAMECONTROLLERCONFIG_FILE="/mnt/SDCARD/Apps/PortMaster/PortMaster/gamecontrollerdb.txt"

echo 1 >/tmp/stay_awake
python3 /mnt/SDCARD/Apps/BaixarPort/baixar_port_gui.py >/mnt/SDCARD/Apps/BaixarPort/last_run.log 2>&1
rm -f /tmp/stay_awake
