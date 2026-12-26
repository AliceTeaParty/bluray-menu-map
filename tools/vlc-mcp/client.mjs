import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
const stockEntry = join(
  dirname(
    createRequire(import.meta.url).resolve("vlc-mcp-server/package.json"),
  ),
  "dist",
  "index.js",
);

export async function connect({ base, password, entry, output } = {}) {
  if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(base) || !password)
    throw Error("Expected an isolated loopback player");
  const server = spawn(
    process.execPath,
    [entry ? fileURLToPath(new URL(entry, import.meta.url)) : stockEntry],
    {
      stdio: ["pipe", "pipe", "inherit"],
      windowsHide: true,
      env: {
        PATH: process.env.PATH,
        BD_OUTPUT: output,
        SystemRoot: process.env.SystemRoot,
        WINDIR: process.env.WINDIR,
        MCP_TRANSPORT: "stdio",
        VLC_BASE_URL: base,
        VLC_HTTP_PASSWORD: password,
        VLC_HTTP_TIMEOUT_MS: "6000",
      },
    },
  );
  const pending = new Map();
  let n = 0,
    ended = false;
  const send = (body) =>
    server.stdin.write(JSON.stringify({ jsonrpc: "2.0", ...body }) + "\n");
  function fail(message) {
    ended = true;
    for (const callback of pending.values()) callback({ error: { message } });
  }
  const close = () => {
    fail("MCP session closed");
    server.stdin.end();
    if (server.exitCode === null && server.signalCode === null) server.kill();
  };
  server.stdin.on("error", (e) => fail(e.message));
  server.on("error", (e) => fail(e.message));
  server.once("exit", () => fail("MCP server exited"));
  const lines = createInterface({ input: server.stdout });
  lines.on("line", (line) => {
    try {
      const msg = JSON.parse(line);
      pending.get(msg.id)?.(msg);
    } catch {
      fail("Invalid MCP response");
    }
  });
  const request = (method, params = {}) =>
    new Promise((resolve, reject) => {
      if (ended) return reject(Error("MCP server unavailable"));
      const id = ++n;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(Error("Timeout: " + method));
      }, 10000);
      pending.set(id, (msg) => {
        pending.delete(id);
        clearTimeout(timer);
        if (msg.error) reject(Error(msg.error.message));
        else resolve(msg.result);
      });
      send({ id, method, params });
    });
  try {
    const hello = await request("initialize", {
      protocolVersion: "2025-11-25",
      capabilities: {},
      clientInfo: { name: "bd-local-client", version: "1.0" },
    });
    send({ method: "notifications/initialized" });
    const tools = (await request("tools/list")).tools.map((t) => t.name);
    console.error(
      "MCP connected:",
      hello.serverInfo.name,
      hello.protocolVersion,
    );
    const call = async (name, args = {}) => {
      if (!tools.includes(name)) throw Error("Missing MCP tool " + name);
      const r = await request("tools/call", { name, arguments: args });
      if (r.isError) throw Error(name + " " + r.content[0].text);
      return JSON.parse(r.content[0].text);
    };
    return { call, close };
  } catch (e) {
    close();
    throw e;
  }
}
