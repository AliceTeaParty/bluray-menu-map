# VLC MCP live check

The helper uses two local MCP stdio sessions. It launches an empty, muted VLC with a temporary loopback HTTP endpoint and a random per-run password. Only the child receives those VLC options. The password is passed on VLC's command line and can be visible to other local processes with access to its arguments. Never log command lines or publish generated images.

## Requirements

Use an installed, trusted VLC 3.x with Blu-ray and Lua HTTP plugins, Node.js 22.12+ and npm. Windows composite video also needs FFmpeg on PATH and VLC's clone and YUV plugins. Set `--vlc "<executable>"` or `VLC_BIN` for portable installations. Use an approved proxy for dependency downloads when required, keeping localhost direct. Install the locked dependencies once in a writable copy of the skill.

```sh
npm ci --prefix tools/vlc-mcp --ignore-scripts --no-audit --no-fund
node tools/vlc-mcp/probe.mjs --help
```

Use short-lived batch mode when the client cannot keep a terminal open. Allow at least 100 seconds for a cold start, navigation and shutdown. The parent of the output directory must already exist. Use a different directory from the static report.

```sh
node tools/vlc-mcp/probe.mjs --disc "<disc>" --out "<new-live-directory>" --steps "auto view status"
```

For stepwise navigation, start one persistent interactive terminal. Send each command line to that process's stdin. Do not run the commands as shell programs.

```sh
node tools/vlc-mcp/probe.mjs --disc "<disc>" --out "<new-live-directory>" --interactive --steps "auto view"
```

| Command | Observable effect |
| --- | --- |
| `status` | Reads the current VLC title, chapter, length and displayed-frame count. |
| `auto` | Allows up to about 54 seconds for startup, calls Menu if outside title 0 and waits for animation. Inspect the result. |
| `menu` | Sends VLC's internal disc-menu action. If the opening clip ignores it, wait for the main feature and retry once. |
| `top` | Requests VLC title 0. Use only when the title index supports a top menu. |
| `up down left right` | Moves highlight one step per word. Use `right view` to verify a change. |
| `ok` | Activates the highlighted item. During feature playback this can open a popup menu. |
| `wait=1500` | Waits in milliseconds, up to 60000 per token. |
| `view` | Saves one composited frame to the output directory. Inspect the file named in the JSON result. |
| `quit` | Stops the test item, asks VLC to exit, waits for the child and closes the two MCP transports. |

Use `events.jsonl` for the order of recorded actions, views and status samples. Frame PNGs are rescaled to 1152 pixels wide. Compare normalized positions with IG coordinates on the full canvas. Follow known page transitions and stop exploring cycles. Do not automatically apply the same key sequence to every disc. When frames are stale, wait briefly, try `view` again and corroborate with the static page. If the page and status disagree, report the conflict.

The upstream MCP handles `vlc_get_status`, `vlc_add_media`, `vlc_play` and `vlc_stop`. The companion registers `vlc_bd_action`, `vlc_bd_top_menu`, `vlc_bd_output`, `vlc_bd_view` and `vlc_exit_test_player`. The probe is their stdio client. No persistent MCP registration is required.

## Portability and recovery

- Composite capture is tested on Windows with VLC 3.0.21. VLC decodes in software and the clone splitter sends the composed output to both a player display and a local YUV pipe. The companion buffers frames in memory. FFmpeg encodes only requested stills. This avoids the stock snapshot path that can exclude interactive graphics.
- On other platforms, or when the Windows output plugins are missing, pass `--status-only --steps "auto status"`. Use the static sheets for labels. This mode has no `view`. Verify local player support before claiming success.
- Use the new player's empty queue. Some upstream versions skip playlist entries with string IDs. The helper adds one Blu-ray URI and calls `vlc_play` without an item ID. Do not use the resulting queue listing to identify M2TS files.
- The interactive watchdog expires after four minutes without input. Normal completion, errors, SIGINT and SIGTERM trigger cleanup. A failed MCP quit falls back to terminating only the spawned child. A forced host kill may bypass cleanup. Check the recorded PID and report anything left running. Never issue a blanket VLC kill.
- Startup shows a visible VLC window. If the user wants offline metadata only, skip live playback. Never supply decryption keys, work around disc protection or upload source material.
