# AMS GUI

Shows all cell voltages and temperatures of the AMS over the USB cable of the Nucleo board.

    pip install -r requirements.txt
    python main.py              # or: python main.py --simulate

The firmware must be built with `PRINT_INFO_GUI`.

- **Connection > Port**: normally automatic (ST-LINK port). Choose the port when several other USB serial adapters are plugged in.
- **Settings**: warning levels, color mode, update rate, recording folder.
- Recordings and events are CSV files in `Documents/AMS_GUI`. **File > Open recording** plays them back.

| File | Content |
|---|---|
| `ams/protocol.py` | Firmware text format, limits, sensor channels. Change this when the firmware output changes |
| `ams/link.py` | Serial thread: finding the port, polling, reconnecting |
| `ams/window.py`, `ams/pack_view.py`, `ams/trend.py`, `ams/dialogs.py` | Windows |
| `ams/theme.py` | Color modes |
| `ams/recorder.py`, `ams/alarms.py`, `ams/simulator.py`, `ams/config.py` | CSV, warnings, simulated AMS, saved settings |
| `bak/v1` | The GUI before the rewrite |

Tests: `python tests/test_protocol.py` and `python tests/test_link.py` (no hardware needed)

Build the exe: `python -m PyInstaller AMS_GUI.spec`
