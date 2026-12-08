# Quicksilver

An independent web browser for Linux. Quicksilver's own code (`quicksilver.py`, ~2,200 lines of Python + GTK 3) runs the whole browser — window, vertical tab sidebar, toolbar, address bar, navigation, history, bookmarks, downloads, permissions, passwords, sessions and settings. The **WebKit** engine (WebKitGTK 2.54) renders and runs web pages, each tab in its own sandboxed process.

Not Firefox, not Chromium, not Electron, not a WebView wrapper around someone else's UI.

## Install

```bash
./install.sh
```

Checks for the system pieces it needs and installs any that are missing **once**, using your distro's package manager (pacman, apt, dnf or zypper — asks for sudo only then):
WebKitGTK 4.1 + GObject introspection, GStreamer base/good/bad/libav (video and audio), libsecret (password keyring), bubblewrap + xdg-dbus-proxy (web-content sandbox).
Then it copies Quicksilver to `~/.local/share/quicksilver/app`, adds a `quicksilver` command, an app-menu entry and icons.

```bash
quicksilver                    # launch
quicksilver --private-window   # private window
quicksilver --profile work     # separate profile (own history, cookies, bookmarks; runs alongside)
quicksilver --make-default     # set as default browser
./uninstall.sh                 # remove (keeps your data; --purge deletes it)
```

Or run straight from the source tree: `python3 quicksilver.py`.

## Source layout (the raw code)

| Path | What |
|---|---|
| `quicksilver.py` | The browser: app, windows, tabs, toolbar, address bar + autocomplete, navigation, history/bookmarks/permissions store (SQLite), downloads, password manager (libsecret), ad/tracker blocking, HTTPS upgrade, reader view, find, zoom, print, save, screenshots, sessions, profiles, `quicksilver://` pages and their bridge |
| `style.css` | GTK stylesheet for the browser window (colours come from the theme in `quicksilver.py`) |
| `ui/home/` | Home screen / new tab (clock, upcoming events + iCal feeds, bookmark tiles, search, weather, wallpaper) |
| `ui/directory/` | Discover: 300 websites in 30 categories |
| `ui/settings/` | Settings, history, downloads, passwords, site data and permissions |
| `ui/lib/` | Shared page code: design tokens, bridge, settings store, iCal parser, site list, Readability.js (Mozilla, Apache-2.0) |
| `branding/` | Icon (mercury drop) and desktop entry |
| `install.sh`, `uninstall.sh` | Installer / remover |
| `tests/` | `test_core.py` (logic), `e2e.py` (real browser vs real sites), `shots.py` (screenshots) |

Runtime data: `~/.local/share/quicksilver/data` (SQLite DB, cookies, site storage, session), cache in `~/.cache/quicksilver`, passwords in your system keyring.

## Features

- **Tabs:** vertical sidebar (resizable, collapsible), drag to reorder, pin, duplicate, mute, groups (collapsible), move to new window, close others, recently closed (Ctrl+Shift+T), tab search (Ctrl+Shift+A), session restore with lazy loading, crash isolation + auto-retry.
- **Navigation:** back/forward (right-click for history), reload/stop, home, address bar that takes URLs, domains or searches, autocomplete from history and bookmarks plus live search suggestions, HTTPS indicator with site info (certificate, permissions, clear site data).
- **Search:** Google, Bing, DuckDuckGo, Brave Search, Ecosia.
- **Privacy & security:** per-tab sandboxed processes, private windows (nothing on disk), Intelligent Tracking Prevention, third-party cookie blocking, built-in ad/tracker blocker, HTTPS upgrade with fallback, certificate error pages, per-site permission prompts (camera, mic, location, notifications) with remembered decisions, pop-up blocking, clear data by time range, per-site data removal.
- **Passwords:** offers to save on sign-in and to fill on login pages; stored encrypted in the system keyring (GNOME Keyring / KWallet), never in plain text.
- **Downloads:** real downloads with progress, cancel, retry, open, show in folder, history, configurable folder, ask-where-to-save.
- **Pages:** find in page, zoom (remembered per site), print, save page (MHTML), view source, full-page screenshot (Ctrl+Shift+S), Reader View (F9), Web Inspector (F12), fullscreen (F11), spell check.
- **Home:** live clock/date, upcoming events (your own or iCal subscriptions), bookmark tiles with folders and drag-reorder, fern wallpaper / your image / colour / gradient, weather (Open-Meteo), tips.
- **Look:** dark / light / system, sage or forest-green accent, compact chrome with Quicksilver's own icons and window controls.

## Known limitations (engine)

- **No DRM (Widevine):** WebKitGTK has no Widevine module, so Netflix, Disney+, Spotify's web player and similar won't play protected media.
- **No browser extensions:** WebKitGTK has no WebExtensions support.
- **No picture-in-picture, no download pause/resume:** not provided by WebKitGTK.
- **No sync or translation:** these are Google/Mozilla cloud services.
- Some sites show "unsupported browser" banners to WebKit on Linux.

## Tests

```bash
python3 tests/test_core.py                                              # logic: URL parsing, blocklist, bookmarks, history
QS_TEST_MONITOR=1 QS_DATA=/tmp/qs-e2e python3 quicksilver.py --test tests/e2e.py   # real sites → docs/TEST-REPORT.md
```

Licences: Quicksilver is under the Metal License (LICENSE). WebKitGTK — LGPL-2.1; Readability.js — Apache-2.0.
