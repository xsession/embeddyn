# First debug session

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openocd/docs/usage/first_session.md. Do not edit here. -->
!!! info "This page belongs to OpenOCD and debug extensions"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/usage/first_session.md`](https://github.com/xsession/openocd/blob/891a20184a8e47a1ad540613346fb3e5d000d94d/docs/usage/first_session.md). To change it, change it there.


OpenOCD normally needs at least an adapter configuration and target configuration.

```console
$ openocd -f interface/cmsis-dap.cfg -f target/stm32f4x.cfg
```

Do not start with an empty placeholder configuration. Without an adapter, OpenOCD exits with:

```text
Error: Debug Adapter has to be specified
```

## Connect GDB

In another terminal:

```console
$ arm-none-eabi-gdb firmware.elf
(gdb) target extended-remote localhost:3333
(gdb) monitor reset halt
(gdb) load
(gdb) continue
```

Default ports:

| Port | Service |
|---:|---|
| 3333 | GDB server |
| 4444 | Telnet command console |
| 6666 | Tcl RPC |

Use `bindto 127.0.0.1` unless remote access is intentionally required.
