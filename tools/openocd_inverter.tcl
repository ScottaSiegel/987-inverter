# OpenOCD script for the OpenInverter board (STM32F103, chip id 0x410). Used by
# `make flash` and `make reset`, after interface/stlink.cfg and
# target/stm32f1x.cfg.
#
# Loading it selects the ST-Link that is connected to the inverter, with the
# scan shared by the 987 projects. Without the BMS repo next to this one,
# OpenOCD takes the first ST-Link; inv_check_id still refuses a wrong chip.

set _inv_probe [file join [file dirname [info script]] ../../987-Conversion-BMS/tools/board_probe.tcl]
if {[file exists $_inv_probe]} {
	source $_inv_probe
	board_probe_select inverter 0x410
} else {
	echo "Board probe: $_inv_probe not found, using the first ST-Link"
}

# The id is read with the target running: no halt and no reset before the check
proc inv_check_id {} {
	set id [expr {[mrw 0xE0042000] & 0xFFF}]
	if {$id != 0x410} {
		echo [format "Inverter guard: chip id 0x%03X, expected 0x410 (STM32F103). Nothing written." $id]
		shutdown error
		return -code error "wrong chip"
	}
	echo "Inverter guard: chip id 0x410, STM32F103"
}

# Write the image. Only the pages it covers are erased: it starts at 0x08001000,
# so the bootloader below it and the settings above it stay.
proc inv_flash {image} {
	init
	inv_check_id
	reset halt
	# OpenOCD discards command output inside a proc: echo it
	echo [flash write_image erase $image]
	echo [verify_image $image]
	# Don't use "resume", only "reset" will work correctly (upstream note)
	reset run
	shutdown
}

proc inv_reset {} {
	init
	inv_check_id
	reset run
	shutdown
}

# No result: OpenOCD would print the name of the last proc, as if it had run
return ""
