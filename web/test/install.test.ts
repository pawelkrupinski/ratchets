import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cpSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

const INSTALL = new URL("../../bin/ratchets-web-install", import.meta.url).pathname;
const ROOT = new URL("../..", import.meta.url).pathname.replace(/\/$/, "");
const CURRENT = "/fake/home/.local/share/ratchets/web/current";

function printed(platform: string, ...extra: string[]): string {
  const env = { PATH: process.env.PATH ?? "", HOME: "/fake/home", XDG_CONFIG_HOME: "", XDG_DATA_HOME: "" };
  return execFileSync("bash", [INSTALL, "--print", "--platform", platform, "--node", "/fake/bin/node", "--label", "rw", "--port", "8123", "--ref", "v9.9.9", ...extra], { env, encoding: "utf8" });
}

/** What --print would write, without the commands it would run (the first install clones from the source clone). */
function files(out: string): string {
  return out.split("\n").filter((line) => !line.startsWith("$ ")).join("\n");
}

test("--print on macos shows a launchd agent and a watchdog agent filled from the machine", () => {
  const out = printed("macos");
  assert.match(out, /=== \/fake\/home\/Library\/LaunchAgents\/rw\.plist/);
  assert.match(out, /=== \/fake\/home\/Library\/LaunchAgents\/rw-watchdog\.plist/);
  assert.match(out, /<key>KeepAlive<\/key><true\/>/);
  assert.match(out, /<key>StartInterval<\/key><integer>30<\/integer>/);
  assert.ok(out.includes(`${CURRENT}/web/service/start.sh`));
  assert.ok(!files(out).includes(ROOT), "the units never name the source clone");
  assert.ok(out.includes("<key>RATCHETS_WEB_NODE</key><string>/fake/bin/node</string>"));
  assert.ok(out.includes("<string>http://127.0.0.1:8123</string>"));
  assert.match(out, /\$ launchctl bootstrap gui\/\d+ \/fake\/home\/Library\/LaunchAgents\/rw\.plist/);
});

test("--print on linux shows a systemd --user unit, a watchdog service and its timer", () => {
  const out = printed("linux", "--config", "/fake/web.tsv");
  assert.match(out, /=== \/fake\/home\/\.config\/systemd\/user\/rw\.service/);
  assert.match(out, /=== \/fake\/home\/\.config\/systemd\/user\/rw-watchdog\.timer/);
  assert.match(out, /Restart=always/);
  assert.ok(out.includes(`ExecStart=/bin/sh ${CURRENT}/web/service/start.sh --config /fake/web.tsv`));
  assert.ok(!files(out).includes(ROOT), "the units never name the source clone");
  assert.ok(out.includes("RATCHETS_WEB_RESTART=systemctl --user restart rw.service"));
  assert.match(out, /OnUnitActiveSec=30/);
  assert.match(out, /\$ systemctl --user enable --now rw\.service rw-watchdog\.timer/);
});

test("--print --uninstall shows what it would stop and remove, and writes nothing", () => {
  const out = printed("linux", "--uninstall");
  assert.match(out, /\$ systemctl --user disable --now rw-watchdog\.timer rw\.service/);
  assert.match(out, /rm \/fake\/home\/\.config\/systemd\/user\/rw\.service/);
});

/** A throwaway library clone (the installer, the service scripts, tagged releases) and a fake home with a stub systemctl. */
function sandbox(): { clone: string; home: string; run: (...args: string[]) => string; release: (tag: string, marker: string) => void } {
  const base = mkdtempSync(join(tmpdir(), "ratchets-web-install-"));
  const clone = join(base, "clone");
  const home = join(base, "home");
  const stubs = join(base, "stubs");
  mkdirSync(join(clone, "bin"), { recursive: true });
  mkdirSync(join(clone, "web"), { recursive: true });
  mkdirSync(stubs);
  cpSync(INSTALL, join(clone, "bin/ratchets-web-install"));
  cpSync(INSTALL.replace("-install", "-release"), join(clone, "bin/ratchets-web-release"));
  cpSync(join(ROOT, "web/service"), join(clone, "web/service"), { recursive: true });
  writeFileSync(join(stubs, "systemctl"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  const git = (...args: string[]): void => void execFileSync("git", ["-C", clone, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", ...args], { encoding: "utf8" });
  git("init", "--quiet");
  const env = { PATH: `${stubs}:${process.env.PATH ?? ""}`, HOME: home, XDG_CONFIG_HOME: "", XDG_DATA_HOME: "" };
  return {
    clone,
    home,
    run: (...args) => execFileSync("bash", [join(clone, "bin/ratchets-web-install"), "--platform", "linux", "--node", "/fake/bin/node", ...args], { env, encoding: "utf8" }),
    release: (tag, marker) => {
      writeFileSync(join(clone, "web/marker.txt"), marker);
      git("add", "--all");
      git("commit", "--quiet", "-m", marker);
      git("tag", tag);
    },
  };
}

test("an install exports the latest release, points `current` at it and writes units that never name the source clone", () => {
  const box = sandbox();
  box.release("v0.1.0", "one");
  box.release("v0.2.0", "two");
  box.run();
  const data = join(box.home, ".local/share/ratchets/web");
  assert.equal(readlinkSync(join(data, "current")), join(data, "v0.2.0"));
  assert.equal(readFileSync(join(data, "current/web/marker.txt"), "utf8"), "two");
  assert.ok(!existsSync(join(data, "current/.git")), "an export, not a working tree");
  const unit = readFileSync(join(box.home, ".config/systemd/user/ratchets-web.service"), "utf8");
  assert.ok(unit.includes(`ExecStart=/bin/sh ${data}/current/web/service/start.sh`));
  assert.ok(unit.includes(`RATCHETS_WEB_LIBRARY=${data}/library.git`));
  assert.ok(!unit.includes(box.clone), "the unit never names the source clone");
});

test("--ref installs that release, not the latest", () => {
  const box = sandbox();
  box.release("v0.1.0", "one");
  box.release("v0.2.0", "two");
  box.run("--ref", "v0.1.0");
  const data = join(box.home, ".local/share/ratchets/web");
  assert.equal(readFileSync(join(data, "current/web/marker.txt"), "utf8"), "one");
});

test("--upgrade switches `current` to the newer release, atomically, and leaves the old release in place", () => {
  const box = sandbox();
  box.release("v0.1.0", "one");
  box.run();
  const data = join(box.home, ".local/share/ratchets/web");
  box.release("v0.1.1", "one-point-one");
  box.run("--upgrade");
  assert.ok(lstatSync(join(data, "current")).isSymbolicLink());
  assert.equal(readlinkSync(join(data, "current")), join(data, "v0.1.1"));
  assert.equal(readFileSync(join(data, "v0.1.0/web/marker.txt"), "utf8"), "one");
  assert.deepEqual(readdirSync(data).filter((name) => name.includes("staging") || name.includes(".new.")), []);
});

test("--uninstall removes the units and leaves the releases", () => {
  const box = sandbox();
  box.release("v0.1.0", "one");
  box.run();
  box.run("--uninstall");
  const units = join(box.home, ".config/systemd/user");
  assert.deepEqual(readdirSync(units), []);
  assert.ok(existsSync(join(box.home, ".local/share/ratchets/web/v0.1.0")));
});
