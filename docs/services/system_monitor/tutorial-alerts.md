# 5. Get told

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/tutorial/alerts.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorial/alerts.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/tutorial/alerts.md). To change it, change it there.


You will not watch the dashboard all day. Alerts do it for you.

## Make a rule

[![Adding a rule for CPU load, then a test makes the alert appear](assets/docs-assets-tutorial-alert-rule.gif)](assets/docs-assets-tutorial-alert-rule.gif)

*Sped up.*

1. Open **Alerts**. Rules for heat, failing drives and full disks are already there.
2. In the last line, choose the sensor *Total load* of your processor.
3. Choose *goes above*, enter `60`, and `3` seconds. Press **Add rule**.
4. Open **Tests** and start a CPU test for 15 seconds.

After three seconds above 60 %, the alert appears at the top of every page. When the load has been lower for three seconds, it goes away. **History** keeps both, with the programs that were busiest.

You saw it work, so press **Delete** next to the rule. For daily use, choose a longer time, such as 60 seconds.

## Send it to your phone

This uses [ntfy](https://ntfy.sh), a free app that needs no account.

1. Install **ntfy** on your phone.
2. In the app, subscribe to a topic. Make up a long random name, because whoever knows it can read your alerts.
3. On the PC, open the [settings file](settings.md) and add these lines with your own topic:

    ```toml
    [[notify]]
    service = "ntfy"
    url = "https://ntfy.sh/your-long-random-topic"
    ```

4. Restart System Monitor.
5. On the **Alerts** page, press **Send a test**. Your phone should show it within seconds.

The messages name the sensor and the busiest programs, and pass through the ntfy server. [`record_programs = false`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md#phone-and-chat) leaves the program names out.

More: [Alerts](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md), also for Discord, Telegram and others. Next: [watch the network](tutorial-network.md).
