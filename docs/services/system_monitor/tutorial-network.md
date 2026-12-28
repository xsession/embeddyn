# 6. Watch the network

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/tutorial/network.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorial/network.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/tutorial/network.md). To change it, change it there.


See which programs talk to whom, and what the live checks say.

## See who is online

![Opening the Network page and switching to the VPN](assets/docs-assets-tutorial-network-vpn.gif)

*Example data.*

1. Open **Network**.
2. **Programs** lists who uses the network, the busiest first.
3. Under **Show**, choose *Without VPN*. Everything here leaves your PC without the protection of a VPN.
4. If you use a VPN, connect it and choose *Every VPN*. Check that the programs you want to protect are in this list.

## Look at your open ports

1. Scroll down to **Open ports**.
2. **This PC only** is harmless. To see these, tick **also within this PC**.
3. For all others, ask: do I need this from another device? If not, close the program or set it to listen on `127.0.0.1`.

## Try the live check

Copy a harmless program under a miner's name and run it. On Linux:

```sh
cp /usr/bin/sleep /tmp/xmrig && /tmp/xmrig 60
```

Within a few seconds, **Security** says *A cryptocurrency miner is running*, and an alert appears at the top. The check goes by the name, so the disguised `sleep` is enough. After a minute it is over, and the finding moves to **Over, last 24 hours**. Delete the copy:

```sh
rm /tmp/xmrig
```

## Accept what is fine

If a finding has a cause you know, press **This is expected**. It moves to the end and stays quiet, also after a restart. **Warn me again** undoes that.

More: [Network and security](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/network.md). Next: [ask the assistant](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/tutorial/assistant.md).
