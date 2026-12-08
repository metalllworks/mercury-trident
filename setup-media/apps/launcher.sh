#!/bin/sh
# Opens a Cinnabar web app in its own window: Chrome, Edge or Brave app mode, else the default browser.
URL="$(cat "$(dirname "$0")/../Resources/url")"
for b in "Google Chrome" "Microsoft Edge" "Brave Browser" "Chromium"; do
  if open -Ra "$b" 2>/dev/null; then exec open -na "$b" --args --app="$URL"; fi
done
exec open "$URL"
