// Where the page keeps its files, from the environment: nothing is a fixed path.
import { homedir } from "node:os";
import { join } from "node:path";

export interface Environment {
  [name: string]: string | undefined;
}

export function configDirectory(env: Environment, home: string = homedir()): string {
  return join(env.XDG_CONFIG_HOME ?? join(home, ".config"), "ratchets");
}

/** `--config FILE` beats RATCHETS_WEB_CONFIG beats `<config dir>/web.tsv`. */
export function configFile(env: Environment, args: string[], home: string = homedir()): string {
  const flag = args.indexOf("--config");
  if (flag >= 0 && args[flag + 1] !== undefined) return args[flag + 1];
  return env.RATCHETS_WEB_CONFIG ?? join(configDirectory(env, home), "web.tsv");
}

export function cacheDirectory(env: Environment, configured: string | null, home: string = homedir()): string {
  return configured ?? join(env.XDG_CACHE_HOME ?? join(home, ".cache"), "ratchets-web");
}
