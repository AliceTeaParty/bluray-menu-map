import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import { randomUUID } from "node:crypto";
import { connect } from "../tools/vlc-mcp/client.mjs";
import { closePlayer } from "../tools/vlc-mcp/lifecycle.mjs";

// Exercise both real stdio servers against a synthetic, loopback-only VLC endpoint.
test("disc controls and shutdown travel through the two MCP servers", async (t) => {
  const seen = [];
  const password = randomUUID();
  const child = { pid: 123, exitCode: null, signalCode: null };
  const server = createServer((req, res) => {
    if (
      req.headers.authorization !==
      "Basic " + Buffer.from(":" + password).toString("base64")
    ) {
      res.writeHead(401).end();
      return;
    }
    const url = new URL(req.url, "http://localhost");
    const q = url.searchParams;
    seen.push([url.pathname, q.get("command"), q.get("val") ?? q.get("input")]);
    if (q.get("val") === "quit") child.exitCode = 0;
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({ state: "playing", information: { title: 0 } }));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const cfg = { base: "http://127.0.0.1:" + server.address().port, password };
  const stock = await connect(cfg);
  t.after(stock.close);
  const menu = await connect({ ...cfg, entry: "./menu.mjs" });
  t.after(menu.close);
  assert.equal((await stock.call("vlc_get_status")).state, "playing");
  await stock.call("vlc_add_media", { input: "bluray:///example" });
  await stock.call("vlc_play");
  await menu.call("vlc_bd_action", { action: "disc-menu" });
  await menu.call("vlc_bd_action", { action: "nav-right" });
  await menu.call("vlc_bd_action", { action: "nav-activate" });
  await menu.call("vlc_bd_top_menu");
  await assert.rejects(menu.call("vlc_bd_action", { action: "quit" }));
  const result = await closePlayer(child, stock, menu, async () => {});
  assert.equal(result.exitCode, 0);
  assert.ok(seen.every((row) => row[0] === "/requests/status.json"));
  assert.deepEqual(
    seen.map((row) => row.slice(1)),
    [
      [null, null],
      ["in_enqueue", "bluray:///example"],
      ["pl_play", null],
      ["key", "disc-menu"],
      ["key", "nav-right"],
      ["key", "nav-activate"],
      ["title", "0"],
      ["pl_stop", null],
      ["key", "quit"],
    ],
  );
});

test("failed MCP quit falls back only to the owned child handle", async () => {
  const bad = {
    call: async () => {
      throw Error("offline");
    },
  };
  let kills = 0;
  const child = {
    pid: 123,
    exitCode: null,
    signalCode: null,
    kill() {
      kills++;
      this.signalCode = "SIGTERM";
    },
  };
  const result = await closePlayer(child, bad, bad, async () => {});
  assert.equal(result.signal, "SIGTERM");
  await closePlayer(child, bad, bad, async () => {});
  assert.equal(kills, 1);
  assert.equal(await closePlayer(undefined, bad, bad), undefined);
});

test("failure to confirm exit is surfaced", async () => {
  const stuck = { pid: 123, exitCode: null, signalCode: null, kill() {} };
  const silent = { call: async () => {} };
  await assert.rejects(
    closePlayer(stuck, silent, silent, async () => {}),
    /Could not confirm/,
  );
});

test("client rejects an external endpoint before starting a server", async () => {
  await assert.rejects(
    connect({ base: "http://example.invalid:80", password: randomUUID() }),
    /loopback/,
  );
});
