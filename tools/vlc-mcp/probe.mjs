/** Starts only an empty, isolated player. All media operations use MCP tools. */
import { spawn, spawnSync } from "node:child_process";
import {
  existsSync,
  realpathSync,
  mkdirSync,
  mkdtempSync,
  statSync,
  appendFileSync,
} from "node:fs";
import { createServer } from "node:net";
import { randomBytes } from "node:crypto";
import { once } from "node:events";
import {
  basename,
  dirname,
  join,
  relative,
  resolve,
  isAbsolute,
} from "node:path";
import { tmpdir } from "node:os";
import { createInterface } from "node:readline";
import { parseArgs } from "node:util";
import { pathToFileURL } from "node:url";
import { setTimeout as sleep } from "node:timers/promises";
import { connect } from "./client.mjs";
import { closePlayer, running as childRunning } from "./lifecycle.mjs";

const { values: opt } = parseArgs({
  options: {
    disc: { type: "string" },
    vlc: { type: "string" },
    out: { type: "string" },
    steps: { type: "string" },
    interactive: { type: "boolean" },
    "status-only": { type: "boolean" },
    help: { type: "boolean" },
  },
});
if (opt.help || !opt.disc) {
  console.error(
    'node probe.mjs --disc ROOT [--vlc EXECUTABLE] [--out NEW_DIR] [--interactive] [--steps "auto view"] [--status-only]',
  );
  console.error(
    "Actions: auto menu top up down left right ok view status wait=N quit",
  );
  process.exit(opt.help ? 0 : 2);
}
let root = realpathSync(opt.disc);
if (basename(root).toLowerCase() === "bdmv") root = dirname(root);
if (!statSync(join(root, "BDMV", "index.bdmv")).isFile())
  throw Error("Expected BDMV/index.bdmv");
const bd = pathToFileURL(root).href.replace(/^file:/, "bluray:");
if (!bd.startsWith("bluray:///")) throw Error("Use a local folder");
const exe =
  opt.vlc ||
  process.env.VLC_BIN ||
  (process.platform === "win32"
    ? join(
        process.env.ProgramFiles || "C:/Program Files",
        "VideoLAN",
        "VLC",
        "vlc.exe",
      )
    : process.platform === "darwin"
      ? "/Applications/VLC.app/Contents/MacOS/VLC"
      : "vlc");
if (isAbsolute(exe) && !existsSync(exe))
  throw Error("Set --vlc to the installed VLC executable");
const composite = !opt["status-only"];
if (composite && process.platform !== "win32")
  throw Error("Use --status-only and inspect IG sheets on this platform");
if (
  composite &&
  spawnSync("ffmpeg", ["-version"], { windowsHide: true, stdio: "ignore" })
    .status !== 0
)
  throw Error(
    "ffmpeg not found on PATH. Use --status-only with static sheets.",
  );
function prepare(dir) {
  const parent = realpathSync(dirname(dir));
  const rel = relative(root, parent);
  if (!isAbsolute(rel) && rel !== ".." && !/^\.\.[\\/]/.test(rel))
    throw Error("Keep evidence outside the disc");
  if (opt.out) {
    mkdirSync(dir);
    return dir;
  }
  return mkdtempSync(dir);
}
const output = prepare(opt.out ? resolve(opt.out) : join(tmpdir(), "bd-menu-"));
console.error("Local evidence directory:", output);
const actions = {
  left: "nav-left",
  right: "nav-right",
  up: "nav-up",
  down: "nav-down",
  ok: "nav-activate",
  menu: "disc-menu",
};
const secret = randomBytes(24).toString("hex");
let player, stock, extra, shutdown, io, deadline;
const running = () => childRunning(player);
function record(event, data) {
  const line = JSON.stringify({ event, ...data });
  appendFileSync(join(output, "events.jsonl"), line + "\n");
  console.log(line);
}
async function status() {
  const s = await stock.call("vlc_get_status");
  const info = s.information || {};
  const summary = {
    state: s.state,
    title: info.title,
    chapter: info.chapter,
    seconds: s.time,
    length: s.length,
    displayed: s.stats?.displayedpictures,
    chapters: info.chapters?.length,
    titles: info.titles?.length,
  };
  record("status", summary);
  return summary;
}
async function key(action) {
  const r = await extra.call("vlc_bd_action", { action });
  record("action", r);
}
async function start() {
  const host = "127.0.0.1";
  const server = createServer().listen(0, host);
  await once(server, "listening");
  const port = server.address().port;
  await new Promise((res) => server.close(res));
  const cfg = { base: "http://" + host + ":" + port, password: secret, output };
  stock = await connect(cfg);
  extra = await connect({ ...cfg, entry: "./menu.mjs" });
  const args = [
    "--ignore-config",
    "--no-one-instance",
    "--no-playlist-autostart",
    "--no-media-library",
    "--no-metadata-network-access",
    "--extraintf=http",
    "--http-host=" + host,
    "--http-port=" + port,
    "--http-password=" + secret,
    "--bluray-menu",
    "--aout=dummy",
    "--no-video-title-show",
  ];
  if (process.platform !== "darwin") args.push("--no-qt-recentplay");
  if (composite) {
    const pipe = await extra.call("vlc_bd_output");
    args.push(
      "--avcodec-hw=none",
      "--video-splitter=clone",
      "--clone-vout-list=direct3d11:yuv",
      "--yuv-yuv4mpeg2",
      "--yuv-chroma=I420",
      "--yuv-file=" + pipe.name,
    );
  }
  if (shutdown) return;
  player = spawn(exe, args, { stdio: "ignore", windowsHide: false });
  player.on("error", (e) =>
    console.error(e.message.replaceAll(secret, "[private]")),
  );
  await once(player, "spawn");
  record("empty-player", { pid: player.pid });
  let s;
  for (let i = 0; i < 40; i++) {
    if (!running() || shutdown) throw Error("Player no longer running");
    try {
      s = await stock.call("vlc_get_status");
      break;
    } catch (e) {
      if (i === 39 || !e.message.includes("Could not connect")) throw e;
    }
    await sleep(350);
  }
  if (s?.state !== "stopped" || Number(s.currentplid) > 0)
    throw Error("Expected new idle player");
  if (shutdown || !running()) throw Error("Player is closing");
  await stock.call("vlc_add_media", { input: bd });
  await sleep(360);
  if (shutdown || !running()) throw Error("Player is closing");
  await stock.call("vlc_play");
  await sleep(1800);
  if ((await status()).state !== "playing")
    throw Error("Playback not confirmed");
}
async function auto() {
  // Allow First Play to finish. Never infer button visibility from title alone.
  let s = await status();
  for (let i = 0; i < 30 && !s.length && s.title !== 0; i++) {
    await sleep(1800);
    s = await status();
    if (s.state !== "playing") throw Error("Playback ended during First Play");
  }
  if (s.title !== 0) await key("disc-menu");
  await sleep(6200);
  s = await status();
  if (s.title !== 0)
    console.error(
      "Top menu not confirmed. Inspect current frame before navigation.",
    );
}
async function run(line) {
  const tokens = line.trim().split(/\s+/).filter(Boolean);
  if (tokens.length > 50) throw Error("At most 50 commands per line");
  for (const word of tokens) {
    if (shutdown || word === "quit") return false;
    if (!running()) throw Error("Player exited");
    if (Object.hasOwn(actions, word)) {
      await key(actions[word]);
      await sleep(450);
    } else if (word === "top") {
      record("top", await extra.call("vlc_bd_top_menu"));
      await sleep(900);
    } else if (word === "status") await status();
    else if (word === "auto") await auto();
    else if (word === "view" && composite) {
      const shot = await extra.call("vlc_bd_view");
      record("view", { ...shot, file: basename(shot.file) });
    } else if (/^wait=\d{1,5}$/.test(word) && Number(word.slice(5)) <= 60000)
      await sleep(Number(word.slice(5)));
    else throw Error("Unsupported action or unavailable output: " + word);
  }
  return true;
}
async function cleanup() {
  clearTimeout(deadline);
  io?.close();
  try {
    const result = await closePlayer(player, stock, extra);
    if (result) record("closed", result);
  } finally {
    extra?.close();
    stock?.close();
  }
}
function close() {
  return (shutdown ??= cleanup());
}
function cancel() {
  close()
    .catch((e) => console.error(e.message))
    .finally(() => process.exit(1));
}
function resetTimer() {
  clearTimeout(deadline);
  deadline = setTimeout(cancel, 240000);
}
process.once("SIGTERM", cancel);
process.once("SIGINT", cancel);
try {
  resetTimer();
  await start();
  const more = await run(
    opt.steps ??
      (opt.interactive ? "status" : composite ? "auto view" : "auto status"),
  );
  if (more && opt.interactive) {
    io = createInterface({ input: process.stdin, terminal: false });
    console.error("Ready for MCP commands. Send quit to finish.");
    for await (const line of io) {
      resetTimer();
      if (!(await run(line))) break;
      console.error("Ready");
    }
  }
} catch (e) {
  console.error(e.message.replaceAll(secret, "[private]"));
  process.exitCode = 1;
} finally {
  await close();
}
