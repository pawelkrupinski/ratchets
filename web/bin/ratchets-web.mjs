#!/usr/bin/env node
// The launcher: checks the node version, then runs the server (native TypeScript, no build step).
const MINIMUM = [22, 18];
const [major, minor] = process.versions.node.split(".").map(Number);
if (major < MINIMUM[0] || (major === MINIMUM[0] && minor < MINIMUM[1])) {
  console.error(`ratchets-web needs node ${MINIMUM.join(".")} or newer (it runs TypeScript natively); this is ${process.versions.node}`);
  process.exit(2);
}
import("../src/server.ts").catch((error) => {
  console.error(error);
  process.exit(1);
});
