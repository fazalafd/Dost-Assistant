export interface DostPluginManifest {
  id: string;
  name: string;
  version: string;
  entry: string;
  permissions: string[];
  source: "dost" | "clawhub-legacy";
}

/**
 * Translates OPENCLAW_* env variables to DOST_* without breaking ClawHub plugins.
 * Explicit DOST_* values always take precedence over OPENCLAW_* fallbacks.
 */
function getDefaultEnv(): Record<string, string | undefined> {
  return (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env ?? {};
}

export function resolveEnv(
  keySuffix: string,
  env: Record<string, string | undefined> = getDefaultEnv()
): string | undefined {
  const dostKey = `DOST_${keySuffix}`;
  const legacyKey = `OPENCLAW_${keySuffix}`;
  return env[dostKey] ?? env[legacyKey];
}

/**
 * Normalizes either a native dost.plugin.json or legacy openclaw.plugin.json manifest.
 */
export function normalizePluginManifest(
  raw: Record<string, unknown>,
  filename: string
): DostPluginManifest {
  const isLegacy = filename.endsWith("openclaw.plugin.json");
  const id = String(raw.id ?? raw.name ?? "").trim();
  const name = String(raw.name ?? id).trim();
  const version = String(raw.version ?? "0.0.0").trim();
  const entry = String(raw.entry ?? raw.main ?? "index.js").trim();
  const permissions = Array.isArray(raw.permissions) ? raw.permissions.map(String) : [];

  if (!id) {
    throw new Error(`Invalid plugin manifest (${filename}): missing id/name`);
  }

  return {
    id,
    name,
    version,
    entry,
    permissions,
    source: isLegacy ? "clawhub-legacy" : "dost",
  };
}
