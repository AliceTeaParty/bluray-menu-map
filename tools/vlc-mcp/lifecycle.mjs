import { setTimeout as sleep } from "node:timers/promises";

export function running(child) {
  return (
    Boolean(child?.pid) && child.exitCode === null && child.signalCode === null
  );
}

/** Hold the original child handle. Never look up processes by player name. */
export async function closePlayer(child, stock, extra, delay = sleep) {
  if (!child?.pid) return;
  if (running(child)) {
    await stock.call("vlc_stop").catch(() => {});
    await delay(400);
    if (running(child))
      await extra.call("vlc_exit_test_player").catch(() => {});
    for (let i = 0; i < 40 && running(child); i++) await delay(200);
    if (running(child)) {
      console.error(
        "MCP quit timed out. Closing only this child PID:",
        child.pid,
      );
      child.kill();
      for (let i = 0; i < 20 && running(child); i++) await delay(100);
      if (running(child))
        throw Error("Could not confirm VLC exit for PID " + child.pid);
    }
  }
  return { pid: child.pid, exitCode: child.exitCode, signal: child.signalCode };
}
