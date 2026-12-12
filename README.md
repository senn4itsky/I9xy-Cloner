<div align="center">

<img src="assets/logo_128.png" width="96" alt="I9xy Cloner">

# I9xy Cloner

**A Discord server cloner with an interface that doesn't look like a config file.**

Clones roles, channels, permissions, emojis and bans from one server into another —
with a live activity log, a stoppable progress bar, and a graphite UI that fades,
sweeps and settles instead of blinking.

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-27282d?style=flat-square&logo=windows&logoColor=e2e2de)
![Python](https://img.shields.io/badge/python-3.10%2B-27282d?style=flat-square&logo=python&logoColor=e2e2de)
![GUI](https://img.shields.io/badge/gui-tkinter-27282d?style=flat-square&logo=python&logoColor=e2e2de)
![License](https://img.shields.io/badge/license-MIT-27282d?style=flat-square)

</div>

![I9xy Cloner](assets/screenshot.png)

---

## ✨ Features

| | |
|---|---|
| 🔑 **Token validation** | User token or bot token — flip the **BOT** pill |
| 🗂️ **Server picker** | Every server on the token, one click to set source or target |
| 🎭 **Roles** | Name, colour, permissions, hoist, mentionable — plus a position sync pass afterwards |
| 📁 **Channels** | Categories, text, announcement, forum, voice, stage — created in the right order, under the right parent |
| 🔐 **Permissions** | Channel overwrites remapped from source roles onto the roles just created |
| 😄 **Emojis** | PNG and animated GIF, fetched and re-uploaded |
| 🔨 **Bans** | Optional ban list copy |
| 🧹 **Wipe target** | Clear channels, roles, emojis and bans before cloning |
| 📊 **Live log** | Colour-coded activity feed, filterable by **ROLES / CHANNELS / EMOJIS / BANS** |
| ⏹️ **Stoppable** | Click the progress bar to stop mid-clone |
| 🎨 **Six palettes** | Entire UI reskins from one file |

---

## 🚀 Quick start

**Ready-made exe** — grab `I9xy Cloner.exe` from [Releases](../../releases), double-click. No Python needed.

**From source**

```powershell
python -m pip install -r requirements.txt
python main.py
```

Python 3.10 or newer. Only dependency: `requests`.

---

## 🛠️ Build the exe

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

Output: `dist\I9xy Cloner.exe` — onefile, windowed, Eye of Horus icon and version
metadata embedded from `version_info.txt`.

---

## 🎨 Reskin — one file

Everything visual lives in `i9xy/theme.py`. No colours in `ui.py`, no fonts in
`cloner.py` — change the palette, the whole app follows.

| Palette | Field | Accent |
|---|---|---|
| **`lazy`** *(default)* | `#27282d` ![](https://img.shields.io/badge/-27282d-27282d?style=flat-square) | `#e2e2de` ![](https://img.shields.io/badge/-e2e2de-e2e2de?style=flat-square) |
| `obsidian` | `#0b0b0d` ![](https://img.shields.io/badge/-0b0b0d-0b0b0d?style=flat-square) | `#c2410c` ![](https://img.shields.io/badge/-c2410c-c2410c?style=flat-square) |
| `crimson` | `#0d0d0f` ![](https://img.shields.io/badge/-0d0d0f-0d0d0f?style=flat-square) | `#c0392b` ![](https://img.shields.io/badge/-c0392b-c0392b?style=flat-square) |
| `midnight` | `#0a0d14` ![](https://img.shields.io/badge/-0a0d14-0a0d14?style=flat-square) | `#2f6fed` ![](https://img.shields.io/badge/-2f6fed-2f6fed?style=flat-square) |
| `toxic` | `#0b0f0c` ![](https://img.shields.io/badge/-0b0f0c-0b0f0c?style=flat-square) | `#3fa34d` ![](https://img.shields.io/badge/-3fa34d-3fa34d?style=flat-square) |
| `violet` | `#0d0a12` ![](https://img.shields.io/badge/-0d0a12-0d0a12?style=flat-square) | `#8b5cf6` ![](https://img.shields.io/badge/-8b5cf6-8b5cf6?style=flat-square) |

Try one without editing code:

```powershell
$env:I9XY_THEME = "midnight"
python main.py
```

Each palette is a flat dict — hex strings, corner radii, and flags (`GRID`,
`LOG_TIME`). `ACCENT_FG` picks the ink that sits on top of an accent fill, so a
near-white button gets dark text and a saturated one gets light text. `FONTS`
holds every font tuple; a palette can override any of them through its own
`FONTS` dict.

---

## 🌊 Motion

`i9xy/anim.py` is a small tween engine — `tween`, `loop`, `tween_color`,
`cancel`, `stop_all` — with one `Animator` on `App` handing out frames at
`FRAME_MS = 16`. Every job owns a string key, so nothing stacks or leaks.

- **Buttons** — hover fill fades over 140 ms, press sinks the face 1.4 px, release springs back on `ease_out_back`, and a soft radial flash blooms from the click point, clipped to the corner radius
- **Primary CTA** — a light sweep crosses the face every ~5 s at rest
- **Clone bar** — barber-pole stripe while running, darker leading tip, progress lerps over 260 ms instead of jumping
- **Pills** — active and dim states cross-fade over 190 ms
- **Rows** — hover tints fade over 110 ms
- **Header** — the Eye of Horus drifts ±1.6 px on a sine, the window fades in over 280 ms, the status line cross-fades colour by level

Sheen and ripple blend from the live accent, so a light accent gets a dark sheen
and a dark accent gets a light one.

---

## 🗂️ Project layout

```
main.py              entry point
i9xy/theme.py        palettes + fonts   <- reskin here
i9xy/anim.py         tween engine
i9xy/api.py          Discord REST client (rate-limit aware)
i9xy/cloner.py       clone + clear engine
i9xy/ui.py           tkinter interface
assets/              logo, exe icon, screenshot
tools/make_assets.py regenerate assets from one image
build.ps1            PyInstaller build
version_info.txt     exe metadata (name, version, copyright)
```

---

## 📝 Notes

- **Server IDs** — right-click a server in Discord → *Copy Server ID* (needs Developer Mode in Appearance settings)
- **Permissions on the target** — Manage Channels, Manage Roles, Manage Emojis, Ban Members and Manage Server, or parts of the clone will be skipped with a warning in the log
- **Bot tokens** — toggle **BOT** before validating
- The activity log keeps 3,000 entries and rebuilds itself when it trims, so a long clone doesn't slow down
- The window shrinks to fit small screens; the log absorbs the lost height

---

<div align="center">

**MIT** — see [LICENSE](LICENSE) · Copyright (c) 2026 I9xy

</div>
