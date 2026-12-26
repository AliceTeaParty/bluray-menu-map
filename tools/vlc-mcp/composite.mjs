import { createServer } from "node:net";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { once } from "node:events";
import { randomUUID } from "node:crypto";
import { setTimeout as sleep } from "node:timers/promises";

// VLC's YUV display receives the composited picture including the Blu-ray interactive plane.
// Keep two buffers in memory, only encoding a still when a client requests it.
export async function compositor(folder) {
  if (process.platform !== "win32")
    throw Error("The named pipe output currently requires Windows");
  const name = "\\\\.\\pipe\\vlc-bd-" + randomUUID();
  let last = null,
    count = 0,
    connections = 0,
    lastError = "",
    shots = 0;
  const server = createServer((socket) => {
    connections++;
    let header = Buffer.alloc(0),
      pending = null,
      pixels = null,
      spare = null,
      position = 0,
      kind = "header",
      w,
      h;
    function fail(message) {
      lastError = message;
      socket.destroy();
    }
    socket.on("error", (e) => {
      lastError = e.message;
    });
    socket.on("data", (chunk) => {
      let i = 0;
      while (i < chunk.length) {
        if (kind !== "image") {
          const end = chunk.indexOf(10, i);
          const part = chunk.subarray(i, end < 0 ? chunk.length : end);
          header = Buffer.concat([header, part]);
          if (header.length > 200) return fail("Mismatched frame boundary");
          if (end < 0) break;
          const marker = header.toString("ascii").trim();
          header = Buffer.alloc(0);
          i = end + 1;
          if (kind === "header") {
            const m = marker.match(/^(?:I420|YUV4MPEG2) W(\d+) H(\d+) /);
            if (!m) return fail("Unexpected stream header");
            w = Number(m[1]);
            h = Number(m[2]);
            if (!w || !h || w % 2 || h % 2 || w > 4096 || h > 2160)
              return fail("Invalid picture size");
            pending = Buffer.alloc((w * h * 3) / 2);
            spare = Buffer.alloc(pending.length);
            kind = "marker";
          } else {
            if (marker !== "FRAME") return fail("Invalid frame marker");
            kind = "image";
            position = 0;
          }
        } else {
          const bytes = Math.min(chunk.length - i, pending.length - position);
          chunk.copy(pending, position, i, i + bytes);
          i += bytes;
          position += bytes;
          if (position === pending.length) {
            pixels = pending;
            pending = spare;
            spare = pixels;
            last = { pixels, w, h, number: ++count, at: Date.now() };
            kind = "marker";
          }
        }
      }
    });
  });
  server.listen(name);
  await once(server, "listening");
  server.unref();
  return {
    name,
    clear() {
      last = null;
    },
    async shot() {
      const prior = count;
      for (let n = 0; n < 10 && prior === count; n++) await sleep(40);
      if (!last || Date.now() - last.at > 3500)
        throw Error(
          "No composite frame. Connections=" +
            connections +
            " count=" +
            count +
            " " +
            lastError,
        );
      const { pixels, w, h, number, at } = last;
      const file = join(
        folder,
        "live-" + ++shots + "-" + String(number).padStart(7, "0") + ".png",
      );
      execFileSync(
        "ffmpeg",
        [
          "-hide_banner",
          "-loglevel",
          "error",
          "-f",
          "rawvideo",
          "-pix_fmt",
          "yuv420p",
          "-video_size",
          w + "x" + h,
          "-i",
          "pipe:0",
          "-frames:v",
          "1",
          "-vf",
          "scale=1152:-2",
          "-n",
          file,
        ],
        { input: pixels, windowsHide: true, timeout: 5000 },
      );
      return {
        file,
        number,
        ageMs: Date.now() - at,
        w,
        h,
        connections,
        lastError,
      };
    },
  };
}
