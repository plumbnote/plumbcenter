# Processes

Apps have two kinds of actions: **run** actions (short, such as `demo`) and **serve** actions (an app
window or server that keeps running). `plumbcenter info <app>` lists them.

## Short actions

```sh
plumbcenter run plumbscout demo
plumbcenter run plumbbridge tools
```

PlumbCenter waits (up to two minutes), prints the output and passes the app's exit code through.
A timeout exits 3.

## Long-running apps

```sh
plumbcenter start plumbscout     # starts its first serve action, prints the PID and log path
plumbcenter ps                   # what is running: app, action, PID, URL, log
plumbcenter ps --json
plumbcenter logs plumbscout      # the end of its log
plumbcenter open plumbscout      # open its URL if it is running, else its folder
plumbcenter stop plumbscout      # end the process tree PlumbCenter started
```

`start` refuses an app that is already running (exit 1). An app whose action prints a URL
(PlumbCheck Studio) shows it in `ps` once it is printed.

Logs can contain private launch links (PlumbCheck Studio prints a session token). Do not share them.

## In the desktop hub

The Processes page lists the same processes with their uptime. Select a row to follow its log
under the table; Stop, Restart and Open act on the selected row.

On the Apps page, the main button on each card starts the app, with the label that fits it:
**Launch** for an app with its own window or screen, **Open in terminal** for a command-line app.
Open in terminal (Windows) opens a terminal window ready for the app's commands. It is tracked (it shows on the
Processes page and Stop ends it), but its output stays in that window, so it has no log here.
