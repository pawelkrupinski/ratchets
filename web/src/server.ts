// The composition root: reads the environment once, builds the monitor and the HTTP server, stops both on SIGTERM.
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import type { Server } from "node:http";
import { homedir, loadavg } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fileCache } from "./cache.ts";
import { ghCi, runGh } from "./ci.ts";
import { importConsumers, parseWebConfig } from "./config.ts";
import { decodeJson, isString, shape } from "./decode.ts";
import { readIfPresent } from "./files.ts";
import type { WebConfig } from "./config.ts";
import { nodeGit } from "./git.ts";
import { gitLibrary } from "./library.ts";
import { Monitor } from "./monitor.ts";
import { cacheDirectory, configDirectory, configFile, libraryRepository } from "./paths.ts";
import { renderPage } from "./render.ts";
import { fileState } from "./state.ts";

const WEB_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const STATIC: Record<string, { file: string; type: string }> = {
  "/app.js": { file: "app.js", type: "text/javascript" },
  "/style.css": { file: "style.css", type: "text/css" },
};
const MINUTE_MS = 60_000;
const FIVE_MINUTE_LOAD = 1;
const RETRY_MINUTES = 2;

/** web.tsv, else the `repo` rows of a consumers.tsv beside it; neither is an error the page shows. */
async function loadConfig(file: string, home: string): Promise<WebConfig> {
  const text = await readIfPresent(file);
  if (text !== null) return parseWebConfig(text, home);
  const consumers = await readIfPresent(join(dirname(file), "consumers.tsv"));
  if (consumers !== null) return importConsumers(consumers, home);
  throw new Error(`no config: write ${file} (web/example/web.tsv is an example)`);
}

async function packageVersion(): Promise<string> {
  const manifest = join(WEB_ROOT, "package.json");
  return decodeJson(await readFile(manifest, "utf8"), shape<{ version: string }>({ version: isString }), manifest).version;
}

type Respond = Parameters<typeof createServer>[1];

function guarded(respond: Respond): Respond {
  return async (request, response) => {
    try {
      await respond(request, response);
    } catch (error) {
      console.error(error);
      response.headersSent ? response.end() : response.writeHead(500).end("internal error\n");
    }
  };
}

function handler(monitor: Monitor, version: string): Respond {
  return async (request, response) => {
    const path = (request.url ?? "/").split("?")[0];
    if (path === "/healthz") return void response.writeHead(200).end("ok\n");
    const asset = STATIC[path];
    if (asset !== undefined) {
      const body = await readFile(join(WEB_ROOT, "public", asset.file));
      return void response.writeHead(200, { "content-type": asset.type }).end(body);
    }
    if (path !== "/") return void response.writeHead(404).end("not found\n");
    const html = renderPage({ ...monitor.snapshot(), libraryVersion: `web ${version}` });
    response.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(html);
  };
}

function shutdown(server: Server, timers: NodeJS.Timeout[]): void {
  timers.forEach(clearInterval);
  server.close(() => process.exit(0));
  server.closeAllConnections();
}

async function main(): Promise<void> {
  const home = homedir();
  const file = configFile(process.env, process.argv.slice(2), home);
  const { settings } = await loadConfig(file, home);
  const version = await packageVersion();
  const cacheDir = cacheDirectory(process.env, settings.cacheDir, home);
  const monitor = new Monitor({
    git: nodeGit,
    cache: fileCache(cacheDir),
    state: fileState(join(cacheDir, "state.json")),
    ci: ghCi(runGh),
    library: gitLibrary(nodeGit, libraryRepository(process.env, dirname(WEB_ROOT))),
    readConfig: () => loadConfig(file, home),
    fiveMinuteLoad: () => loadavg()[FIVE_MINUTE_LOAD],
    now: Date.now,
    version,
  });
  await monitor.restore();
  const server = createServer(guarded(handler(monitor, version)));
  server.listen(settings.port, settings.bind);
  const timer = setInterval(() => void monitor.refresh(), settings.refreshMinutes * MINUTE_MS);
  const retry = setInterval(() => monitor.needsRetry() && void monitor.refresh(), RETRY_MINUTES * MINUTE_MS);
  timer.unref();
  retry.unref();
  process.on("SIGTERM", () => shutdown(server, [timer, retry]));
  process.on("SIGINT", () => shutdown(server, [timer, retry]));
  console.log(`ratchets-web on http://${settings.bind}:${settings.port}/ (config ${file}; ${configDirectory(process.env, home)})`);
  await monitor.refresh();
}

main().catch((error: unknown) => {
  console.error(error);
  process.exit(1);
});
