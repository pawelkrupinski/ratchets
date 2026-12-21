#!/bin/sh
# Run every 30 s by the service manager. KeepAlive/Restart= cannot see a process that is alive and no longer answering, so this probes
# /healthz over HTTP (not a bare TCP connect, which a wedged event loop still accepts) and restarts the service when two probes 2 s
# apart both fail. RATCHETS_WEB_URL is the page's base URL; RATCHETS_WEB_RESTART the command that restarts the service.
PATH="$PATH:/usr/bin:/bin"
: "${RATCHETS_WEB_URL:?RATCHETS_WEB_URL is not set}"
: "${RATCHETS_WEB_RESTART:?RATCHETS_WEB_RESTART is not set}"

probe() { curl -fsS --max-time 3 "$RATCHETS_WEB_URL/healthz" >/dev/null 2>&1; }

if ! probe; then
  sleep 2
  if ! probe; then
    echo "$(date '+%Y-%m-%dT%H:%M:%S') $RATCHETS_WEB_URL/healthz not answering -> restart"
    sh -c "$RATCHETS_WEB_RESTART"
  fi
fi
