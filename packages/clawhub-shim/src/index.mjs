/**
 * Translates legacy OPENCLAW_* environment variables to DOST_*.
 * Explicit DOST_* variables always take precedence.
 */
export function resolveEnv(keySuffix, env = process.env) {
  return env[`DOST_${keySuffix}`] ?? env[`OPENCLAW_${keySuffix}`];
}

/**
 * Normalizes native dost.plugin.json and legacy openclaw.plugin.json manifests
 * so all 700+ ClawHub plugins load unmodified under Dost.
 */
export function normalizePluginManifest(raw, filename) {
  const isLegacy = filename.endsWith("openclaw.plugin.json");
  const id = String(raw?.id ?? raw?.name ?? "").trim();
  const name = String(raw?.name ?? id).trim();
  const version = String(raw?.version ?? "0.0.0").trim();
  const entry = String(raw?.entry ?? raw?.main ?? "index.js").trim();
  const permissions = Array.isArray(raw?.permissions) ? raw.permissions.map(String) : [];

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
