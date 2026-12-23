# Adding Peripherals to Renode Custom Cores — Tutorial

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/renode/docs/new-peripheral-tutorial.md. Do not edit here. -->
!!! info "This page belongs to Renode (embeddyn fork)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/new-peripheral-tutorial.md`](https://github.com/xsession/renode/blob/08e711726262ee620de36ed7924b19465ace883d/docs/new-peripheral-tutorial.md). To change it, change it there.


This guide explains how to add new peripheral models (UART, SPI, I2C, ADC, Timer, GPIO, PWM, DMA, etc.) to the Renode emulator for any CPU architecture.

---

## Table of Contents

1. [Overview](#overview)
2. Peripheral Types & Interfaces
3. [Step-by-Step: Creating a New Peripheral](#step-by-step-creating-a-new-peripheral)
4. [Register Maps](#register-maps)
5. Interrupt / GPIO Lines
6. [Writing the .repl Platform File](#writing-the-repl-platform-file)
7. [Timer Peripherals with LimitTimer](#timer-peripherals-with-limittimer)
8. [Complete Examples](#complete-examples)
9. [Testing Tips](#testing-tips)
10. [Checklist](#checklist)

---

## Overview

Renode models peripherals as C# classes under:

```
src/Infrastructure/src/Emulator/Peripherals/Peripherals/<Category>/
```

Where `<Category>` is one of:
- `UART/` — Serial ports, USARTs
- `SPI/` — SPI master/slave
- `I2C/` — I2C / TWI
- `Timers/` — Timers, PWM, CCP, watchdog
- `GPIOPort/` — Digital I/O ports
- `Analog/` — ADC, DAC
- `Memory/` — EEPROM, Flash
- `DMA/` — DMA controllers

Each class implements one or more bus interfaces and registers with the system bus.

---

## Peripheral Types & Interfaces

### Bus Width Interfaces

| Interface             | Width   | Use For                              |
|-----------------------|---------|--------------------------------------|
| `IBytePeripheral`     | 8-bit   | AVR, STM8 (PIC and 8051: see below)  |
| `IWordPeripheral`     | 16-bit  | dsPIC33, C2000 (some peripherals)    |
| `IDoubleWordPeripheral` | 32-bit | ARM, RISC-V, C2000 (GPIO)          |

### Common Interfaces

| Interface              | Purpose                                    |
|------------------------|--------------------------------------------|
| `IKnownSize`           | Required — declares `long Size`            |
| `IUART`                | For UART peripherals (CharReceived, etc.)  |
| `IGPIOReceiver`        | Peripheral can receive GPIO signals        |
| `INumberedGPIOOutput`  | Peripheral drives numbered output pins     |

### Choosing the Right Interface

```
8-bit architecture (AVR, STM8)?
  → IBytePeripheral : ReadByte(long offset) / WriteByte(long offset, byte value)

16-bit architecture (dsPIC33)?
  → IWordPeripheral : ReadWord(long offset) / WriteWord(long offset, ushort value)

32-bit architecture (ARM, RISC-V)?
  → IDoubleWordPeripheral : ReadDoubleWord(long offset) / WriteDoubleWord(long offset, uint value)
```

---

## Step-by-Step: Creating a New Peripheral

### Step 1: Create the C# File

Create a new `.cs` file in the appropriate category folder:

```
src/Infrastructure/src/Emulator/Peripherals/Peripherals/<Category>/<Arch>_<Peripheral>.cs
```

Naming convention: `<Architecture>_<PeripheralType>.cs`

Examples:
- `AVR_SPI.cs`
- `dsPIC33_ADC.cs`
- `MCS51_UART.cs`

### Step 2: Basic Structure

```csharp
using System;
using System.Collections.Generic;

using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.<Category>
{
    public class <Arch>_<Peripheral> : I<Width>Peripheral, IKnownSize
    {
        public <Arch>_<Peripheral>(IMachine machine)
        {
            IRQ = new GPIO();
            Reset();
        }

        // Bus read method
        public <type> Read<Width>(long offset)
        {
            switch((<RegisterEnum>)offset)
            {
            case <RegisterEnum>.REG_A: return regA;
            // ... more registers
            default:
                this.Log(LogLevel.Warning, "Read from unknown offset 0x{0:X}", offset);
                return 0;
            }
        }

        // Bus write method
        public void Write<Width>(long offset, <type> value)
        {
            switch((<RegisterEnum>)offset)
            {
            case <RegisterEnum>.REG_A:
                regA = value;
                break;
            // ... more registers
            default:
                this.Log(LogLevel.Warning, "Write to unknown offset 0x{0:X}", offset);
                break;
            }
        }

        public void Reset()
        {
            regA = 0;
            IRQ.Unset();
        }

        public long Size => 0x04;  // Total register space in bytes
        public GPIO IRQ { get; }

        private enum <RegisterEnum> : long
        {
            REG_A = 0x00,
            REG_B = 0x01,
            // Offsets from peripheral base address
        }

        private <type> regA;
    }
}
```

### Step 3: Implement the Logic

For each register write, implement the hardware behavior:
- Check enable bits before acting
- Set status flags after operations
- Fire interrupts when conditions are met
- Masking: always mask values to the correct bit width

### Step 4: Wire into the .repl File

Add the peripheral to the platform description. See [Writing the .repl Platform File](#writing-the-repl-platform-file).

---

## Register Maps

Define registers as an enum with byte offsets from the peripheral base:

```csharp
private enum Registers : long
{
    CONTROL  = 0x00,
    STATUS   = 0x01,
    DATA_LOW = 0x02,
    DATA_HIGH = 0x03,
}
```

**Important:** The offset values must match the hardware datasheet, relative to the peripheral's base address in the .repl file.

### Special Register Behaviors

| Pattern | Implementation |
|---------|---------------|
| Write-1-to-clear | `if((value & BIT) != 0) reg &= ~BIT;` |
| Read-only bits | `reg = (reg & RO_MASK) \| (value & ~RO_MASK);` |
| Read-clears-flag | Clear the flag in the ReadByte method after returning |
| Side-effect on read | Perform action in ReadByte, e.g., dequeue RX data |
| Double-buffered | Use a temp variable (like AVR's 16-bit timer temp byte) |

---

## Interrupt / GPIO Lines

### Declaring IRQ Outputs

```csharp
// In the constructor:
IRQ = new GPIO();

// As a property:
public GPIO IRQ { get; }
```

### Firing Edge-Triggered Interrupts

Most embedded IRQs are edge-triggered in Renode:

```csharp
IRQ.Set();    // Assert
IRQ.Unset();  // De-assert (creates a pulse)
```

### Multiple IRQ Lines

For peripherals with multiple interrupt sources:

```csharp
public GPIO IRQ_TX { get; }
public GPIO IRQ_RX { get; }
public GPIO IRQ_OVF { get; }
```

### Connecting in .repl

```
uart: UART.AVR_USART @ sysbus <0x8000C0, +0x07>
    -> cpu@0       // Single IRQ connected to CPU interrupt 0
```

For multiple connections:
```
timer: Timers.AVR_Timer16 @ sysbus <0x800080, +0x0C>
    IRQ_OVF -> cpu@13
    IRQ_COMPA -> cpu@14
```

---

## Writing the .repl Platform File

Platform files are at `platforms/cpus/<chip>.repl`.

### Basic Syntax

```
<instance_name>: <Category>.<ClassName> @ sysbus <base_address, +size>
    <constructor_param>: <value>
    -> cpu@<irq_number>
```

### Address Mapping Conventions

| Architecture | Data Space Formula | Example |
|--------------|-------------------|---------|
| AVR | `0x800000 + io_addr` | USART at 0xC0 → `0x8000C0` |
| dsPIC33 | Direct SFR address | UART1 at 0x0220 → `0x000220` |
| STM8 | Direct I/O address | UART at 0x5230 → `0x005230` |
| PIC10/12/16/18, 8051 | no address: the registers belong to the chip's system object | `PIC.PIC_DataSpace`, `MCS51.MCS51_System` |

On these 8-bit chips the registers of one peripheral are scattered, shared and, on PICs, banked. There the system object owns
all registers and the interrupt logic, a peripheral takes it as a constructor parameter and registers its register handlers, and the
platform file puts the peripheral `@ sysbus` without an address.

### Complete .repl Example (AT89S52)

```
// Microchip (Atmel) AT89S52: an 8051 with 8 KB of flash and 256 bytes of RAM. Data sheet: Atmel 1919.
//
// Program memory is at 0, external data memory would be at 0x200000: add it there if the board has some
// ("xram: Memory.MappedMemory @ sysbus 0x200000 { size: 0x8000 }"). `frequency` of the system is the crystal.
// port1 3 is P1.3: output n shows the pin, output 8+n only whether the chip pulls it low, input n pulls it low or high.
// Not modelled: timer 2 counting down (DCEN), mode 0 of the serial port on the pins, the bus cycles of MOVX on ports 0 and 2.

cpu: CPU.MCS51 @ sysbus
    cpuType: "at89s52"
    dualDataPointer: true

flash: Memory.MappedMemory @ sysbus 0x000000
    size: 0x2000

ram: MCS51.MCS51_RAM @ sysbus 0x100000
    cpu: cpu
    size: 256

system: MCS51.MCS51_System @ sysbus 0x300000
    cpu: cpu
    frequency: 11059200
    timer2: true
    watchdog: true

port0: MCS51.MCS51_Port @ sysbus
    system: system
    number: 0

port1: MCS51.MCS51_Port @ sysbus
    system: system
    number: 1

port2: MCS51.MCS51_Port @ sysbus
    system: system
    number: 2

port3: MCS51.MCS51_Port @ sysbus
    system: system
    number: 3

uart: MCS51.MCS51_UART @ sysbus
    system: system
```

---

## Timer Peripherals with LimitTimer

Renode provides `LimitTimer` for modeling hardware counters:

```csharp
using Antmicro.Renode.Time;

// In constructor:
innerTimer = new LimitTimer(
    machine.ClockSource,   // Clock provider
    baseFrequency,         // Hz (e.g., 16_000_000 for 16 MHz)
    this,                  // Owner (for logging)
    "Timer_Name",          // Display name
    limit: 0xFFFF,         // Count limit (overflow point)
    enabled: false,        // Start disabled
    eventEnabled: true     // Fire LimitReached events
);

innerTimer.LimitReached += OnOverflow;
```

### Key Properties

| Property | Description |
|----------|-------------|
| `Enabled` | Start/stop the timer |
| `Value` | Current count (read/write) |
| `Limit` | Maximum count before overflow |
| `Divider` | Clock prescaler value |

### Prescaler Pattern

```csharp
private void ApplyClockSelect()
{
    int cs = controlReg & 0x07;
    switch(cs)
    {
    case 0: innerTimer.Enabled = false; break;
    case 1: innerTimer.Divider = 1;    innerTimer.Enabled = true; break;
    case 2: innerTimer.Divider = 8;    innerTimer.Enabled = true; break;
    case 3: innerTimer.Divider = 64;   innerTimer.Enabled = true; break;
    case 4: innerTimer.Divider = 256;  innerTimer.Enabled = true; break;
    case 5: innerTimer.Divider = 1024; innerTimer.Enabled = true; break;
    }
}
```

---

## Complete Examples

### Example 1: UART (8-bit, IBytePeripheral + IUART)

Key pattern for UART peripherals:

```csharp
public class MyArch_UART : IUART, IBytePeripheral, IKnownSize
{
    // IUART requires:
    public event Action<byte> CharReceived;   // Fired when TX writes
    public void WriteChar(byte value);        // Called when external data arrives
    public uint BaudRate { get; }
    public Bits StopBits { get; }
    public Parity ParityBit { get; }

    // TX path: WriteByte(DATA_REG, value) → CharReceived?.Invoke(value)
    // RX path: WriteChar(value) → enqueue → ReadByte(DATA_REG) dequeues
}
```

### Example 2: GPIO Port (8-bit, with bidirectional I/O)

```csharp
public class MyArch_GPIO : IBytePeripheral, IGPIOReceiver, IKnownSize, INumberedGPIOOutput
{
    // Create 8 output GPIO connections:
    Connections = new Dictionary<int, IGPIO>();
    for(int i = 0; i < 8; i++) Connections[i] = new GPIO();

    // Drive outputs when port register written:
    private void DriveOutputs()
    {
        for(int i = 0; i < 8; i++)
            if((ddr & (1 << i)) != 0)           // If pin configured as output
                Connections[i].Set((port & (1 << i)) != 0);
    }

    // Receive external input:
    public void OnGPIO(int number, bool value) { ... }
}
```

### Example 3: ADC (analog input)

```csharp
public class MyArch_ADC : IBytePeripheral, IKnownSize
{
    // External API to set channel voltages:
    public void SetChannelValue(int channel, ushort value) { ... }

    // Conversion triggered by writing GO/DONE bit:
    private void PerformConversion()
    {
        int ch = GetSelectedChannel();
        adcResult = channelValues[ch];
        ClearGoBit();
        FireIRQ();
    }
}
```

### Example 4: SPI (basic master)

```csharp
public class MyArch_SPI : IBytePeripheral, IKnownSize
{
    // Write to SPDR triggers full-duplex transfer:
    private void DoTransfer()
    {
        rxData = 0xFF;                    // Or exchange with registered slave
        statusReg |= STATUS_TRANSFER_COMPLETE;
        FireIRQ();
        TransferCompleted?.Invoke(txData, rxData);
    }
}
```

---

## Testing Tips

1. **Monitor register reads/writes** — Use `this.Log(LogLevel.Debug, ...)` for tracing
2. **Test in Renode console**:
   ```
   (monitor) mach create
   (monitor) machine LoadPlatformDescription @platforms/cpus/microchip/atmega328p.repl
   (monitor) sysbus ReadByte 0x8000C0   # Read UART register
   (monitor) sysbus WriteByte 0x8000C0 0x42   # Write to UART
   ```
3. **Check peripheral registration**: `peripherals` command lists all registered peripherals
4. **Use `logLevel` to increase verbosity**: `logLevel 0 uart` for Debug level

---

## Checklist

When adding a new peripheral, verify:

- [ ] **Namespace** matches the category folder (`Antmicro.Renode.Peripherals.<Category>`)
- [ ] **Bus interface** matches architecture width (`IBytePeripheral` / `IWordPeripheral` / etc.)
- [ ] **`IKnownSize`** implemented with correct `Size` (must cover all register offsets)
- [ ] **`Reset()`** method initializes all registers to power-on values
- [ ] **Constructor** takes `IMachine machine` as first parameter
- [ ] **Register offsets** match the hardware datasheet
- [ ] **IRQ GPIO** declared and pulsed (Set/Unset) when interrupt conditions met
- [ ] **Unknown register offsets** logged with `LogLevel.Warning`
- [ ] **.repl file** updated with correct base address and size
- [ ] **IRQ connections** wired in .repl (`-> cpu@N` or named `IRQ_NAME -> cpu@N`)

---

## Peripheral Inventory

### Current Peripherals by Architecture

| Architecture | UART | Timer | GPIO | SPI | I2C | ADC | Other |
|-------------|------|-------|------|-----|-----|-----|-------|
| AVR | AVR_USART | AVR_Timer8, AVR_Timer16 | AVR_GPIO | AVR_SPI | AVR_TWI | AVR_ADC | AVR_WDT |
| STM8 | STM8_UART | STM8_Timer | STM8_Port | STM8_SPI | STM8_I2C | STM8_ADC | STM8_System, STM8_Flash |
| PIC10/12/16/18 | PIC_USART | PIC_Timer0, PIC_Timer1, PIC_Timer2, PIC_CCP | PIC_Port | PIC_SPI | PIC_I2C | PIC_ADC | PIC_DataSpace, PIC_NVM |
| dsPIC33 | dsPIC33_UART | dsPIC33_Timer, dsPIC33_PWM | dsPIC33_GPIO | dsPIC33_SPI | dsPIC33_I2C | dsPIC33_ADC | dsPIC33_DMA |
| C2000 | C2000_SCI | C2000_CPUTimer | C2000_GPIO | — | — | — | — |
| MCS-51 | MCS51_UART | (in MCS51_System) | MCS51_Port | — | — | — | MCS51_System |
| ColdFire | MCF5206E_UART | MCF5206E_Timer | MCF5206E_Port | — | MCF5206E_I2C | — | MCF5206E_SIM, MCF5206E_DMA |
