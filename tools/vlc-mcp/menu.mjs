// Add only the missing Blu-ray controls, using the VLC MCP package's own client.
import { McpServer } from "@modelcontextprotocol/server";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import * as z from "zod/v4";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { dirname, join } from "node:path";
const upstream = dirname(
  createRequire(import.meta.url).resolve("vlc-mcp-server/package.json"),
);
const { VlcClient, loadVlcConfig } = await import(
  pathToFileURL(join(upstream, "dist", "vlc-client.js"))
);
import { compositor } from "./composite.mjs";

const cfg = loadVlcConfig();
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(cfg.baseUrl) || !cfg.password)
  throw Error("Requires private local player");
const vlc = new VlcClient(cfg);
const folder = process.env.BD_OUTPUT;
let display;

const actions = [
  "disc-menu",
  "nav-up",
  "nav-down",
  "nav-left",
  "nav-right",
  "nav-activate",
];
const toText = (x) => ({
  content: [{ type: "text", text: JSON.stringify(x) }],
});
function init() {
  const srv = new McpServer({ name: "local-vlc-bd-menu", version: "1.0.0" });
  function add(name, description, schema, fn) {
    srv.registerTool(
      name,
      { description, inputSchema: z.object(schema) },
      async (x) => {
        try {
          return toText(await fn(x));
        } catch (e) {
          return { ...toText(e.message), isError: true };
        }
      },
    );
  }
  add(
    "vlc_bd_action",
    "Send a disc menu or navigation action to the running local Blu-ray.",
    { action: z.enum(actions) },
    async ({ action }) => {
      const s = await vlc.command("key", action);
      return { action, state: s.state, title: s.information?.title };
    },
  );
  add(
    "vlc_bd_top_menu",
    "Call the Blu-ray top menu through VLC title 0.",
    {},
    async () => {
      const s = await vlc.command("title", 0);
      return { state: s.state, title: s.information?.title };
    },
  );
  add(
    "vlc_exit_test_player",
    "Ask only this temporary VLC to exit.",
    {},
    async () => {
      try {
        await vlc.command("key", "quit");
        return { sent: true };
      } catch {
        return { sent: "check-process-exit" };
      }
    },
  );
  add(
    "vlc_bd_output",
    "Prepare a local VLC YUV display sink.",
    {},
    async () => {
      display ??= await compositor(folder);
      display.clear();
      return { name: display.name };
    },
  );
  add(
    "vlc_bd_view",
    "Read a single composited video frame including the disc graphics plane.",
    {},
    async () => display.shot(),
  );
  return srv;
}
serveStdio(init);
