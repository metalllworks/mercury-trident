# Third-party parts

Everything in this repository is under the Metal License (LICENSE) except the parts below. They keep their own
licenses because those licenses require it, and section 7 of the Metal License leaves their terms in force.

## Code in this repository that must stay open source

| Part | License | Why it can't be under the Metal License |
|------|---------|------------------------------------------|
| `hermes/` (kernel drivers and patches) | GPL-2.0 | It is compiled into the Linux kernel. Anything built into Linux is a derivative of Linux and must be GPL-2.0. Its source has to be offered to anyone who receives Mercury. |
| `rootfs/kwin-effects/` (window effects) | GPL-2.0-or-later | They are plugins loaded inside KWin, which is GPL. Its source has to be offered to anyone who receives Mercury. |

## Bundled libraries (permissive, notices kept)

| Part | License |
|------|---------|
| `vendor/quicksilver/cinnabar/web/lib/supabase.js` (supabase-js) | MIT, Copyright (c) 2020 Supabase |
| Readability.js in Quicksilver | Apache-2.0, Copyright (c) 2010 Arc90 Inc |
| Figtree font | SIL Open Font License 1.1 |
| React, React Router, TanStack Query, lucide-react, clsx (games web app build) | MIT / ISC |

## Separate programs shipped in the Mercury image

These are installed unmodified from Debian or their makers and stay under their own licenses: the Linux kernel
(GPL-2.0), Debian packages (various, listed in /usr/share/doc/*/copyright), KWin (GPL), WebKitGTK (LGPL-2.1),
Wine (LGPL-2.1), Wine Mono and Wine Gecko (MIT / MPL-2.0 / LGPL), DXVK (zlib), llama.cpp (MIT), Piper (MIT).
Shipping them alongside Mercury is allowed by their licenses; the Metal License does not apply to them.
