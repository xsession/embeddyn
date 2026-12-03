# Register-level peripherals needed to emulate the MCUs on popular Arduino boards (Renode)

Scope: ATmega328P, ATmega32U4, ATmega2560, ATmega4809, SAMD21G18A, SAM3X8E, RA4M1 (R7FA4M1AB), nRF52840, RP2040, ESP32-S3, ESP32, STM32H747.
Method: I read the Arduino core sources on GitHub directly (raw files, fetched 2026-11-27) and took base addresses from the vendor device headers those cores ship. These are the facts with the strongest sourcing in this note. Datasheet document IDs and some register names come from background knowledge. Those items are marked **[unverified]** and are listed under Gaps.

---

## Q1. Which timer does each Arduino core use for millis()/micros()?

### Takeaway
On classic AVR, millis() uses Timer0 overflow (prescaler 64). On megaAVR-0 it uses **TCB3**, clocked from TCA. SAMD21 and SAM3X use **SysTick** at 1 kHz. RA4M1 uses **AGT0** with a 1 ms underflow. The mbed-based cores (nRF52840, STM32H747, and RP2040 in the Arduino-mbed core) use mbed's us_ticker/lp_ticker: **TIMER1 + RTC1** on nRF52 and **TIM5** on STM32H747 M7. The Earle Philhower RP2040 core reads the RP2040 **TIMER** (time_us_32). ESP32 cores call `esp_timer_get_time()`, which is backed by **TG0 LAC** on the classic ESP32 and **SYSTIMER** on the ESP32-S3.

### Cited Findings
- **Classic AVR (328P/32U4/2560):** `ISR(TIMER0_OVF_vect)`, `MICROSECONDS_PER_TIMER0_OVERFLOW = clockCyclesToMicroseconds(64*256)`. `init()` sets WGM01|WGM00 (fast PWM) in TCCR0A, CS01|CS00 (prescaler /64) in TCCR0B, and TOIE0 in TIMSK0. It also starts Timer1, Timer2 and Timer3 (32U4/2560) at /64 phase-correct PWM so that analogWrite works, and it enables the ADC prescaler in ADCSRA. — [ArduinoCore-avr wiring.c](https://github.com/arduino/ArduinoCore-avr/blob/master/cores/arduino/wiring.c)
- **megaAVR-0 (ATmega4809, Uno WiFi Rev2 / Nano Every):** boards.txt sets `-DMILLIS_USE_TIMERB3` for both `uno2018` and `nona4809`, with F_CPU 16 MHz. — [ArduinoCore-megaavr boards.txt](https://github.com/arduino/ArduinoCore-megaavr/blob/master/boards.txt)
- In wiring.c, `_timer = &TCB3` and `ISR(TCB3_INT_vect)`. Setup is `CCMP = 0xFF` (TIME_TRACKING_TIMER_PERIOD), `INTCTRL |= TCB_CAPT_bm`, `CTRLA = TCB_CLKSEL_CLKTCA_gc` ("same as TCA (F_CPU/64 -- 250kHz)"), then `CTRLA |= TCB_ENABLE_bm`. The ISR clears `INTFLAGS = TCB_CAPT_bm`, and micros() polls `INTFLAGS & TCB_CAPT_bm`. The TCB therefore runs in periodic-interrupt mode and its clock is **TCA0's prescaled clock**, so TCA0 must also be modelled and running for millis to advance. — [ArduinoCore-megaavr wiring.c](https://github.com/arduino/ArduinoCore-megaavr/blob/master/cores/arduino/wiring.c); [variants/nona4809/timers.h](https://github.com/arduino/ArduinoCore-megaavr/blob/master/variants/nona4809/timers.h)
- **SAMD21:** micros() reads `SysTick->VAL`, `SysTick->LOAD` and the SysTick pending flag (SCB ICSR PENDSTSET), and retries until the values are consistent. millis comes from `SysTick_DefaultHandler`. — [ArduinoCore-samd delay.c](https://github.com/arduino/ArduinoCore-samd/blob/master/cores/arduino/delay.c)
- **SAM3X8E (Due):** `init()` calls `SystemInit()` and then `SysTick_Config(SystemCoreClock / 1000)` (1 ms). If that call fails it spins forever (`while (true);`). — [ArduinoCore-sam variant.cpp](https://github.com/arduino/ArduinoCore-sam/blob/master/variants/arduino_due_x/variant.cpp)
- **RA4M1 (Uno R4 Minima/WiFi):** `startAgt()` configures **AGT channel 0** (`FspTimer`, `AGT_TIMER`, periodic) with source PCLKB/8, so the period is 3000 counts per ms at the R4's 24 MHz PCLKB. It sets the overflow IRQ priority to 8. micros() reads the `R_AGT0->AGT` down-counter and the `R_AGT0->AGTCR_b.TUNDF` underflow flag directly. delayMicroseconds uses `R_BSP_SoftwareDelay`, a calibrated busy-loop, so CPU MIPS matter for it. — [ArduinoCore-renesas time.cpp](https://github.com/arduino/ArduinoCore-renesas/blob/main/cores/arduino/time.cpp)
- RA4M1 Minima clocks: HOCO at 48 MHz is the system clock source (`BSP_CFG_HOCO_FREQUENCY 4`), XTAL is 0 Hz, ICLK /1, PCLKA /1, **PCLKB /2 (24 MHz)**, PCLKC/D /1, and FCLK /2. The PLL source is configured but HOCO stays the system clock. The UNOWIFIR4 variant also uses HOCO at 48 MHz with no XTAL. — [MINIMA bsp_clock_cfg.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/MINIMA/includes/ra_gen/bsp_clock_cfg.h); [UNOWIFIR4 bsp_clock_cfg.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/UNOWIFIR4/includes/ra_gen/bsp_clock_cfg.h)
- **mbed cores (Nano 33 BLE = nRF52840, Portenta H7 / GIGA = STM32H747, Nano RP2040 Connect):** `millis()` returns `lowPowerTimer.elapsed_time()` (an mbed LowPowerTimer, which needs lp_ticker when `DEVICE_LPTICKER` is set), and `micros()` uses an `mbed::Timer` (us_ticker). `delay()` is `rtos::ThisThread::sleep_for`, so the RTOS tick must work too. — [ArduinoCore-mbed wiring.cpp](https://github.com/arduino/ArduinoCore-mbed/blob/main/cores/arduino/wiring.cpp)
- In mbed-os the nRF52 us_ticker uses **NRF_TIMER1** (1 MHz, 32-bit, CC0 compare and CAPTURE1 to read). The common RTC and OS tick use **NRF_RTC1** (`COMMON_RTC_INSTANCE NRF_RTC1`). — [mbed-os NRF52 us_ticker.c](https://github.com/ARMmbed/mbed-os/blob/master/targets/TARGET_NORDIC/TARGET_NRF5x/TARGET_NRF52/us_ticker.c); [common_rtc.h](https://github.com/ARMmbed/mbed-os/blob/master/targets/TARGET_NORDIC/TARGET_NRF5x/TARGET_NRF52/common_rtc.h)
- mbed-os STM32H7 dual-core: on the M7 core `TIM_MST = TIM5` (32-bit). — [mbed-os STM32H7 us_ticker_data.h](https://github.com/ARMmbed/mbed-os/blob/master/targets/TARGET_STM/TARGET_STM32H7/us_ticker_data.h)
- **RP2040 (Earle Philhower core):** `millis() = to_ms_since_boot(get_absolute_time())` and `micros() = time_us_32()`. Both read the RP2040 TIMER block (TIMERAWL/TIMERAWH). — [arduino-pico delay.cpp](https://github.com/earlephilhower/arduino-pico/blob/master/cores/rp2040/delay.cpp)
- **ESP32 family (arduino-esp32):** `micros() = esp_timer_get_time()` and `millis() = esp_timer_get_time()/1000`. — [arduino-esp32 esp32-hal-misc.c](https://github.com/espressif/arduino-esp32/blob/master/cores/esp32/esp32-hal-misc.c)
- In ESP-IDF, `ESP_TIMER_IMPL_TG0_LAC` defaults to y when `IDF_TARGET_ESP32` (classic), and `ESP_TIMER_IMPL_SYSTIMER` defaults to y on every other target, including the ESP32-S3. — [esp-idf esp_timer Kconfig](https://github.com/espressif/esp-idf/blob/master/components/esp_timer/Kconfig); [CMakeLists.txt](https://github.com/espressif/esp-idf/blob/master/components/esp_timer/CMakeLists.txt)

### Inferences
- An emulator needs a working SysTick (built into Renode's NVIC/CPU) for SAMD21/SAM3X, a working AGT0 for RA4M1, TCA0+TCB3 for the 4809, and Timer0 for classic AVR. All the mbed boards also need an RTC/LPTIM-class low-power ticker, because millis() reads it and not the us_ticker.
- For STM32H747 the mbed lp_ticker is most likely LPTIM1 (driven from LSE). The Portenta's `LSE_STARTUP_TIMEOUT=200` macro suggests the LSE-ready wait is bounded. See Gaps: lp_ticker instance not verified.

### Gaps
- I did not verify which LPTIM the STM32H747 mbed lp_ticker uses, or whether the Arduino STM32H7 variant uses the RTC.
- For the Arduino-mbed RP2040 core (Nano RP2040 Connect), I assumed mbed's RP2040 us_ticker maps to the RP2040 TIMER alarm. Not verified.
- For tone() and Servo, Arduino-AVR tone uses Timer2 (and Timer1 on some boards). This comes from background knowledge and was not re-read.

---

## Q2. Which peripherals block startup if unmodelled (ready/sync/lock flags)?

### Takeaway
SAMD21 and SAM3X have the most busy-wait loops at reset: OSC/XOSC32K ready, DFLL ready and lock, GCLK SYNCBUSY, PMC MOSCXTS/MOSCSELS/LOCKA/MCKRDY. RA4M1 FSP waits on oscillator-stabilisation flags (OSCSF) and flash or SRAM wait-state registers. The megaAVR-0 needs the CCP-protected write to CLKCTRL to take effect. Classic AVR has almost no startup polling. Native-USB boards (32U4, SAMD21, SAM3X, RA4M1 Minima, RP2040, nRF52840, H747) do not block in `setup()` unless the sketch uses `while(!Serial)`, which waits for the host to set CDC DTR. That wait needs USB enumeration plus a SET_CONTROL_LINE_STATE, or a model that fakes it.

### Cited Findings
- **SAMD21 startup (`SystemInit` in startup.c), in order:**
  1. `NVMCTRL->CTRLB.bit.RWS = HALF` (1 flash wait state).
  2. `PM->APBAMASK |= GCLK`.
  3. Enable OSC32K/XOSC32K and spin on `SYSCTRL->PCLKSR & OSC32KRDY` or `XOSC32KRDY`.
  4. Write `GCLK->CTRL = SWRST` and spin while `GCLK->CTRL & SWRST` **and** `GCLK->STATUS & SYNCBUSY`.
  5. Write GENDIV, GENCTRL and CLKCTRL, each followed by a spin on `GCLK->STATUS.SYNCBUSY`.
  6. DFLL setup with repeated spins on `SYSCTRL->PCLKSR.DFLLRDY`. On boards with a crystal it also spins until **both `DFLLLCKC` and `DFLLLCKF`** are set (closed-loop lock). The crystalless variant uses USB clock recovery (`USBCRM`).
  7. Switch GCLK0 to DFLL48M (48 MHz).
  8. Set OSC8M as GCLK3.
  9. Set PM CPUSEL/APBxSEL to /1.
  10. Load ADC factory calibration from the NVM fuse area (`ADC_FUSES_BIASCAL_ADDR`, `ADC_FUSES_LINEARITY_*`) and the DFLL coarse calibration from `NVMCTRL_OTP4`. The emulator must therefore back the OTP/calibration area (0x00806020-ish) with plausible values.

  — [ArduinoCore-samd startup.c](https://github.com/arduino/ArduinoCore-samd/blob/master/cores/arduino/startup.c)
- **SAM3X8E `SystemInit`:**
  1. `EFC0->EEFC_FMR = EEFC_FMR_FWS(4)` and `EFC1->EEFC_FMR = FWS(4)`.
  2. If `CKGR_MOR.MOSCSEL` is clear, enable the main crystal (key 0x37) and spin on `PMC_SR.MOSCXTS`.
  3. Select the crystal and spin on `PMC_SR.MOSCSELS`.
  4. Set MCKR to MAIN_CLK and spin on `PMC_SR.MCKRDY`.
  5. Program PLLA (MULA=0xD, DIVA=1, so 12 MHz x 14 = 168 MHz) and spin on `PMC_SR.LOCKA`.
  6. Set MCKR PRES=/2 and spin on MCKRDY, then CSS=PLLA and spin on MCKRDY (84 MHz).
  7. Compute `SystemCoreClock` by reading back `PMC_MCKR`, `CKGR_MOR` and `CKGR_PLLAR`. The model must return the written values, or SysTick will be misconfigured.

  The UTMI PLL (480 MHz) is used for USB. — [ArduinoCore-sam system_sam3xa.c](https://github.com/arduino/ArduinoCore-sam/blob/master/system/CMSIS/Device/ATMEL/sam3xa/source/system_sam3xa.c)
- SAM3X `init()` then configures PIO for UART, USART0/1/3, USB and CAN pins and writes `PIOx->PIO_OWER = 0xFFFFFFFF` for PIOA through PIOD. — [variant.cpp](https://github.com/arduino/ArduinoCore-sam/blob/master/variants/arduino_due_x/variant.cpp)
- **megaAVR-0 `init()`:** `_PROTECTED_WRITE(CLKCTRL_MCLKCTRLB, 0x00)` at 16/20 MHz, or PEN plus PDIV /2, /4 or /8 for lower F_CPU. This is a CCP-protected write: `CCP` is at 0x0034, `CCP_IOREG_gc = 0xD8`, `CCP_SPM_gc = 0x9D`. The model must accept a write to the protected register within 4 cycles of writing 0xD8 to CCP. Next comes `ADC0.CTRLC` prescaler and `ADC0.CTRLA |= ENABLE`, then the TCB3 setup. — [megaavr wiring.c](https://github.com/arduino/ArduinoCore-megaavr/blob/master/cores/arduino/wiring.c); [avr-libc iom4809.h](https://github.com/avrdudes/avr-libc/blob/main/include/avr/iom4809.h)
- **RA4M1:** the R4 uses HOCO 48 MHz with no external crystal, so the startup wait is for HOCO stabilisation, not PLL lock (clock config above). — [MINIMA bsp_clock_cfg.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/MINIMA/includes/ra_gen/bsp_clock_cfg.h)
- **Portenta H7 (STM32H747) image layout:** `target.mbed_app_start = 0x8040000`. The sketch is linked at 0x08040000 behind a bootloader. An emulator either loads the bootloader or starts at 0x08040000 with VTOR and SP taken from there. — [ArduinoCore-mbed PORTENTA_H7_M7 mbed_app.json](https://github.com/arduino/ArduinoCore-mbed/blob/main/variants/PORTENTA_H7_M7/conf/mbed_app.json)

### Inferences
- Renode's generic approach works for all of these: register stubs that return the "ready" bits set (Python peripherals or `Tag` with a value). The traps are the following.
  - **SAMD21:** the DFLL lock bits (LCKC and LCKF) and the `GCLK->CTRL.SWRST` self-clearing bit. Renode ships SAMD21 RTC/GPIO models and an `atsamd21j17d` platform, but SYSCTRL/GCLK readiness must be checked against the Arduino startup sequence above.
  - **SAM3X:** PMC_SR must report MOSCXTS|MOSCSELS|LOCKA|MCKRDY (|LOCKU for USB), and CKGR/PMC registers must read back.
  - **RA4M1:** FSP `bsp_clock_init` polls `SYSTEM->OSCSF` (HOCOSF) and uses PRCR protect-register writes. Arduino-RA4M1 also calls the FSP `R_BSP_SoftwareDelay`, which is calibrated to ICLK.
- On SAMD21 the SERCOM/TC/TCC/ADC registers each have their own `SYNCBUSY` (SAMD21 STATUS.SYNCBUSY bit 7 per peripheral), and the Arduino core spins on them after ENABLE/SWRST writes. Any SAMD21 peripheral model should report SYNCBUSY = 0, or clear it after a few cycles.

### Gaps
- I did not fetch the FSP `bsp_clocks.c` HOCO-wait code for the R4, so the exact register (OSCSF.HOCOSF) is from background knowledge.
- I did not fetch the STM32H747 Arduino clock init (mbed `SetSysClock`: PWR SMPS/LDO supply config, VOS ready `PWR_D3CR.VOSRDY`, `RCC_CR.HSERDY`/`PLL1RDY`, and the dual-core HSEM boot handshake between M7 and M4). From background knowledge, these are the usual blocking points on H747 and should be verified in mbed-os `TARGET_STM32H747xI/system_clock.c`. Renode ships `stm32h747` and `stm32h747-disco` platforms (see Q3), and those may already cover them.
- I did not read the USB enumeration requirements per core (SAMD21 USB device + `USBDevice.attach`, SAM3X UOTGHS `USBCORE`, RA4M1 USBFS via TinyUSB `tusb_config.h` in the MINIMA variant, RP2040 TinyUSB/pico-sdk, nRF52840 USBD via mbed USBCDC, H747 USB OTG HS). The Uno R4 WiFi uses an ESP32-S3 USB bridge on an SCI UART, so the RA4M1 there does no native USB. The MINIMA variant ships `tusb_config.h`, which shows native USB via TinyUSB. — [MINIMA variant dir](https://github.com/arduino/ArduinoCore-renesas/tree/main/variants/MINIMA)

---

## Q3. Base addresses and key registers, and where to get machine-readable register descriptions

### Takeaway
Exact base addresses for SAMD21, SAM3X, RA4M1, ATmega4809 and RP2040 were extracted below from the vendor headers in the Arduino cores and SDKs. Machine-readable sources:
- AVR: Microchip DFP packs (ATDF) and avr-libc headers.
- SAMD21/SAM3X: Microchip/Atmel DFP (SVD + ATDF).
- RA4M1: Keil `RA_DFP` pack, or `svd/R7FA4M1AB.svd` in ArduinoCore-renesas, which had Port fixes in 2024.
- nRF52840: nrfx/MDK `nrf52840.svd`.
- RP2040: pico-sdk `rp2040.svd`.
- ESP32/S3: ESP-IDF `components/soc/<target>/include/soc/*_reg.h` and `*_struct.h`.
- STM32H747: ST SVD / cmsis-svd-data.

Renode already ships platforms for nRF52840 (Nano 33 BLE), STM32H747, R7FA4M1 (Uno R4 Minima) and a SAMD21 part. It has nothing for RP2040, SAM3X, ESP32 or AVR.

### Cited Findings
**SAMD21G18A** (CMSIS header `samd21g18a.h`):
- PM 0x40000400, SYSCTRL 0x40000800, GCLK 0x40000C00, WDT 0x40001000, RTC 0x40001400, EIC 0x40001800
- NVMCTRL 0x41004000, PORT 0x41004400, DMAC 0x41004800, USB 0x41005000
- EVSYS 0x42000400, SERCOM0..5 0x42000800..0x42001C00 (stride 0x400), TCC0/1/2 0x42002000/2400/2800, TC3/4/5 0x42002C00/3000/3400, ADC 0x42004000, DAC 0x42004800

— [ArduinoModule-CMSIS-Atmel samd21g18a.h](https://github.com/arduino/ArduinoModule-CMSIS-Atmel/blob/master/CMSIS-Atmel/CMSIS/Device/ATMEL/samd21/include/samd21g18a.h)

**SAM3X8E** (`sam3x8e.h`):
- SPI0 0x40008000, TC0/1/2 0x40080000/84000/88000, TWI0/1 0x4008C000/0x40090000, PWM 0x40094000
- USART0..3 0x40098000..0x400A4000 (stride 0x4000), UOTGHS 0x400AC000, CAN0 0x400B4000, ADC 0x400C0000, DACC 0x400C8000
- MATRIX 0x400E0400, PMC 0x400E0600, UART 0x400E0800 (Serial on Due), EFC0/EFC1 0x400E0A00/0C00, PIOA..D 0x400E0E00..0x400E1400 (stride 0x200)
- RSTC 0x400E1A00, SUPC 0x400E1A10, RTT 0x400E1A30, WDT 0x400E1A50

— [ArduinoCore-sam sam3x8e.h](https://github.com/arduino/ArduinoCore-sam/blob/master/system/CMSIS/Device/ATMEL/sam3xa/include/sam3x8e.h)

**RA4M1** (`R7FA4M1AB.h` shipped in the MINIMA variant):
- DTC 0x40005400, ICU 0x40006000, FCACHE 0x4001C000, SYSTEM 0x4001E000
- PORT0 0x40040000 (PORTn stride 0x20), PFS 0x40040800, ELC 0x40041000, POEG 0x40042000
- RTC 0x40044000, WDT 0x40044200, IWDT 0x40044400, CAC 0x40044600, MSTP 0x40047000
- IIC0/1 0x40053000/0x40053100, ADC0 (ADC140) 0x4005C000, DAC (12-bit) 0x4005E000
- SCI0..9 0x40070000.. (stride 0x20), SPI0/1 0x40072000/0x40072100
- GPT0..13 0x40078000.. (stride 0x100; GPT0-1 are 32-bit, the rest 16-bit on RA4M1), AGT0/1 0x40084000/0x40084100
- USB_FS0 0x40090000, DAC8 0x4009E000, FACI_LP (flash) 0x407EC000

The header is a family-generic FSP header and also defines AGT2..5 and ADC1, which RA4M1 does not have. Check the SVD. — [ArduinoCore-renesas R7FA4M1AB.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/MINIMA/includes/ra/fsp/src/bsp/cmsis/Device/RENESAS/Include/R7FA4M1AB.h)
- The Uno R4 WiFi defines `SERIAL_HOWMANY 3` and `WIRE_HOWMANY 2` (Wire on A4/A5 = pins 18/19, Wire1 on pins 27/26). SPI is on pins 10-13, with `FORCE_SPI_MODE MODE_SPI` (the RSPI peripheral, not SCI-SPI). — [UNOWIFIR4 pins_arduino.h](https://github.com/arduino/ArduinoCore-renesas/blob/main/variants/UNOWIFIR4/pins_arduino.h)
- **RA4M1 SVD:** the ArduinoCore-renesas repo carries `svd/R7FA4M1AB.svd`, and PR #305 (2024) fixed Port register definitions that broke debuggers. Keil lists R7FA4M1AB under the CMSIS pack **RA_DFP**. Rust PACs (`ra4m1`, `ra4m1-pac`) are generated from the pack SVD. — [ArduinoCore-renesas PR #305](https://github.com/arduino/ArduinoCore-renesas/pull/305); [Keil device page](https://www.keil.arm.com/devices/renesas-r7fa4m1ab/processors/); [docs.rs ra4m1-pac](https://docs.rs/crate/ra4m1-pac/0.3.0)

**ATmega4809** (avr-libc `iom4809.h`, data-space addresses):
- VPORTA 0x0000, CCP 0x0034, RSTCTRL 0x0040, SLPCTRL 0x0050, CLKCTRL 0x0060, BOD 0x0080, WDT 0x0100, CPUINT 0x0110, RTC 0x0140, EVSYS 0x0180
- PORTA 0x0400, PORTMUX 0x05E0, ADC0 0x0600, USART0..3 0x0800/0820/0840/0860, TWI0 0x08A0, SPI0 0x08C0
- TCA0 0x0A00, TCB0..3 0x0A80/0A90/0AA0/0AB0
- NVMCTRL 0x1000, SIGROW 0x1100, FUSE 0x1280, USERROW 0x1300
- **EEPROM mapped at 0x1400** (256 B), **SRAM at 0x2800** (6 KB), **flash mapped at 0x4000** (48 KB, `MAPPED_PROGMEM_START`)

— [avr-libc iom4809.h](https://github.com/avrdudes/avr-libc/blob/main/include/avr/iom4809.h)

**RP2040** (pico-sdk `addressmap.h`):
- XIP_SSI 0x18000000, CLOCKS 0x40008000, RESETS 0x4000C000, IO_BANK0 0x40014000, PADS_BANK0 0x4001C000
- XOSC 0x40024000, PLL_SYS 0x40028000, PLL_USB 0x4002C000, UART0/1 0x40034000/0x40038000, SPI0 0x4003C000, I2C0 0x40044000
- ADC 0x4004C000, PWM 0x40050000, TIMER 0x40054000, WATCHDOG 0x40058000, ROSC 0x40060000, VREG_AND_CHIP_RESET 0x40064000
- USBCTRL_DPRAM 0x50100000, USBCTRL_REGS 0x50110000, PIO0 0x50200000, SIO 0xD0000000

— [pico-sdk addressmap.h](https://github.com/raspberrypi/pico-sdk/blob/master/src/rp2040/hardware_regs/include/hardware/regs/addressmap.h)

**Renode upstream coverage:**
- Supported: nRF52840 DK (`platforms/cpus/nrf52840.repl`), Arduino Nano 33 BLE (`platforms/boards/arduino_nano_33_ble.repl`), STM32H7 parts (`stm32h743`, `stm32h747`, `stm32h747-disco`, `stm32h753`), `renesas-r7fa4m1a` and `arduino_uno_r4_minima`, and the SAMD21 part `atsamd21j17d` (with SAMD21_RTC/SAMD21_GPIO models).
- Not listed: RP2040, SAM3X/Due, ESP32, or any AVR. The only Xtensa entry is `xtensa-sample-controller`.

— [Renode supported boards](https://renode.readthedocs.io/en/latest/introduction/supported-boards.html) (I read only the first ~100k of 590k chars, so later entries may be missing)
- NuttX notes that Renode's nRF52840 UART defaults to UARTE (EasyDMA). That matters because the mbed Nano 33 BLE Serial1 also uses UARTE. — [NuttX Run on Renode](https://nuttx.apache.org/docs/latest/guides/renode.html)

### Inferences
- Classic AVR addresses come from avr-libc iom328p.h, iom32u4.h and iom2560.h. Classic AVR I/O is in the 0x20-0x5F I/O space plus extended I/O 0x60-0xFF/0x1FF. Examples: UDR0 0xC6, UCSR0A 0xC0, TCCR0A 0x44, TIMSK0 0x6E, ADCSRA 0x7A, EECR 0x3F. These are **[unverified]**; I did not re-read the headers.
- Classic AVR EEPROM is reached through EEAR/EEDR/EECR. The firmware polls `EECR.EEPE` before a write and sets EEMPE then EEPE within 4 cycles. The 32U4 USB device controller polls `PLLCSR.PLOCK` after enabling the PLL, and `USBSTA.VBUS`/`UDINT` during attach. **[unverified, background knowledge]**
- The ESP32 and ESP32-S3 are Xtensa LX6/LX7 cores. Renode has only a generic Xtensa sample controller, so these two MCUs are the hardest to cover in Renode. Espressif's QEMU fork (esp32 and esp32s3 machines) is the practical alternative. **[background knowledge; not verified in this session]**
- Likely machine-readable sources **[background knowledge; package names not verified this session]**:
  - Microchip packs (packs.download.microchip.com): `Microchip.ATmega_DFP` (328P/32U4/2560 ATDF), `Microchip.megaAVR_DFP` (ATmega4809 ATDF), `Microchip.SAMD21_DFP` (SVD + ATDF), `Atmel.SAM3X_DFP`.
  - Nordic: `nrf52840.svd` in nrfx/`mdk`.
  - Raspberry Pi: `src/rp2040/hardware_regs/rp2040.svd` in pico-sdk.
  - Espressif: `espressif/svd` repo plus ESP-IDF `components/soc/esp32{,s3}/include/soc/`.
  - ST: STM32H7 SVD in the STM32CubeIDE / Keil `STM32H7xx_DFP`.

### Gaps
- The datasheet document IDs below are recalled from memory and need a check:
  - ATmega328P DS40002061, ATmega32U4 Atmel-7766, ATmega2560 Atmel-2549, ATmega4809 DS40002173
  - SAMD21 DS40001882, SAM3X Atmel-11057
  - RA4M1 hardware manual R01UH0887EJ
  - nRF52840 Product Specification v1.x
  - RP2040 datasheet (build-date versioned)
  - ESP32 TRM and ESP32-S3 TRM
  - STM32H747 RM0399
- I did not extract nRF52840, ESP32/S3 and STM32H747 base addresses in this session. Background knowledge, **[unverified]**:
  - nRF52840: UARTE0 0x40002000, TWIM0/SPIM0 0x40003000, TIMER1 0x40009000, RTC1 0x40011000, SAADC 0x40007000, PWM0 0x4001C000, GPIOTE 0x40006000, NVMC 0x4001E000, USBD 0x40027000, P0 0x50000000
  - STM32H747: RCC 0x58024400, PWR 0x58024800, TIM5 0x40000C00, USART1 0x40011000
- I found no source covering what simavr or Wokwi model (for example atmega4809 support in simavr).

---

## Q4. megaAVR-0 (ATmega4809) vs classic AVR: core differences or only peripherals?

### Takeaway
The instruction **set** is effectively the same as classic megaAVR (AVRe+). The megaAVR-0 core is the **AVRxt** variant, which has the same instructions as AVRe+ but **different cycle timings**. The bigger emulator changes are the memory map and the peripherals:
- unified data space with flash mapped at 0x4000 and EEPROM at 0x1400
- VPORTs at 0x0000-0x001F (I/O space, so SBI/CBI still apply)
- no R0-R31 register file mapped into data space (on classic AVR the registers sit at 0x00-0x1F)
- CCP-protected writes
- a new "AVR8X" style peripheral set (TCA/TCB/USART/TWI/ADC0)

### Cited Findings
- AVR Instruction Set Manual core table: AVRxt contains the AVRe+ instructions (MUL/FMUL/MOVW/LPM Z+/SPM/CALL/JMP, plus EICALL/EIJMP only for devices over 128 KB) and none of AVRxm's DES/LAC/LAS/LAT/XCH. — [AVR Instruction Set Manual, 7.1 Core Descriptions](https://onlinedocs.microchip.com/oxy/GUID-0B644D8F-67E7-49E6-82C9-1B2B9ABE6A0D-en-US-23/GUID-33953345-30E8-49BC-89A0-9734DC6EA5B9.html)
- Microchip summary: AVRxt has the same available instructions as AVRe+ with improved timing compared to AVR/AVRe/AVRe+/AVRxm. Porting cycle-accurate code requires checking the per-instruction clock tables. — [AVR Instruction Set Manual, Instruction Set Summary](https://onlinedocs.microchip.com/oxy/GUID-0B644D8F-67E7-49E6-82C9-1B2B9ABE6A0D-en-US-23/GUID-BA59618D-4850-490B-B176-0BCC3D9438A1.html)
- ATmega4809 memory map: flash is mapped into the data space at `MAPPED_PROGMEM_START 0x4000` (48 KB), EEPROM at 0x1400, SRAM at 0x2800, and peripherals start at 0x0000 (VPORTA). — [avr-libc iom4809.h](https://github.com/avrdudes/avr-libc/blob/main/include/avr/iom4809.h)
- Protected writes go through the `CCP` register at 0x0034 with signatures 0xD8 (IOREG) and 0x9D (SPM). The Arduino core uses `_PROTECTED_WRITE` for CLKCTRL. — [iom4809.h](https://github.com/avrdudes/avr-libc/blob/main/include/avr/iom4809.h); [megaavr wiring.c](https://github.com/arduino/ArduinoCore-megaavr/blob/master/cores/arduino/wiring.c)

### Inferences
- A classic-AVR CPU model can run 4809 code once it has the following:
  1. AVRxt cycle timings. For example, store and push instructions take one cycle less than on AVRe+, and CALL/RCALL/RET timings differ. These specifics are **[unverified]**; get them from the manual's AVRxt clock column.
  2. No register-file aliasing in data space.
  3. SREG/SP/CCP/RAMPZ placed at the 4809's I/O addresses (0x3D-0x3F for SP/SREG, as on classic, plus CCP at 0x34).
  4. `LD` from 0x4000+ reading flash.
  5. Interrupt vectors that are 2 words each, with the CPUINT controller (LVL0PRI/LVL1VEC). RETI handling on AVRxt does not depend on the global I flag in the same way, because CPUINT.STATUS tracks the level being executed. **[background knowledge]**
- millis on 4809 depends on TCA0 being enabled with prescaler /64 (TCA0 is also the analogWrite PWM timer in split mode). Model TCA0's clock output even if PWM waveform generation is stubbed.

### Gaps
- I did not read the AVRxt per-instruction cycle table or the ATmega4809 datasheet CPU/CPUINT chapter. Those are needed for exact timing and interrupt-return semantics.
- One search summary claimed that "AVR applies to megaAVR devices" in DxCore docs. That refers to classic megaAVR, and I found no source contradicting AVRxt for the megaAVR-0 series. Confirm against DS40002173.

---

## Appendix: per-MCU runtime peripheral checklist (Arduino core, typical sketch)

Each item below is derived from the cited core sources where a source is given; anything else is marked **[unverified]**.

| MCU / board | Clock init must pass | millis/micros | Serial | Other runtime |
|---|---|---|---|---|
| ATmega328P (Uno/Nano) | none (fuses) | Timer0 OVF /64 | USART0 (UDR0 + UDRE/RXC polling/ISR) | Timer1/2 PWM, ADC (ADCSRA ADSC poll), EEPROM EECR, INT0/1 + PCINT, WDT; Wire = TWI, SPI = SPCR/SPSR.SPIF poll [regs unverified] |
| ATmega32U4 (Leonardo/Micro) | USB PLL lock (PLLCSR.PLOCK) [unverified] | Timer0 | USB CDC (native); Serial1 = USART1 | Timer1/3/4 PWM [unverified] |
| ATmega2560 (Mega) | none | Timer0 | USART0..3 | Timer1-5 PWM (wiring.c starts Timer3 and up when defined) |
| ATmega4809 (Nano Every / Uno WiFi Rev2) | CCP + CLKCTRL.MCLKCTRLB | TCB3, clocked from TCA0 | USART3 on Nano Every (via the SAMD11 bridge) [unverified] | ADC0 prescaler/enable at init; TCA0 PWM |
| SAMD21G18A (Zero/MKR/Nano 33 IoT) | NVMCTRL RWS, SYSCTRL OSC/XOSC32K RDY, DFLL RDY+LCKC/LCKF, GCLK SYNCBUSY, OTP calib | SysTick | USB CDC (native); Serial1 = SERCOM | SERCOM I2C/SPI, TCC/TC PWM, ADC (calibration from NVM fuses), EIC, NVMCTRL |
| SAM3X8E (Due) | EFC FWS, PMC MOSCXTS/MOSCSELS/LOCKA/MCKRDY | SysTick 1 ms | UART (0x400E0800), USART0/1/3, UOTGHS native port | TWI0/1, SPI0, ADC, DACC, PWM, TC0-2, PIO |
| RA4M1 (Uno R4) | HOCO 48 MHz stabilisation, PCLKB = 24 MHz | AGT0 (1 ms underflow; AGT + AGTCR.TUNDF read) | Minima: USBFS via TinyUSB; WiFi: SCI (to the ESP32-S3 bridge) | SCI x3, IIC0/1, SPI0, GPT PWM, ADC140, DAC12, ICU IRQ, PFS pin mux |
| nRF52840 (Nano 33 BLE) | CLOCK HFCLK/LFCLK started [unverified] | mbed: RTC1 (lp, millis), TIMER1 (us, micros) | USBD CDC; Serial1 = UARTE (Renode default) | TWIM, SPIM, SAADC, PWM, GPIOTE |
| RP2040 (Pico / Nano RP2040 Connect) | XOSC/PLL lock, CLOCKS selected, RESETS done [unverified detail] | TIMER (time_us_32) | USB (TinyUSB), UART0/1 | I2C, SPI, ADC, PWM, WATCHDOG, SIO, plus XIP boot2 / SSI |
| ESP32-S3 | Xtensa LX7, not in Renode | SYSTIMER (esp_timer) | USB-Serial-JTAG / UART0 | not modelled in Renode |
| ESP32 | Xtensa LX6, not in Renode | TG0 LAC (esp_timer) | UART0 | not modelled in Renode |
| STM32H747 (Portenta H7 / GIGA) | PWR/RCC/PLL plus dual-core HSEM boot [unverified]; app at 0x08040000 | mbed: TIM5 (us), LP ticker (millis) | USB OTG; UARTs | Renode has `stm32h747` platforms |

Sources for the table rows are the same as in Q1-Q3 above.
