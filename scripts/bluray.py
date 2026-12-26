"""Read-only HDMV metadata. All numbers here are big-endian. No native dependencies."""

import re


class Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise ValueError("truncated section at byte %d" % self.pos)
        self.pos += n
        return self.data[self.pos - n : self.pos]

    def u(self, n=1):
        return int.from_bytes(self.take(n), "big")

    def block(self, n=2):
        return Reader(self.take(self.u(n)))

    def clip(self):
        stem = self.take(5).decode("ascii")
        if not re.fullmatch(r"\d{5}", stem) or self.take(4) not in (b"M2TS", b"FMTS"):
            raise ValueError("unrecognized clip reference")
        return stem + ".m2ts"


def load(path, magic):
    if path.stat().st_size > 32 << 20:
        raise ValueError("metadata exceeds 32 MiB")
    raw = path.read_bytes()
    if raw[:4] != magic:
        raise ValueError("bad signature")
    return raw


def parse_index(path):
    raw = load(path, b"INDX")
    r = Reader(raw[int.from_bytes(raw[8:12], "big") :]).block(4)

    def entry():
        data = r.take(12)
        kind = data[0] >> 6
        if kind == 1:
            return {"object": int.from_bytes(data[6:8], "big")}
        if kind == 2:
            return {"bdj": data[6:11].decode("ascii", "replace")}
        return {"unknown_type": kind}

    result = {"first": entry(), "0": entry()}
    for i in range(1, r.u(2) + 1):
        result[str(i)] = entry()
    return result


def command(r):
    word, a, b = r.u(4), r.u(4), r.u(4)
    group = (word >> 24) & 31
    count = word >> 29
    names = {
        0: ["Nop", "Goto", "Break"],
        1: ["JumpObject", "JumpTitle", "CallObject", "CallTitle", "Resume"],
        2: ["PlayPL", "PlayPI", "PlayMark", "Terminate", "LinkPI", "LinkMark"],
        8: ["?", "BC", "EQ", "NE", "GE", "GT", "LE", "LT"],
        16: [
            "?",
            "Move",
            "Swap",
            "Add",
            "Sub",
            "Mul",
            "Div",
            "Mod",
            "Rnd",
            "And",
            "Or",
            "Xor",
            "BitSet",
            "BitClear",
            "Shl",
            "Shr",
        ],
        17: [
            "?",
            "SetStream",
            "SetTimer",
            "ButtonPage",
            "Enable",
            "Disable",
            "SetSecondary",
            "PopupOff",
            "StillOn",
            "StillOff",
            "SetOutput",
        ],
    }
    code = (word >> (16 if group < 8 else 8 if group < 16 else 0)) & (
        31 if group >= 16 else 15
    )
    options = names.get(group, [])
    name = options[code] if code < len(options) else "?"
    if name == "?" or count > 2:
        return ["unknown", f"{word:08x}", a, b]
    args = []
    for i, val in enumerate((a, b)[:count]):
        if word & (1 << (23 - i)):
            args.append(val)
        elif group == 17:
            args.append(f"packed:{val:08x}")
        elif val & 0x80000000:
            args.append(f"PSR{val & 127}")
        else:
            args.append(f"R{val & 4095}")
    return [name, *args]


def objects(path):
    r = Reader(load(path, b"MOBJ")[40:]).block(4)
    r.take(4)
    items = {}
    for i in range(r.u(2)):
        r.take(2)
        items[str(i)] = [command(r) for _ in range(r.u(2))]
    return items


def ig_routes(item):
    table = item.block()
    table.take(2)
    video, audio, pg, ig, _, _, pip, _ = table.take(8)
    table.take(4)
    for _ in range(video + audio + pg + pip):
        table.block(1)
        table.block(1)
    routes = []
    for _ in range(ig):
        desc = table.block(1)
        table.block(1)
        kind = desc.u()
        if kind not in (1, 2, 3, 4):
            raise ValueError("unknown IG entry")
        sub = None if kind == 1 else desc.u()
        # Only type 2 carries a subclip index between the subpath and PID.
        clip = desc.u() if kind == 2 else None
        routes.append((sub, clip, desc.u(2)))
    return routes


def playlist(path):
    data = load(path, b"MPLS")
    app = Reader(data[40:]).block(4)
    app.u()
    mode = {1: "sequential", 2: "random", 3: "shuffle"}.get(app.u(), "unknown")
    notes = []
    if mode != "sequential":
        notes.append(f"{mode} playback: item order is not guaranteed")
    header = Reader(data[8:])
    r = Reader(data[header.u(4) :]).block(4)
    m = Reader(data[header.u(4) :]).block(4)
    r.take(2)
    n, subcount = r.u(2), r.u(2)
    ticks, items, subpaths, marks, routes = 0, [], [], [], set()
    subitems = []
    for i in range(n):
        pi = r.block()
        file = pi.clip()
        angle = pi.u(2) & 16
        pi.u()
        start, end = pi.u(4), pi.u(4)
        if end < start:
            raise ValueError("negative PlayItem duration")
        pi.take(12)
        variants = []
        if angle:
            count = pi.u()
            pi.u()
            for _ in range(count - 1):
                variants.append(pi.clip())
                pi.u()
        try:
            for sub, clip, pid in ig_routes(pi):
                routes.add((file if sub is None else sub, clip, pid))
        except ValueError as exc:
            notes.append(f"item {i} cannot read IG streams: {exc}")
        items.append(
            dict(file=file, start=start, end=end, offset=ticks, angles=variants)
        )
        ticks += end - start
    for _ in range(subcount):
        sp = r.block(4)
        sp.u()
        kind = sp.u()
        sp.take(3)
        groups = []
        for _ in range(sp.u()):
            entry = sp.block()
            clips = [entry.clip()]
            multi = entry.u(4) & 1
            entry.take(15)
            if multi:
                for _ in range(entry.u() - 1):
                    clips.append(entry.clip())
                    entry.u()
            groups.append(clips)
        subitems.append(groups)
        subpaths.append(
            {"type": kind, "files": [name for group in groups for name in group]}
        )
    for i in range(m.u(2)):
        m.u()
        kind, idx, when = m.u(), m.u(2), m.u(4)
        m.take(6)
        if idx >= len(items):
            raise ValueError("bad mark index")
        pi = items[idx]
        delta = when - pi["start"]
        if not pi["start"] <= when <= pi["end"]:
            notes.append(f"mark {i} outside item {idx}")
        marks.append(
            dict(
                mark=i,
                type=kind,
                item=idx,
                file=pi["file"],
                ticks=when,
                seconds=round((pi["offset"] + delta) / 45000, 3),
                in_bounds=pi["start"] <= when <= pi["end"],
            )
        )
    streams = set()
    for key, clip, pid in sorted(routes, key=str):
        if isinstance(key, int):
            if key >= len(subpaths):
                notes.append(f"IG PID {pid} refers to missing subpath {key}")
                continue
            if clip is None:
                files = subpaths[key]["files"]
            else:
                files = [group[clip] for group in subitems[key] if clip < len(group)]
                if len(files) < len(subitems[key]):
                    notes.append(
                        f"IG PID {pid} missing subclip {clip} on subpath {key}"
                    )
        else:
            files = [key]
        streams.update((file, pid) for file in files)
    for sp in subpaths:
        if sp["type"] == 3:
            for name in sp["files"]:
                if not any(k == name for k, _ in streams):
                    streams.add((name, 0x1400))
    return dict(
        seconds=round(ticks / 45000, 3),
        mode=mode,
        notes=notes,
        items=items,
        marks=marks,
        subpaths=subpaths,
        ig=[dict(file=file, pid=pid) for file, pid in sorted(streams)],
    )


def follow(commands, index, obj, playlists, context=None):
    """Trace one straight-line HDMV path to its first playback action. Stop at ambiguity."""
    regs, trace, steps = {}, [], 0
    while steps < 24:
        steps += 1
        if not commands:
            return dict(trace=trace, unresolved="missing target or no action")
        for op, *args in commands:
            if op in ("Nop", "SetStream", "SetSecondary", "SetOutput"):
                continue
            if (
                op == "Move"
                and len(args) == 2
                and isinstance(args[0], str)
                and args[0].startswith("R")
            ):
                regs[args[0]] = regs.get(args[1], args[1])
                continue
            vals = [regs.get(a, a) for a in args]
            if op in ("Add", "Sub") and len(args) == 2 and str(args[0]).startswith("R"):
                if all(isinstance(v, int) for v in vals):
                    value = vals[0] + vals[1] if op == "Add" else vals[0] - vals[1]
                    regs[args[0]] = min(0xFFFFFFFF, max(0, value))
                else:
                    regs.pop(args[0], None)
                continue
            if (
                op in ("JumpTitle", "CallTitle", "JumpObject", "CallObject")
                and len(vals) == 1
            ):
                ref = vals[0]
                if not isinstance(ref, int):
                    return dict(trace=trace, unresolved=f"dynamic {op} {ref}")
                if op.endswith("Title"):
                    trace.append(f"title {ref}")
                    ref = index.get(str(ref), {}).get("object")
                    if ref is None:
                        return dict(trace=trace, unresolved="BD-J or missing title")
                trace.append(f"object {ref}")
                commands = obj.get(str(ref))
                break
            if op in ("PlayPL", "PlayPI", "PlayMark", "LinkPI", "LinkMark"):
                if op.startswith("Link"):
                    vals.insert(0, context)
                if (
                    not vals
                    or not isinstance(vals[0], int)
                    or str(vals[0]) not in playlists
                ):
                    return dict(trace=trace, unresolved="missing or dynamic playlist")
                num = vals[0]
                pl = playlists[str(num)]
                result = dict(trace=trace, playlist=num, action=op)
                if op == "PlayPL" and pl.get("mode", "sequential") != "sequential":
                    return dict(**result, unresolved="non-sequential playback")
                idx = 0
                if op != "PlayPL":
                    if len(vals) != 2 or not isinstance(vals[1], int):
                        return dict(**result, unresolved="dynamic entry point")
                    idx = vals[1]
                    if op.endswith("Mark"):
                        if (
                            not 0 <= idx < len(pl["marks"])
                            or not pl["marks"][idx]["in_bounds"]
                        ):
                            return dict(**result, unresolved="invalid mark")
                        mark = pl["marks"][idx]
                        result.update(mark=idx, seconds=mark["seconds"])
                        idx = mark["item"]
                if not 0 <= idx < len(pl["items"]):
                    return dict(**result, unresolved="invalid PlayItem")
                result.update(item=idx, file=pl["items"][idx]["file"])
                return result
            if op == "ButtonPage" and len(vals) == 2:
                if trace:
                    # MovieObject register setup can precede a playback command.
                    continue
                if isinstance(vals[1], int):
                    page = vals[1] & 255 if vals[1] >> 31 else None
                    if not isinstance(vals[0], int):
                        return dict(
                            trace=trace, page=page, unresolved="dynamic button focus"
                        )
                    return dict(
                        trace=trace,
                        page=page,
                        button=vals[0] & 65535 if vals[0] >> 31 else None,
                    )
            if op == "PopupOff":
                return dict(trace=trace, action=op)
            return dict(trace=trace, unresolved=f"needs runtime state: {op}")
        else:
            return dict(trace=trace, unresolved="no playback command")
    return dict(trace=trace, unresolved="branch limit")
