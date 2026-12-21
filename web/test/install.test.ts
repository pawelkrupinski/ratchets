import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { test } from "node:test";

const INSTALL = new URL("../../bin/ratchets-web-install", import.meta.url).pathname;
const ROOT = new URL("../..", import.meta.url).pathname.replace(/\/$/, "");

function printed(platform: string, ...extra: string[]): string {
  const env = { PATH: process.env.PATH ?? "", HOME: "/fake/home", XDG_CONFIG_HOME: "" };
  return execFileSync("bash", [INSTALL, "--print", "--platform", platform, "--node", "/fake/bin/node", "--label", "rw", "--port", "8123", ...extra], { env, encoding: "utf8" });
}

test("--print on macos shows a launchd agent and a watchdog agent filled from the machine", () => {
  const out = printed("macos");
  assert.match(out, /=== \/fake\/home\/Library\/LaunchAgents\/rw\.plist/);
  assert.match(out, /=== \/fake\/home\/Library\/LaunchAgents\/rw-watchdog\.plist/);
  assert.match(out, /<key>KeepAlive<\/key><true\/>/);
  assert.match(out, /<key>StartInterval<\/key><integer>30<\/integer>/);
  assert.ok(out.includes(`${ROOT}/web/service/start.sh`));
  assert.ok(out.includes("<key>RATCHETS_WEB_NODE</key><string>/fake/bin/node</string>"));
  assert.ok(out.includes("<string>http://127.0.0.1:8123</string>"));
  assert.match(out, /\$ launchctl bootstrap gui\/\d+ \/fake\/home\/Library\/LaunchAgents\/rw\.plist/);
});

test("--print on linux shows a systemd --user unit, a watchdog service and its timer", () => {
  const out = printed("linux", "--config", "/fake/web.tsv");
  assert.match(out, /=== \/fake\/home\/\.config\/systemd\/user\/rw\.service/);
  assert.match(out, /=== \/fake\/home\/\.config\/systemd\/user\/rw-watchdog\.timer/);
  assert.match(out, /Restart=always/);
  assert.ok(out.includes(`ExecStart=/bin/sh ${ROOT}/web/service/start.sh --config /fake/web.tsv`));
  assert.ok(out.includes("RATCHETS_WEB_RESTART=systemctl --user restart rw.service"));
  assert.match(out, /OnUnitActiveSec=30/);
  assert.match(out, /\$ systemctl --user enable --now rw\.service rw-watchdog\.timer/);
});

test("--print --uninstall shows what it would stop and remove, and writes nothing", () => {
  const out = printed("linux", "--uninstall");
  assert.match(out, /\$ systemctl --user disable --now rw-watchdog\.timer rw\.service/);
  assert.match(out, /rm \/fake\/home\/\.config\/systemd\/user\/rw\.service/);
});
