"""Bounded M2TS interactive graphics inspection and optional local button images."""

from struct import pack
from zlib import compress, crc32
from bluray import Reader, command


def segments(path, pid, limit):
    """Read a bounded prefix. Each PES starts at a TS payload-unit start."""
    data = bytearray()
    with path.open("rb") as f:
        for _ in range(limit // 192):
            raw = f.read(192)
            if not raw:
                break
            if len(raw) != 192 or raw[4] != 0x47:
                raise ValueError("bad M2TS sync")
            ts = raw[4:]
            if int.from_bytes(ts[1:3], "big") & 8191 != pid or not ts[3] & 16:
                continue
            if ts[3] & 0xC0:
                raise ValueError("scrambled IG packets are unsupported")
            off = 5 + ts[4] if ts[3] & 32 else 4
            if off > len(ts):
                raise ValueError("invalid adaptation field")
            if ts[1] & 64:
                if ts[off : off + 3] != b"\0\0\1" or off + 9 > len(ts):
                    raise ValueError("invalid IG PES header")
                off += 9 + ts[off + 8]
                if off > len(ts):
                    raise ValueError("truncated IG PES header")
            data.extend(ts[off:])
            while len(data) >= 3:
                length = int.from_bytes(data[1:3], "big") + 3
                if len(data) < length:
                    break
                yield data[0], bytes(data[3:length])
                del data[:length]
        if data:
            # Keep already completed display sets even at the scan boundary.
            yield None, b""


def read_page(r):
    pid = r.u()
    r.take(9)
    for _ in range(2):  # in/out effects
        r.take(9 * r.u())
        for _ in range(r.u()):
            r.take(4)
            for _ in range(r.u()):
                if r.take(8)[3] & 128:
                    r.take(8)
    r.u()
    selected, activated, pal = r.u(2), r.u(2), r.u()
    buttons = []
    for group in range(r.u()):
        default = r.u(2)
        for _ in range(r.u()):
            num = r.u(2)
            r.take(2)
            auto = bool(r.u() >> 7)
            x, y = r.u(2), r.u(2)
            keys = dict(
                zip(("up", "down", "left", "right"), [r.u(2) for _ in range(4)])
            )
            normal = r.u(2)
            r.take(4)
            high = r.u(2)
            r.take(8)
            cmds = [command(r) for _ in range(r.u(2))]
            buttons.append(
                dict(
                    id=num,
                    x=x,
                    y=y,
                    group=group,
                    default=default,
                    auto=auto,
                    normal=normal,
                    selected=high,
                    nav=keys,
                    commands=cmds,
                )
            )
    return dict(
        page=pid, selected=selected, activated=activated, palette=pal, buttons=buttons
    )


def composition(data):
    r = Reader(data)
    w, h = r.u(2), r.u(2)
    if not (0 < w <= 4096 and 0 < h <= 2160):
        raise ValueError("unsupported canvas size")
    r.take(5)
    body = r.block(3)
    flags = body.u()
    if not flags & 128:
        body.take(10)
    body.take(3)
    pages = [read_page(body) for _ in range(body.u())]
    if body.pos != len(body.data):
        raise ValueError("unexpected IG composition length")
    return dict(width=w, height=h, mode="popup" if flags & 64 else "menu", pages=pages)


def bitmap(raw):
    r = Reader(raw[4:]).block(3)
    w, h = r.u(2), r.u(2)
    if not (0 < w <= 4096 and 0 < h <= 2160):
        raise ValueError("invalid IG bitmap")
    buf = bytearray()
    while r.pos < len(r.data):
        color, n = r.u(), 1
        if color == 0:
            tag = r.u()
            n = tag & 63
            if tag & 64:
                n = n * 256 + r.u()
            if tag & 128:
                color = r.u()
        if n + len(buf) > w * h:
            raise ValueError("IG bitmap overflow")
        buf.extend(bytes([color]) * n)
    if len(buf) != w * h:
        raise ValueError("incomplete IG bitmap")
    return w, h, buf


def png(width, height, pixels):
    def chunk(tag, data):
        return pack(">I", len(data)) + tag + data + pack(">I", crc32(tag + data))

    rows = b"".join(b"\0" + pixels[k : k + width] for k in range(0, len(pixels), width))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", compress(rows))
        + chunk(b"IEND", b"")
    )


def draw(scene, palettes, images, folder, prefix, warnings):
    """Grayscale reference sheet at disc coordinates. No inference of runtime visibility."""
    for page in scene["pages"]:
        pal = palettes.get(page["palette"])
        if not pal:
            continue
        boxes = []
        w, h = scene["width"], scene["height"]
        canvas = bytearray([48]) * (w * h)
        for b in page["buttons"]:
            ref = b["normal"] if b["normal"] in images else b["selected"]
            if ref not in images:
                continue
            try:
                sx, sy, buf = bitmap(images[ref])
            except ValueError as exc:
                warnings.append(f"{prefix} object {ref}: {exc}")
                continue
            x, y = b["x"], b["y"]
            if x + sx > w or y + sy > h:
                warnings.append(f"{prefix} object {ref} outside canvas")
                continue
            b["size"] = [sx, sy]
            boxes.append((x, y, x + sx, y + sy))
            for row in range(sy):
                offset = (row + y) * w + x
                for col, idx in enumerate(buf[row * sx : (row + 1) * sx]):
                    val, alpha = pal.get(idx, (0, 0))
                    if alpha:
                        k = offset + col
                        canvas[k] = (alpha * val + (255 - alpha) * canvas[k]) // 255
        if boxes:
            x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
            end, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
            crop = b"".join(canvas[j * w + x : j * w + end] for j in range(y, bottom))
            file = f"{prefix}-p{page['page']}.png"
            (folder / file).write_bytes(png(end - x, bottom - y, crop))
            page.update(sheet=file, origin=[x, y])


def inspect_ig(path, pid, limit, folder, warnings):
    scenes, palettes, images, partial = [], {}, {}, {}
    scene = None
    for t, raw in segments(path, pid, limit):
        if t is None:
            warnings.append(f"{path.name}: incomplete IG segment or scan limit")
        elif t in (21, 24):
            head = 4 if t == 21 else 9
            if len(raw) < head:
                raise ValueError("truncated IG fragment")
            key = (t, raw[:2] if t == 21 else raw[5:7])
            flags = raw[head - 1]
            if flags & 128:
                partial[key] = bytearray(raw)
            elif key in partial:
                partial[key].extend(raw[head:])
            else:
                raise ValueError("missing first IG fragment")
            if not flags & 64:
                continue
            raw = bytes(partial.pop(key))
            if t == 24:
                scene = composition(raw)
                scenes.append(scene)
            else:
                images[int.from_bytes(raw[:2], "big")] = raw
        elif t == 20:
            if len(raw) < 2 or (len(raw) - 2) % 5:
                raise ValueError("invalid palette")
            p = palettes.setdefault(raw[0], {})
            for pos in range(2, len(raw), 5):
                index, y, cr, cb, alpha = raw[pos : pos + 5]
                p[index] = (y, alpha)
        elif t == 128 and scene:
            if folder:
                draw(
                    scene,
                    palettes,
                    images,
                    folder,
                    f"{path.stem}-{pid}-{len(scenes)}",
                    warnings,
                )
            scene = None
            if len(scenes) >= 16:
                warnings.append(f"{path.name}: stopped after 16 IG display sets")
                return scenes
    if partial or scene:
        warnings.append(f"{path.name}: incomplete graphics set")
    return scenes
