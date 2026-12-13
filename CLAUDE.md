# CLAUDE.md

Firmware of the inverter in the Porsche 987 EV conversion: OpenInverter `stm32-sine`, sine build, on the OpenInverter board for the Tesla motor. `upstream` is `jsphuebner/stm32-sine`: never push to it. Work is on branch `987-review`.

This code switches high voltage and drives the motor. Never flash, reset, or change or save parameters without the user's go-ahead.

- `Documentation/REVIEW_987.md`: review for the conversion, findings R1 onwards, parameters
- `Documentation/board_readout_2026-12-09/README.md`: the bench board, its settings and how they were written
- `../Stm32-vcu/Documentation/SYSTEM_INTERFACE.md`: how the inverter, VCU and BMS fit together (draft)

## Bench

- The BMS, VCU and inverter each have an ST-Link. `make flash` and `make reset` find the one connected to the inverter by its chip id (0x410) with `tools/openocd_inverter.tcl`, so the ST-Links can be swapped. They stop if there is none or more than one, and check the id again before writing. Own `openocd` commands need `-f tools/openocd_inverter.tcl` too, otherwise OpenOCD takes any ST-Link.
- The chip id is 0x410 (medium density, 128 KB). The board readout says 0x414, a misreading of its own value 0x20036410.
- The scan is shared: `../987-Conversion-BMS/tools/board_probe.tcl`.
- **The ST-Link V2 clone is unreliable on this board** (2026-12-12: wrong or failed reads in about a quarter of the connections, at any speed from 100 to 1000 kHz). Use another ST-Link for flashing.
- `make flash` with this script has not been run on the board yet (2026-12-12). It writes from 0x08001000; the bootloader and the settings pages stay.
- The CANable is shared with the BMS and VCU work and only one program can have it open: close it after use.
