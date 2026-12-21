#!/bin/sh
# What the service manager runs: the page's server, replaced by node itself so a SIGTERM reaches it (it stops its refresh timer and closes).
# RATCHETS_WEB_NODE names the node binary (the installer fills it in); arguments (e.g. --config FILE) pass through.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1
exec "${RATCHETS_WEB_NODE:-node}" "$here/../bin/ratchets-web.mjs" "$@"
