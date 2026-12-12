# Board readout, 2026-12-09

Read over SWD (ST-LINK/V2.1, OpenOCD, `reset_config none`). The core was not halted or reset; flash and RAM were read through the debug port while the firmware ran. The ST-LINK's virtual COM port (/dev/ttyACM0) gives no terminal response at 9600–921600 baud. It is not wired to the inverter UART.

## Chip
- Cortex-M3 r1p1, DPIDR 0x1ba01477, DBGMCU_IDCODE 0x20036410 (dev 0x414 high-density, rev 0x2003. That rev code is unusual for ST high-density parts, so this could be a clone)
- Flash size register: 128 KB. Unique ID 066dff53 50546572 87021519
- Read protection off (FLASH_OBR 0x03fffffc), no write protection (WRPR 0xffffffff)
- **IWDG is configured:** PR=2 (/16), RLR=0xF9F, about 1.6 s timeout. That is not the reset state, so the bootloader set it up and almost certainly started it. Answers review item R10.

## Flash layout
| Range | Content |
|---|---|
| 0x08000000–0x08000FC7 | Bootloader, 4 KB (SHA-256 of the 4 KB page: 678021ef…3fcc) |
| 0x08001000–0x0800E9EB | Application, 55 724 bytes |
| 0x0801F000 / F800 | CAN2 / CAN1 map pages: **blank, no CAN maps saved** |
| 0x0801F400 | Bootloader pin-init table: PC13 low, PB1 low (bootprec off), PA8–10 and PB13–15 low (PWM active high) |
| 0x0801FC00 | Parameter page: **blank, nothing ever saved. Every parameter is at its firmware default** |

## Firmware identity
- Self-reports `version` = **5.39.R-sine**, `hwver` = 3 (Tesla).
- Source is **upstream commit 5adabd9** ("Allow quadratic component in throttle pedal map"), which is the **upstream tag v5.40.R**. The tag says 5.40, but that commit's version string still reads 5.39.
- How it was identified: all 5 commits that report 5.39 were built (gcc 15.2). Only 5adabd9 and 13aaea0 have the same parameter and enum strings as the board (`potlinearity` present, `dout_brake` absent). The attribute table in flash has `potlinearity` max/default = 99.875 (99.9 in fixed point), which matches 5adabd9. 13aaea0 has 100.
- Not byte-identical to a local build. It was built with a different compiler, most likely the upstream release CI.
- **It is not the local tree** (1dfab85, 5.41, 56 084 bytes), and it predates the review in REVIEW_987.md. It lacks `dout_brake` (f681d5f) and the hidden-JSON-over-CAN change (9174990).

## Live RAM check
`Param::values[]` sits at 0x20000000 (141 entries). The RAM copy of the attribute table at 0x20000234 matches flash byte for byte, except `lasterr`'s unit pointer, which the firmware rewrites at runtime by design. **All 97 parameters and test parameters equal their defaults.** Full listing: `config_report.txt`, machine-readable: `live.json`.

## Against the 987 target table (REVIEW_987.md)
| Parameter | On board | 987 target | OK? |
|---|---|---|---|
| hwver | 3 Tesla | 3 | ✅ |
| potmode | **0 SingleRegen** | 2 CAN / 3 CANDual | ❌ **C1** |
| dirmode | 1 Switch | 1 | ✅ |
| tripmode | 0 AllOff | 0 | ✅ |
| idlemode / cruisemode | 3 Off / 0 Off | Off / Off | ✅ |
| chargemode | 0 | 0 | ✅ |
| controlid / controlcheck / nodeid / canspeed | 63 / 1 / 1 / 2 (500k) | 63 / 1 / 1 / 2 | ✅ |
| udcsw / udcmin / udcmax / udclim | 330 / 450 / 520 / 540 V | from pack | ⚠ defaults, pack not decided |
| potmin / potmax / regentravel / offthrotregen / brakeregen | 0 / 3500 / 30 / -30 / -50 | same as VCU | ⚠ check against VCU |
| ocurlim | **100 A** | LDU value | ❌ far too low for the LDU |
| il1gain / il2gain / udcgain / udcofs | 4.6875 / 4.6875 / 6.156 / 0 | LDU board values, calibrated | ❌ defaults |
| polepairs / encmode / numimp / fmax | 2 / Single / 60 / 200 Hz | LDU values | ⚠ check (LDU 2 pole pairs, 60 ppr is plausible) |
| boost / fweak / fslipmin / fslipmax / ampmin | 1700 / 90 / 1 / 3 / 10 | LDU tuning | ❌ defaults |
| snsm | 12 KTY83-110 | LDU motor sensor | ⚠ check. tmpm reads -20 °C |
| tmphsmax / tmpmmax | 85 / 300 °C | LDU values | ⚠ tmpmmax 300 is meaningless |
| iacmax / idcmax / idcmin | 5000 / 5000 / -5000 A | LDU / pack | ⚠ effectively unlimited |
| canperiod | 0 (100 ms) | check with VCU | ⚠ |

## Spot values when read (uptime 62.9 s)
opmode 0 Off, status 4 UdcBelowUdcSw, lasterr 0. **udc 209.5 V with no HV connected**: a fixed offset, see below. uaux 16.4 V, tmphs 0 °C (bottom of the Tesla table, see R9), tmpm -20 °C, pot/pot2 40 dig, potnom -29 % (offthrotregen, because potmode 0 reads the local pins), seldir Neutral, din_mprot/emcystop/ocur/desat all OK, din_start 0, canio 0, cpuload 2 %.

### Bench conditions (confirmed by the user)
Only logic power and the ST-LINK were connected: **no HV, no sensors, no throttle, no CAN**. 10 samples were taken 310 ms apart (uptime 813–816 s), and every reading was steady:

| Value | Reading | Meaning |
|---|---|---|
| udc | 209.0–210.0 V | **No HV, so this is a fixed offset.** About 1290 ADC digits at the default `udcgain` 6.156 and `udcofs` 0. `udcofs` must be calibrated so 0 V reads 0. Until then every udc check is wrong: `udcsw`, `udcmin`, `udclim`, and the R4/I6 start logic. If `udcsw` were set below ~210 V, the inverter would pass the "HV present" start check with no HV at all |
| tmphs | 0 °C | Open sensor reads at the **cold** end of the Tesla table, so derating would never start. **Confirms R9** |
| tmpm | -20 °C | Open sensor (snsm KTY83-110) also reads **cold**. **Confirms R9** for the motor sensor |
| uaux | 16.44 V with a 12 V supply | **ADC saturated**: 16.44 × 249 (hard-coded divisor, vehiclecontrol.cpp:473) ≈ 4093 of 4095. The pin has no 12 V divider on this board, or is used for something else. Display only, nothing acts on it. It cannot be calibrated by a parameter. Ignore it, or make it Tesla-aware in the 987 build |
| pot / pot2 | 40 / 40–42 dig | Unwired inputs sit near 0. With `potmode` 0 the inverter acts on them |
| il1 / il2 | 0 A | As expected, nothing switching |

## Files
- `flash_128k.bin`: full flash dump. SHA-256 482e988c…33fb
- `ram_20k.bin`: RAM snapshot at the same time
- `config_report.txt`, `live.json`: decoded parameters and spot values
- `parse_attrs.py`: extracts the attribute table from the flash dump

## Update, same day: flashed the local 5.41 build
- Flashed `stm32_sine.bin` (HEAD 0655476, SHA-256 5ea24276…4e37, 56 084 bytes) to **0x08001000** with OpenOCD `flash write_image erase` + `verify_image`. Only the application pages were erased (up to 0x0800EBFF).
- Check after flashing (new full dump): the bootloader is byte-identical, the app matches the binary, the rest of the app region is blank, and the pages from 0x0801F000 up (CAN maps, pin-init, params) are unchanged.
- Runs: `version` 5.41.R-sine, `hwver` 3 Tesla, opmode Off, lasterr NONE, cpuload ~2 %. **All 142 parameters are still at defaults**, because nothing was ever saved. Same udc offset (209 V) and cold readings from the open sensors.
- Rollback: flash `flash_128k.bin` (the 5.40.R image) back at 0x08000000, or only its 0x1000–0xEFFF range at 0x08001000.

## Update: potmode = 2 (CAN) saved
- There is no terminal or CAN link here, so the save was done over SWD. `param_page.bin` was built the way `parameter_save()` builds it: one {key, 0xFF, flags, value} entry per TYPE_PARAM, indexed by parameter number, 127 slots, and the STM32 CRC (`crc.py`) over 254 words at offset 1016. It was built from the live RAM values with only `potmode` changed (0 → 2). The CRC routine was first checked against the bootloader pin-init page (stored 5a73a233, computed 5a73a233).
- The page was written to 0x0801FC00, verified, and the board reset. After boot `potmode` = 2 was loaded from flash, which confirms the CRC. It is the only parameter that differs from default. pot and potnom now read 0. Flash outside the page is unchanged.
- To add more parameters the same way, rebuild the page from live RAM with the new values. Or, once CAN is up, use `oic`/SDO set + save. Note: the VCU's `ConfigCANOI` sequence ends with an SDO "save all", which writes the inverter's RAM parameters, so anything set but not saved goes to flash at that point.

## Update: udc offset calibrated, udcofs = 1290
- With no HV connected, 30 samples of the raw filtered udc ADC value (`VehicleControl::udcFiltered`, 0x2000156c) over 6 s gave 1289–1291, mean 1290.17, σ 0.52. `udcofs` = 1290 was saved with `buildpage.py` (it builds the page from live RAM plus `name=value` changes, with a range check). It was read back after reset.
- After reset: udc reads -0.31 to -0.16 V (mean -0.20 V; raw mean 1288.7, about 1.4 counts of settling or drift). Saved non-defaults: `udcofs` 1290 and `potmode` 2.
- **`udcgain` is still the default 6.175** (6.156 in fixed point). It needs a known voltage on the DC link, or the LDU board's documented value. The offset assumes the sense chain reads a true zero on the bench (logic power only). Confirm with a two-point check when the gain is calibrated.
- **R8 confirmed:** with udc now reading about 0, `lasterr` = 10 PRECHARGE 5 s after every boot (`udc < udcsw/2` with `prec_out` on). It is one-shot (`prec_out` is cleared), sets `err_out`, and is cleared at the next start. Before calibration, udc read 210 V > 165 V, which hid it.
- From here on the probe is an ST-LINK/V2 (0483:3748, no virtual COM port). The same OpenOCD `interface/stlink.cfg` works.

## Update 2026-12-11: udc calibrated at the logic-board input (udcofs 11, udcgain 3.71875)
**The 12-09 `udcofs` = 1290 was wrong.** UDC_SENSE_HIGH was unconnected, so 1290 was the level of an open input, not a zero. On this board UDC_SENSE_HIGH goes through 3.3 kΩ to PC3 (ADC1 channel 13), measured against GND. UDC_SENSE_LOW is not connected. The HV front end is on the Tesla power board: about 3 mV at UDC_SENSE_HIGH per bus volt (Damien's measurement, per diyelectriccar). The 3.3 V rail measured 3.29 V.

Bench points: **bench only, logic board not connected to the motor or the Tesla power board.** A bench supply drove UDC_SENSE_HIGH against GND (setpoints 1.25 V and 1.35 V; 0 V by shorting the input to GND). The meter at the pin read 1.26 V and 1.36 V, and **the meter readings were used for the fit**. 40 samples each of `udcFiltered`:

| Pin (meter) | Raw counts | Fit | Residual |
|---|---|---|---|
| 0 V (shorted) | 11.5 | 11.5 | 0 |
| 1.26 V | 1573 | 1573.6 | −0.6 |
| 1.36 V | 1698 | 1697.6 | +0.4 |

Fit: 1239.8 counts per pin volt, offset 11.5. **`udcofs` = 11; `udcgain` = 1239.8 × 0.003 = 3.719, so 3.71875** (fixed point). `editpage.py` changed only those two entries in the CRC-verified `param_page2.bin` (now `param_page3.bin`). The page was written, CRC-verified on chip, and the board reset. After boot the live values are udcgain 3.71875 and udcofs 11, and udc reads 0.25 V with the input shorted (noise ±1.5 V). Saved non-defaults: udcgain, udcofs, potmode 2.

- **This calibrates only the logic-board ADC path.** The bus-volt gain depends on the 3 mV/V front-end figure on the Tesla power board, which was not connected. Verify once the board is installed on the LDU, with a known DC bus voltage measured by a meter.
- **New finding: an open UDC sense input reads ~344 V.** Open, the pin floats at about 1290 counts, which is (1290 − 11) / 3.72 ≈ 344 V, above the default `udcsw` 330 V. A broken or unplugged sense lead would pass the start check and blind the overvoltage trip (same kind of failure as R9). Proposal: a pull-down on the input, or a firmware plausibility check.
- **Probe:** the ST-LINK/V2 clone gives corrupted bulk reads (flash dumps differ run to run) and reports the target at 2.06 V (the rail is really 3.29 V). Single reads with retry and agreement checks, and halted on-chip CRC verify (`verify_image`), are reliable. Bulk dumps through this probe are not.

## Update 2026-12-11: over-current limit, ocurlim -400, il1gain/il2gain -1 (conservative testing values)
**`ocurlim` = -400 A is a conservative value for first testing. Tune it later** toward what the sport LDU's power stage can take. The motor is the **sport (performance) LDU**.

- Source: Damien Maguire's public LDU board parameter files (github.com/damienmaguire/Tesla-Drive-Unit, 2017–2018, original board and older firmware). All use `il1gain`/`il2gain` = -1 dig/A. `ocurlim` is -300 (LV bench), **-400 (`params_tesla_hvdc_osv2.txt`)** or -2500 (`Motorsport_drift_Params.json`). None is labelled for the sport unit.
- With gains of -1, the comparator thresholds are 2048 ± `ocurlim` counts = ± `ocurlim` A (`SetCurrentLimitThreshold()`). The sign of `ocurlim` matches the gain sign, per the wiki. **-2500 clamps both thresholds to the ADC rails, which disables the comparator trip** (desat protection only). Do not use it without deciding that on purpose.
- Written with `editpage.py` (`param_page3.bin` was CRC-verified on chip first, then `param_page4.bin` written and CRC-verified). After reset the live values were: ocurlim -400, il1gain -1, il2gain -1, udcgain 3.71875, udcofs 11, potmode 2. **TIM4 CCR2/CCR3 = 1648/2448 = 2048 ± 400** (the midpoint is the default `ilofs`; it is recalibrated when PWM starts).
- **The gains still need checking against a known phase current** on the LDU.
- **udcgain conflict:** those files use `udcgain` 6.09–7.59, about 5–6 mV per bus volt, against the 3.72 derived from the 3 mV/V figure. The board revision may differ. **This makes the known-HV-bus check of `udcgain` essential** before relying on `udc` (`udclim`, `udcsw`).

## Update 2026-12-11: CAN SDO access tested
- Adapter: CANable 2.5 with slcan firmware (16d0:117e) on /dev/ttyACM0, 500 kbit/s, no sudo needed. python-can 4.6.1 in `/home/scotts/projects/STM/.venv-can`. Tool: `oi_sdo.py` (read/write by parameter id via index 0x21xx, `save` = 0x5002 sub 0, `listen`).
- On the bus: the **987 BMS** (0x3E2–0x3E5, 0x400–0x405, 0x410–0x412). No VCU frames (0x3E1 or 0x3F) were seen in 5 s. The inverter is silent apart from SDO replies (no CAN maps). There are no ID conflicts with SDO 0x601/0x581.
- **Read over CAN**, matching SWD: ocurlim -400, il1gain -1, il2gain -1, udcgain 3.71875, udcofs 11, potmode 2.
- **Write over CAN (live, not saved):** ocurlim -300 → OK, read back -300. Over SWD, RAM showed -300 and TIM4 CCR2/CCR3 1748/2348 (2048 ± 300; `Param::Set` → `Change()` re-applies the threshold at once). Restored -400 → OK. SWD showed -400 and 1648/2448. The flash page was not touched.
- **Range check:** writing udcofs = 5000 (range 0–4095) was refused with abort 0x06090030 (value out of range). udcofs stayed at 11.
- **Save over CAN** (0x5002 sub 0, opmode 0 Off) → OK. The board then restarted (uptime 10.9 s, see below), and over CAN all six settings read back the same. **The parameter page the firmware saved is byte-identical to `param_page4.bin`**, which was written earlier over SWD (32/32 chunks, each read twice and matched). So the hand-built SWD pages match the firmware's own save format exactly.
- The save also writes the **CAN map page** (0x0801F800, blank before): 629 non-FF bytes. These are not maps. All 10 send and 10 receive entries have `first` = 50 (MAX_ITEMS = empty). The rest is uninitialised `canId` and position-map memory that libopeninv writes as is. Over SDO, the map reads at 0x3100 and 0x3180 both abort with 0x06020000 (no maps).
- **The watchdog runs while the debugger halts the core:** after a halt of about 1.6 s or more the IWDG resets the chip (DBG_IWDG_STOP not set), which also confirms R10. A failed OpenOCD step after `halt` can skip `resume`. Use a script that always resumes (catch, then `resume`), or expect a watchdog reset.
