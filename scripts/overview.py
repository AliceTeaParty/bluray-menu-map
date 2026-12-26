"""Compact text for agents. Preserve route context and consecutive repetitions."""

from itertools import groupby


def describe(route):
    parts = list(route.get("trace", []))
    if "page" in route:
        page = route["page"]
        parts.append("current page" if page is None else f"page {page}")
    for key in (
        "button",
        "action",
        "playlist",
        "mark",
        "seconds",
        "item",
        "file",
        "unresolved",
    ):
        if route.get(key) is not None:
            parts.append(f"{key}={route[key]}")
    return " -> ".join(parts)


def timeline(pl):
    def identity(item):
        return item["file"], item["start"], item["end"], tuple(item["angles"])

    first = 0
    for (name, start, end, angles), group in groupby(pl["items"], key=identity):
        n = sum(1 for _ in group)
        span = str(first) if n == 1 else f"{first}-{first + n - 1} (x{n})"
        alt = " angles=" + ",".join(angles) if angles else ""
        yield f"  item {span}  {name}  ticks={start}..{end}{alt}"
        first += n


def overview(disc):
    lines = ["STREAM inventory"]
    for row in disc["inventory"]:
        state = "" if row["present"] else "MISSING "
        roles = ", ".join(row["roles"]) or "no parsed reference"
        lines.append(f"{state}{row['file']}  {roles}")
    lines.append("\nIndex entry points (initial register state may be unknown)")
    for key, entry in disc["titles"].items():
        label = {"first": "First Play", "0": "Top Menu"}.get(key, "Title " + key)
        target = disc["first_targets"].get(key)
        lines.append(f"{label}  {describe(target) if target else entry}")
    lines.append("\nPlaylists in authored order")
    for num, pl in disc["playlists"].items():
        lines.append(f"PL{num}  {pl['mode']}  {len(pl['marks'])} marks")
        lines.extend(timeline(pl))
    lines.append(
        "\nButtons in full canvas coordinates. Read labels from sheets or VLC."
    )
    for scene in disc["graphics"]:
        lines.append(
            f"\n{scene['mode']}  {scene['file']}  PID {scene['pid']}  parents={scene['playlists']}"
        )
        for page in scene["pages"]:
            sheet = page.get("sheet", "no sheet")
            lines.append(
                f"page {page['page']}  {sheet}  origin={page.get('origin')}  default={page['selected']}"
            )
            for b in page["buttons"]:
                pos = f"  #{b['id']} ({b['x']},{b['y']})"
                if b["auto"]:
                    pos += " auto"
                if not b["routes"]:
                    lines.append(pos + "  no command")
                for parent, route in b["routes"].items():
                    lines.append(f"{pos}  PL{parent} -> {describe(route)}")
    if disc["warnings"]:
        lines.extend(["\nReview", *disc["warnings"]])
    return "\n".join(lines) + "\n"
