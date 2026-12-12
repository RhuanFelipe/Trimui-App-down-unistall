#!/bin/sh
export PATH="/mnt/SDCARD/System/bin:$PATH"
export LD_LIBRARY_PATH="/mnt/SDCARD/System/lib:/usr/trimui/lib:$LD_LIBRARY_PATH"
export PYSDL2_DLL_PATH="/usr/trimui/lib"
export PYTHONPATH="/mnt/SDCARD/Apps/PortMaster/PortMaster/exlibs:$PYTHONPATH"

echo 1 >/tmp/stay_awake
python3 /mnt/SDCARD/Apps/LimparPorts/limpar_ports.py >/mnt/SDCARD/Apps/LimparPorts/last_run.log 2>&1
rm -f /tmp/stay_awake
