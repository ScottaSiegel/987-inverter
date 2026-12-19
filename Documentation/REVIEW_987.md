# Review for the 987 conversion

Code review of this firmware as the motor controller of the Porsche 987 conversion: Tesla large drive unit (LDU, induction motor) with an OpenInverter board, commanded over CAN by the ZombieVerter VCU (`../Stm32-vcu`, device class `Can_OI`). The BMS (`../987-Conversion-BMS`) owns precharge and the contactors.

- **Reviewed:** `1dfab85`, identical to `upstream/master` (jsphuebner/stm32-sine, 2026-05-10), libopeninv `78e3f72`. Sine build only (`CONTROL=SINE`), since the LDU is an induction motor.
- **Read in full:** `stm32_sine.cpp`, `vehiclecontrol.cpp`, `pwmgeneration.cpp`, `pwmgeneration-sine.cpp`, `throttle.cpp`, `inc_encoder.cpp`, `hwinit.cpp`, `invertersdo.cpp`, `terminal_prj.cpp`, `temp_meas.cpp`, `param_prj.h` and the IO headers. From libopeninv: the CAN SDO server, the CAN map receive path and `Param::Set`.
- **Not reviewed:** the FOC files, charger modes (boost/buck), encoder modes other than AB and single channel, `sine_core`/`fu`, the rest of libopeninv, and libopencm3.
- **Markups:** each finding has a `// 987 REVIEW <id>` comment at the code it refers to (`grep -rn "987 REVIEW" src`). They are comments only: the `stm32_sine.bin` they build is byte-identical to the unmarked build (SHA-256 `5ea24276…4e37`, text 51428). Line numbers below are in the marked-up files.
- **Verified:** clean build with Arm GNU 15.2.Rel1 (one existing warning: `main` with a linkage specification) and the host tests (`make -C test`, all pass). Nothing was tested on hardware. Every finding comes from reading the code.

IDs: **R** = safety or behaviour, **I** = the VCU interface, **C** = configuration, **U** = upstream bugs with no effect on the 987.

## Summary

| ID | Finding | Severity |
|----|---------|----------|
| R2 | After a trip, a held start signal puts the inverter straight back in RUN with the PWM still armed | High |
| R3 | Any node on the powertrain bus can start the motor (SDO start command, CAN RX map onto `opmode`), bypassing the start checks | High |
| R1 | Loss of the VCU's 0x3F frame does not stop the inverter. It stops switching only if `dirmode` drops to neutral | High (config dependent) |
| R4 | Low DC voltage in RUN does not stop the inverter: it keeps switching through a BMS open or precharge | High (system sequence) |
| R11 | PC11 (`vtg_out`) drives the board's DC link discharge (schematic, to confirm). Stock firmware switches it on below `udcmin`, which at the saved 450 V is the whole 987 pack range: discharge on during precharge and driving | High (to confirm) |
| C1 | `potmode` must be CAN (2). Left at 0, the inverter reads its own unwired throttle pins while start and direction come from CAN | High (config) |
| I1–I7 | VCU interface: timing, CRC, counter lockout, 0x190 layout, pedal scaling, a VCU-side array overrun | Medium |
| R5–R10 | Overvoltage latency, BMS input ignored on Tesla hardware, rough idc estimate, precharge error noise, temperature sensor faults, watchdog | Low to medium |
| U1–U4 | Upstream bugs with no effect today | Low |

## Safety and behaviour

### R1. CAN loss does not stop the inverter (high, depends on configuration)

[vehiclecontrol.cpp:403](../src/vehiclecontrol.cpp#L403), [vehiclecontrol.cpp:686](../src/vehiclecontrol.cpp#L686), `SelectDirection()` at [vehiclecontrol.cpp:227](../src/vehiclecontrol.cpp#L227)

When 0x3F stops for 500 ms (`CAN_TIMEOUT`, [vehiclecontrol.cpp:37](../src/vehiclecontrol.cpp#L37)) the inverter clears `canio` (start, brake, forward, reverse) and returns zero throttle, and posts `CANTIMEOUT`. It does **not** leave RUN. Whether the motor stops switching then depends on `dirmode`:

- `dirmode` 1 (Switch) or 3: no forward or reverse gives neutral, `seldir` = 0, and `Run()` turns the outputs off. Safe, but only after the 500 ms timeout plus up to 100 ms (`SelectDirection()` runs in the 100 ms task).
- `dirmode` 0 or 2 (Button): neither button keeps the last direction. The inverter keeps switching at `ampmin`.
- `dirmode` 4 (DefaultForward): no reverse means forward. The inverter keeps switching, and with `idlemode` not Off it makes creep torque with no VCU at all.

The VCU sends 0x3F only while it is in RUN ([Can_OI.cpp:134](../../Stm32-vcu/src/inverters/Can_OI.cpp#L134)). Every normal VCU switch-off therefore looks like a CAN loss to the inverter, which stays in RUN.

**Proposal:** go to `MOD_OFF` on CAN timeout while in RUN (as a trip does) and require a fresh start. Until then, `dirmode` must be 1 (C1).

### R2. A trip is undone while start is held (high)

[stm32_sine.cpp:197](../src/stm32_sine.cpp#L197), trip handler `tim1_brk_isr()` at [pwmgeneration.cpp:159](../src/pwmgeneration.cpp#L159)

On a desaturation, overcurrent, emergency stop or motor protection trip, the break input clears the timer's main output (MOE) in hardware. The interrupt then sets `opmode` = OFF, disables the break interrupt, and sets `tripped`. On the next 10 ms tick, if the start conditions hold and `din_start` is still high, `newMode` = RUN and `opmode` goes straight back to RUN:

- `initWait` is still -1 from the previous run, so neither the OFF branch nor the `initWait == 0` branch runs. `PwmGeneration::SetOpmode()` is never called and the PWM stays configured for RUN.
- `PwmGeneration::Run()` calls `timer_enable_break_main_output()` on every PWM cycle while `amp` and `dir` are non-zero ([pwmgeneration-sine.cpp:68](../src/pwmgeneration-sine.cpp#L68)). The outputs come back as soon as the break input clears, with no current offset recalibration.
- The break interrupt stays disabled, so later trips switch the outputs off in hardware but post no error.
- `ErrorMessage::UnpostAll()` ([stm32_sine.cpp:216](../src/stm32_sine.cpp#L216)) runs on every tick while start is held.

The VCU holds the start bit for 3 s after it enters RUN ([Can_OI.cpp:147](../../Stm32-vcu/src/inverters/Can_OI.cpp#L147)). A trip in that window with the pedal released resumes switching at once. With an overcurrent comparator, which clears as soon as the current falls, this becomes repeated retries into the fault. Repeated retries into a desaturation fault can destroy the power stage. `tripmode` = AutoResume does the same on purpose. It must stay AllOff (C1).

**Proposal:** start on the rising edge of `din_start` only; latch `tripped` until a fresh edge; call `PwmGeneration::SetOpmode(MOD_OFF)` from the trip path. On the VCU side, make the start bit a short pulse (about 200 ms). **To confirm on the bench without HV:** force a break (for example the emergency stop input, if it drives the break on this board) while start is held, and watch `opmode` and the gate outputs.

### R3. Start without the start checks (high)

[invertersdo.cpp:39](../src/invertersdo.cpp#L39), [terminal_prj.cpp:76](../src/terminal_prj.cpp#L76), [stm32_sine.cpp:388](../src/stm32_sine.cpp#L388), libopeninv `canmap.cpp:160`

The start conditions in `Ms10Task` (udc ≥ `udcsw`, emergency stop and motor protection inputs OK, pedal not pressed, brake seen) can be bypassed three ways:

1. **SDO command** `0x5002` subindex 4 sets `opmode` to any value below `MOD_LAST`, including ManualRun and Sine, from any node on the bus.
2. **Terminal `start`** does the same, and also calls `PwmGeneration::SetOpmode()` at once, so PWM starts without the 100 ms wait and the current offset calibration.
3. **CAN RX map:** a received map onto a display value (`opmode`, `seldir`, `din_start`, `din_forward`…) is written with `Param::SetFloat()`, with no range check. `UpgradeParameters()` removes maps only for `pot`, `pot2`, `canio`, `cruisespeed` and `regenpreset`.

On the 987 the powertrain bus also carries the BMS, the charger, the current sensor and service tools (CANable with `oic`, the BMS PC tool). A wrong map, a slip in `oic` or a misbehaving node can start the motor. The SDO write path is safe for display values: their range is 0 to 0, so only `opmode` = 0 (stop) is accepted.

**Proposal for the 987 build:** accept the SDO start command only for `MOD_RUN`, and only if the same conditions as `Ms10Task` hold; or remove it. Refuse RX maps to display values except a short whitelist, and remove any map onto `opmode`, `seldir` or `din_*` at boot. Keep `start` on the terminal for bench work, but have it take the normal start path.

### R4. Low DC voltage in RUN does not stop switching (high, system sequence)

[stm32_sine.cpp:161](../src/stm32_sine.cpp#L161), [pwmgeneration-sine.cpp:61](../src/pwmgeneration-sine.cpp#L61)

`udcsw` is checked only to start. Once in RUN:

- With a direction selected the inverter keeps switching even at zero torque: `ampnom` falls to `ampmin` (10 % by default) at slip `fslipmin` to keep the rotor magnetised. Only `amp` = 0 or `dir` = 0 turns the outputs off.
- `UdcLimitCommand()` cuts positive torque to zero below `udcmin`, but that still leaves the `ampmin` switching.

So if the BMS opens the contactors, or precharges, while the inverter is in RUN with a direction, the inverter keeps switching on a collapsing or rising DC link. A precharge into a switching inverter loads the precharge resistor and may fail the BMS's precharge check. Induction motor plus OFF is safe at any speed: with no excitation there is no back-EMF, unlike a permanent magnet motor.

**Proposal:** in RUN, go to OFF when udc stays below `udcsw` for, say, 50 ms. In `SYSTEM_INTERFACE.md` (VCU repo) the sequence must say: the VCU drops direction and run before it asks the BMS to open, and asserts them only after the BMS reports HV ready.

### R5. Overvoltage stop is one tick late (low)

[stm32_sine.cpp:133](../src/stm32_sine.cpp#L133)

`Ms10Task` reads `opmode` before `ProcessUdc()` sets `MOD_OFF` on udc > `udclim`. That tick still applies torque; the stop takes effect on the next tick, 10 ms later. The VCU had the same pattern (VCU `KNOWN_ISSUES`). The inverter's own `dcsw_out` and `prec_out` are cleared too, but they are unwired on the 987. **Proposal:** read `opmode` after `ProcessUdc()`, or act on its result in the same tick.

### R6. The BMS input has no effect on Tesla hardware (info)

[vehiclecontrol.cpp:295](../src/vehiclecontrol.cpp#L295), [stm32_sine.cpp:219](../src/stm32_sine.cpp#L219)

On `HW_TESLA` the BMS pin is the temperature multiplexer output, so `BmsLimitCommand()` and the charge stop are skipped. That also skips the CAN `canio` BMS bit (32), even though `din_bms` shows it. The VCU does not send that bit, and limits torque by capping the pedal value instead (I5). Do not rely on it.

### R7. The DC current estimate is approximate (medium, design)

[pwmgeneration-sine.cpp:267](../src/pwmgeneration-sine.cpp#L267)

In sine mode `idc` is estimated from amplitude × phase RMS × √3/√2, with no power factor and a sign taken from the slip. `idcmax` and `idcmin` limit on this estimate. The BMS draw and charge limits currently reach the inverter only as the VCU's capped pedal value and `regenpreset` (I5, I7): open loop in torque percent, not amps.

**Proposal (later):** as a second layer, the VCU writes the BMS limits into `idcmax` and `idcmin` over a CAN map. `Param::Change()` already has a fast path for them ([stm32_sine.cpp:301](../src/stm32_sine.cpp#L301)). Calibrate the estimate against the current sensor on the bench first.

### R8. The inverter's own precharge logic adds error noise (low)

[stm32_sine.cpp:439](../src/stm32_sine.cpp#L439), [vehiclecontrol.cpp:533](../src/vehiclecontrol.cpp#L533)

`prec_out` is switched on at boot, and `ERR_PRECHARGE` is posted if udc < `udcsw`/2 five seconds after boot. On the 987 the BMS precharges and these outputs stay unwired (decided, VCU `SYSTEM_INTERFACE.md`). The error will appear on most key-ons, and the error buffer holds only 4 entries ([errormessage_prj.h:4](../include/errormessage_prj.h#L4)), so it can push out a real fault. **Proposal:** skip this check in the 987 build, and leave `prec_out` and `dcsw_out` off.

### R9. Temperature sensor faults are not detected (medium)

[temp_meas.cpp:138](../src/temp_meas.cpp#L138), Tesla multiplexer read in `GetTemps()` ([vehiclecontrol.cpp:578](../src/vehiclecontrol.cpp#L578))

Readings outside a table clamp to its ends. The Tesla heatsink table covers 0 to 100 °C. Depending on which way an open or shorted sensor reads, it shows as cold, and derating never starts. **Proposal:** treat a reading at a table end as a sensor fault and derate. **Bench check:** unplug each sensor and note what `tmphs` and `tmpm` show.

### R10. Watchdog not started here (to check)

[stm32_sine.cpp:67](../src/stm32_sine.cpp#L67)

The firmware feeds the independent watchdog in the 100 ms task but never starts it. If the bootloader does not start it, a hang in an interrupt can leave the gates in their last state. **Check:** read `IWDG_SR` / `IWDG_PR` after boot, or confirm in the OpenInverter bootloader source.

### R11. Discharge on PC11 is switched by the voltage window (high, to confirm)

[vehiclecontrol.cpp:511](../src/vehiclecontrol.cpp#L511), [digio_prj.h:20](../include/digio_prj.h#L20)

Added 2026-12-19, from the VCU repo's emergency open review (`EMERGENCY_OPEN.md` D4, `HARDWARE_ITEMS.md`, Active Discharge). The user read the OpenInverter board schematic: the board has a DC link discharge circuit driven by PC11. In this firmware PC11 is `vtg_out`, "voltage out of range", set every 10 ms when udc < `udcmin` or udc > `udcmax` (skipped only with the i3 heatsink sensor, where the pin is SPI). It is not remapped for Tesla hardware. The board readout (`board_readout_2026-12-09/config_report.txt`) has the defaults: `udcmin` 450 V, `udcmax` 520 V, `snshs` 0, `hwver` 3. The 987 pack is about 288 to 403 V (16 packs in series; 6 cells each, not checked; 3.0 to 4.2 V per cell), so with these settings PC11 is on whenever HV is present: the discharge would load the BMS precharge (2.5 kΩ now: it may never reach 98 %) and heat its resistor continuously while driving. Below about 450 V it is also on at rest, which is harmless only because there is no HV then.

**Check first (no HV):** confirm on the schematic and the board that PC11 drives the discharge, and find the discharge resistor's rating and time constant. **Fix:** do not drive PC11 from the voltage window on this board. Drive it as a discharge, with its own rule (proposal: on only when the inverter is in OFF and the VCU has asked the BMS to open, or HV is confirmed open; never while precharging or in RUN), host tested. Setting `udcmin` below the pack minimum (part of C-table row `udcmin`) avoids the problem only while udc stays above it, and turns discharge on exactly when the pack sags or the BMS opens under load, so it is not a fix on its own. **Bench check:** udc from a bench supply below and above `udcmin`, scope PC11 and the discharge gate, before any HV.

No `// 987 REVIEW R11` markup in the code yet: adding a line would shift the line numbers quoted in this document.

## VCU interface

### I1. Torque command 0x3F: timing, counter, CRC (answers `SYSTEM_INTERFACE.md` open items)

- **ID:** `controlid` = 63 = 0x3F by default, matching `Can_OI`.
- **Timing:** the VCU sends every 10 ms, in VCU RUN only. The inverter's timeout is 500 ms (`CAN_TIMEOUT` = 50 ticks of 10 ms), see R1.
- **Counter:** two 2-bit copies (bits 30–31 and 46–47) must agree and must change on every frame. The VCU increments `canctr` once per 10 ms in RUN, after sending ([stm32_vcu.cpp:733](../../Stm32-vcu/src/stm32_vcu.cpp#L733)). Compatible.
- **CRC:** `controlcheck` = 1 (StmCrc8). Both sides run the STM32 CRC32 unit over both words, with the CRC byte zero, and keep the low 8 bits. Compatible.
- Bit layout as in the comment at [Can_OI.cpp:155](../../Stm32-vcu/src/inverters/Can_OI.cpp#L155). Cruise is sent as 0 and `cruisemode` stays Off.

### I2. Error lockout until restart

[vehiclecontrol.cpp:98](../src/vehiclecontrol.cpp#L98)

Bad CRCs and stuck counters raise an error count, and good frames lower it. At 5 the inverter ignores 0x3F until it restarts. That is fail-safe, but the VCU sees only a timeout (R1), and the cause shows only in the inverter's `lasterr`. **Proposal:** add `lasterr` and `status` to the 0x190 frame the VCU reads (I3).

### I3. Status frame 0x190

The VCU's `ConfigCan()` maps it over SDO (`ConfigCANOI` = 1): `opmode` 8 bits at 0, `udc` ×10 16 bits at 8, `speed` 16 bits at 24, `tmphs` and `tmpm` + 30 at 40 and 48. That matches the libopeninv SDO map format in this version (24-bit gain ×1000, offset in the top byte). Notes:

- Saving is disabled in RUN ([stm32_sine.cpp:238](../src/stm32_sine.cpp#L238)), so the VCU must configure the inverter while the inverter is OFF.
- `speed` is unsigned and carries no direction. Map `rotordir` if the VCU needs it.
- `canperiod` decides 100 ms or 10 ms.
- The firmware sends no CANopen heartbeat, so 0x701 is free. Apart from SDO replies (0x581) it sends nothing until frames are mapped. This answers the open item in `SYSTEM_INTERFACE.md`.

### I4. VCU bug: `ConfigCan()` reads past its table

[Can_OI.cpp:280](../../Stm32-vcu/src/inverters/Can_OI.cpp#L280): the loop runs `xarr < 6` over `CanConfigTxArr[5][11]` ([Can_OI.cpp:48](../../Stm32-vcu/src/inverters/Can_OI.cpp#L48)), so a sixth map entry is sent from whatever memory follows the array. In the present VCU build (ELF checked) that is CAN ID 0 and parameter id 0. This inverter accepts the ID, then rejects the parameter. After five rejections the VCU ends the sequence without its save step. The 0x190 map works until the inverter powers off, then it is lost. Recorded as VCU `KNOWN_ISSUES.md` 28.

### I5. Pedal scaling happens twice

[vehiclecontrol.cpp:707](../src/vehiclecontrol.cpp#L707)

The VCU sends raw pedal ADC digits, capped by the BMS drive limit using the **VCU's** `potmin`/`potmax`. The inverter turns them into torque with **its own** `potmin`/`potmax`, `regentravel`, `offthrotregen` and `potlinearity`. If the two sets differ, the torque scaling differs, and a reading more than 200 digits outside the inverter's range gives `THROTTLE1` and zero torque. Both must be set identically and checked together. Optional: `potmode` 3 (CANDual) uses the VCU's second pedal channel (`pot2`) as a cross-check.

### I6. Start sequence

The inverter enters RUN only on `din_start` with udc ≥ `udcsw` and the pedal not pressed. The VCU gives start for 3 s from its own RUN entry. If the BMS has not finished precharging within those 3 s, the inverter never starts and the VCU sees `Inv_Opmode` = 0. `udcsw` must sit below the pack's minimum loaded voltage, and the VCU's RUN entry must follow the BMS's HV ready. See also R2 on holding start.

### I7. Regen limit

`regenpreset` (0–100 %) from the VCU scales the regen at pedal release and with the brake pressed. The VCU sends `bmsLimits.Regen()` × 100 there. After an I2 lockout the inverter sets it to 0 (no regen). Compatible.

## Configuration to set and check before HV

Values are per the Tesla LDU OpenInverter documentation and the pack, which is not decided yet. Check each one on the board (`oic`), and save.

| Parameter | 987 value | Why |
|-----------|-----------|-----|
| `hwver` (read only) | 3 = Tesla | Hardware is detected at boot. A wrong detection maps the wrong pins |
| `potmode` | 2 (CAN), or 3 (CANDual) | **C1.** At the default 0 the inverter reads its own throttle pins, which are unwired on the 987, while start and direction come from CAN |
| `dirmode` | 1 (Switch) | R1: neutral on CAN loss. Never 4 |
| `tripmode` | 0 (AllOff) | R2 |
| `idlemode`, `cruisemode` | 3 (Off), 0 (Off) | No creep or cruise without the VCU |
| `chargemode` | 0 | Forward + reverse would enter inverter charging |
| `controlid`, `controlcheck`, `nodeid`, `canspeed` | 63, 1, 1, 2 (500k) | Match `Can_OI` and the powertrain bus |
| `udcsw`, `udcmin`, `udcmax`, `udclim` | from the pack | Saved values are the defaults (330, 450, 520, 540 V, readout 2026-12-09). Pack 288 to 403 V (16 packs in series, decided 2026-12-05). `udclim` below the LDU's hardware rating. **R11:** `udcmin` also switches PC11 (discharge, to confirm) |
| `potmin`, `potmax`, `regentravel`, `offthrotregen`, `brakeregen` | same as the VCU | I5 |
| `ocurlim`, `il1gain`, `il2gain`, `udcgain`, `udcofs` | LDU board values, then calibrated | `ocurlim` default 100 A is far too low for the LDU |
| `polepairs`, `encmode`, `numimp`, `fmax`, `boost`, `fweak`, `fslip*`, `ampmin`, `iacmax` | LDU values | Motor tuning |
| `tmphsmax`, `tmpmmax` | LDU values | Derating starts 10 °C below these |

## Upstream bugs (no effect on the 987 today)

- **U1** [pwmgeneration-sine.cpp:263](../src/pwmgeneration-sine.cpp#L263): `opmode != MOD_BOOST || opmode != MOD_BUCK` is always true; `&&` was meant. Harmless because `ProcessCurrents()` runs only in the run modes.
- **U2** [pwmgeneration-sine.cpp:215](../src/pwmgeneration-sine.cpp#L215): divides by `FP_TOINT(frq)`, which is 0 below 1 Hz. Cortex-M3 returns 0 for division by zero unless `DIV_0_TRP` is set, and the result is clamped to 10.
- **U3** `test/Makefile:6` defines `CTRL=CTRL_FOC`, but the code tests `CONTROL`. Undefined, `CONTROL` is 0 = `CTRL_SINE`, so the tests build the sine branches by accident.
- **U4** `slipIncr` is written by both the 10 ms task (`SetTorquePercent()`, [pwmgeneration-sine.cpp:158](../src/pwmgeneration-sine.cpp#L158)) and the PWM interrupt (`LimitCurrent()`, line 194). After each torque update, one PWM period runs at the unlimited slip.

## Suggested order

1. Set and save the configuration table (C1 first) and check it with the motor unpowered. Confirm R11 (PC11 = discharge) before any HV reaches the inverter.
2. Fix R2 and R3 in this repo; add R1 (OFF on CAN loss) and R4 (OFF on low udc in RUN). Each needs host tests in `test/test_vcu.cpp`, which already exercises `CanReceive`.
3. On the VCU side: I4, a short start pulse (R2), and the start and stop sequence with the BMS (R4, I6) in `SYSTEM_INTERFACE.md`.
4. Bench, no HV: R2 trip test, R9 sensor unplug test, R10 watchdog check, 0x3F/0x190 exchange with the VCU.
