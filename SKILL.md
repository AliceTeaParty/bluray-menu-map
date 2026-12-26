---
name: bluray-menu-map
description: "Map local Blu-ray / BD / BDMV menu items, chapters, bonus features, popup menus and background clips to exact .m2ts filenames. Use for 蓝光原盘菜单对应关系、章节定位、映像特典、按菜单识别 STREAM 文件. Combines VLC MCP menu evidence with HDMV navigation and MPLS playlists."
---

# Blu-ray menu to M2TS

Return the relationship in both directions. For each selectable menu label identify its target, and account for every local `.m2ts`, including clips without a button. Respond in the user's language. Default to **filenames only**, preserving leading zeroes, original labels and menu hierarchy. Offer a short translation when useful.

## 1. Build a local inventory

Use the supplied readable disc root or its `BDMV` folder. Keep the disc read-only. Run commands from this skill's directory with absolute input and fresh output directories in a private workspace outside the disc. Use an available Python 3.10+ interpreter. No pip packages are needed.

```sh
python scripts/inspect_disc.py "<disc>" --out "<new-evidence-directory>"
```

Read `overview.txt` first. It groups consecutive identical PlayItems and lists button targets by page. Use `disc.json` for full `inventory`, `warnings`, `first_targets`, `graphics` and raw commands. Inspect the generated grayscale PNGs to read button text. Each is a crop of one interactive graphics (IG) page. Add the page's `origin` to any crop coordinates before matching `buttons[].x/y`. Keep multiple pages and languages separate. These images can include hidden or alternate buttons. If you cannot view images, report button IDs and unresolved labels honestly.

## 2. Confirm the visible menu via VLC MCP

Use [the MCP procedure](references/vlc.md) for a short live check. It launches an empty isolated VLC and connects the pinned upstream server plus a companion server. Keep playback, navigation, frame inspection and shutdown on these MCP tools. Never send desktop input, capture the desktop, inspect another player's queue or edit global preferences. Respect any user restrictions on launching VLC.

- Observe the main menu and one relevant submenu at a time. Confirm the highlighted item before activating it. A time or length of zero does not identify a menu. A normal VLC snapshot can omit all menu buttons.
- Use the static targets to avoid playing each video. Briefly sample a leaf only when needed to resolve ambiguity. Stop once the links are established.
- In interactive mode always send `quit`, including on an early stop. Verify `closed` for the owned PID. Leave the installed helper available. If live access fails or is disallowed, use the local evidence and explicitly state which results lack live verification.

## 3. Trace and reconcile

Match the actual labels to page, button ID and coordinates. Follow each button's `routes` by parent playlist. See [evidence fields and limits](references/evidence.md) for alternate angles, repeated clips, mark offsets, BD-J and dynamic branches.

- `page` changes are navigation. A commandless heading is not a playable file. Record the hierarchy without inventing a file per heading.
- A playable route identifies an **entry** file. For sequential playlists expand `playlists[id].items` from the selected item onward to find continuations. Keep authored repetitions, shared clips and alternate angles distinct. Random or shuffled playback has no guaranteed next clip. A playlist number, title number and clip number can all differ.
- Treat a return to title 0 as navigation when it leads to the top menu. Identify the menu background and its IG source separately. A known destination page with dynamic button focus is still a page link.
- For each chapter use the referenced mark's `file` and playlist-relative `seconds`. Group shared filenames and list labels in disc order. Use timestamps when they disambiguate or the user asks for them.
- Separate startup, menu background, interactive graphics and popup graphics from selectable videos. Check each inventory row. Missing references, ambiguous branches and files with no observed link get their own status. Do not infer labels from file size, numbering or duration alone.

## 4. Report

Give a compact table with menu path and filename(s), then include auxiliary or unresolved files. Preserve many-to-many relationships. Count distinct present files against the inventory before claiming full coverage. Distinguish verified playback, decoded navigation and uncertain matches. If the user only wants names, omit technical logs, absolute paths and screenshots. Keep disc imagery and generated evidence local.
