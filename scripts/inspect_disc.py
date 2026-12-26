"""Inspect a local, readable BDMV. Emit filename-only evidence and optional IG sheets."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from bluray import parse_index, objects, playlist, follow
from graphics import inspect_ig
from overview import overview


def children(folder):
    return {p.name.lower(): p for p in folder.iterdir() if not p.is_symlink()}


def inspect(root, limit, out=None):
    bdmv = root if root.name.lower() == "bdmv" else children(root).get("bdmv")
    if not bdmv:
        raise ValueError("expected a disc root or BDMV")
    files = children(bdmv)
    if "stream" not in files or not files["stream"].is_dir():
        raise ValueError("expected a BDMV/STREAM directory")
    streams = {
        n: p
        for n, p in children(files["stream"]).items()
        if n.endswith(".m2ts") and p.is_file()
    }
    if not streams:
        raise ValueError("no M2TS files")
    if out:
        if out.resolve().is_relative_to(bdmv.resolve().parent):
            raise ValueError("choose output outside the disc")
        out.mkdir(exist_ok=False, parents=True)
    warnings, pls, graphics, refs = [], {}, [], defaultdict(set)
    errors = (ValueError, OSError, IndexError, KeyError)

    def read(key, fn):
        try:
            return fn(files[key])
        except errors as exc:
            warnings.append(f"{key}: {exc}")
            return {}

    index = read("index.bdmv", parse_index)
    objs = read("movieobject.bdmv", objects)
    if any("bdj" in v for v in index.values()):
        warnings.append("BD-J entry detected. Check dynamic navigation through VLC.")
    if "playlist" not in files:
        warnings.append("missing PLAYLIST directory")
    else:
        for p in sorted(children(files["playlist"]).values()):
            if p.suffix.lower() != ".mpls":
                continue
            try:
                if len(p.stem) != 5 or not p.stem.isascii() or not p.stem.isdecimal():
                    raise ValueError("expected a five-digit playlist number")
                num = int(p.stem)
                pls[str(num)] = playlist(p)
                warnings.extend(f"{p.name}: {note}" for note in pls[str(num)]["notes"])
            except errors as exc:
                warnings.append(f"{p.name}: {exc}")
    if not pls:
        warnings.append("no readable playlist")
    roles = {k: set() for k in streams}
    for key, pl in pls.items():
        for item in pl["items"]:
            roles.setdefault(item["file"], set()).add(f"PL{key} main")
            for angle in item["angles"]:
                roles.setdefault(angle, set()).add(f"PL{key} angle")
        for sub in pl["subpaths"]:
            for name in sub["files"]:
                roles.setdefault(name, set()).add(f"PL{key} subpath {sub['type']}")
        for ig in pl["ig"]:
            refs[ig["file"], ig["pid"]].add(int(key))
    targets = {}
    for name, entry in index.items():
        if "object" in entry:
            targets[name] = follow([["JumpObject", entry["object"]]], index, objs, pls)
    for (name, pid), parents in sorted(refs.items()):
        if name not in streams:
            continue
        try:
            scenes = inspect_ig(streams[name], pid, limit, out, warnings)
        except errors as exc:
            warnings.append(f"{name} IG PID {pid}: {exc}")
            continue
        if streams[name].stat().st_size > limit:
            warnings.append(f"{name} IG scan limited to {limit // 1048576} MiB")
        if not scenes:
            warnings.append(f"{name} PID {pid}: no interactive composition")
        for scene in scenes:
            scene.update(file=name, pid=pid, playlists=sorted(parents))
            for page in scene["pages"]:
                for button in page["buttons"]:
                    button["routes"] = {}
                    if button["commands"]:
                        button["routes"] = {
                            str(pl): follow(button["commands"], index, objs, pls, pl)
                            for pl in sorted(parents)
                        }
            graphics.append(scene)
    if not graphics:
        warnings.append("no decoded IG pages. Menu labels need runtime evidence")
    inventory = [
        {
            "file": streams[name].name if name in streams else name,
            "present": name in streams,
            "roles": sorted(roles[name]),
        }
        for name in sorted(roles)
    ]
    for row in inventory:
        if not row["present"]:
            warnings.append(f"missing {row['file']}")
        elif not row["roles"]:
            warnings.append(f"no parsed reference for {row['file']}")
    return dict(
        inventory=inventory,
        titles=index,
        objects=objs,
        first_targets=targets,
        playlists=pls,
        graphics=graphics,
        warnings=warnings,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("disc", type=Path)
    cli.add_argument(
        "--out", type=Path, help="new local evidence directory outside the disc"
    )
    cli.add_argument(
        "--scan-mib", type=int, default=32, help="prefix per IG stream (1-256)"
    )
    args = cli.parse_args()
    if not 1 <= args.scan_mib <= 256:
        cli.error("--scan-mib must be 1 through 256")
    try:
        result = inspect(args.disc.resolve(strict=True), args.scan_mib << 20, args.out)
        data = json.dumps(result, indent=2, ensure_ascii=False)
        if args.out:
            (args.out / "disc.json").write_text(data, encoding="utf-8")
            (args.out / "overview.txt").write_text(overview(result), encoding="utf-8")
            print(
                json.dumps(
                    {
                        k: len(result[k])
                        for k in ("inventory", "playlists", "graphics", "warnings")
                    }
                )
            )
            for scene in result["graphics"]:
                for p in scene["pages"]:
                    if p.get("sheet"):
                        print(
                            p["sheet"],
                            "origin",
                            p["origin"],
                            "buttons",
                            len(p["buttons"]),
                        )
            for note in result["warnings"]:
                print("Review:", note, file=sys.stderr)
        else:
            print(data)
    except (OSError, ValueError, KeyError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
