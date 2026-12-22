import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";

/**
 * Resolves Dost's state directory respecting DOST_HOME > OPENCLAW_HOME > ~/.dost.
 */
export function getDostHome(env = process.env) {
  return env.DOST_HOME ?? env.OPENCLAW_HOME ?? path.join(os.homedir(), ".dost");
}

function getMountsFile(env = process.env) {
  return path.join(getDostHome(env), "mounts.json");
}

function readMounts(env = process.env) {
  const file = getMountsFile(env);
  if (!fs.existsSync(file)) return [];
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

function writeMounts(mounts, env = process.env) {
  const dir = getDostHome(env);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(getMountsFile(env), JSON.stringify(mounts, null, 2) + "\n", "utf8");
}

/**
 * Ensures targetPath stays strictly inside rootPath (blocks ../ traversal AND symlink escapes).
 */
export function assertWithinMount(rootPath, targetPath) {
  const realRoot = fs.realpathSync(rootPath);
  const resolved = path.resolve(realRoot, targetPath);
  const rel = path.relative(realRoot, resolved);
  if (rel.startsWith("..") || path.isAbsolute(rel)) {
    throw new Error(`Path traversal blocked: '${targetPath}' escapes mount '${realRoot}'`);
  }

  // Walk upward until we find an existing path to resolve any symlink segments.
  let probe = resolved;
  const missingParts = [];
  while (!fs.existsSync(probe)) {
    const parent = path.dirname(probe);
    if (parent === probe) break;
    missingParts.unshift(path.basename(probe));
    probe = parent;
  }
  const realProbe = fs.existsSync(probe) ? fs.realpathSync(probe) : probe;
  const canonical = path.resolve(realProbe, ...missingParts);
  const realRel = path.relative(realRoot, canonical);
  if (realRel.startsWith("..") || path.isAbsolute(realRel)) {
    throw new Error(`Symlink escape blocked: '${targetPath}' resolves outside mount '${realRoot}'`);
  }
  return canonical;
}

function globToRegExp(pattern) {
  const normalized = pattern.replace(/\\/g, "/");
  let re = "^";
  for (let i = 0; i < normalized.length; i++) {
    const ch = normalized[i];
    if (ch === "*") {
      if (normalized[i + 1] === "*") {
        re += normalized[i + 2] === "/" ? "(?:.*/)?" : ".*";
        i += normalized[i + 2] === "/" ? 2 : 1;
      } else {
        re += "[^/]*";
      }
    } else if (ch === "?") {
      re += "[^/]";
    } else if (".+^${}()|[]\\".includes(ch)) {
      re += `\\${ch}`;
    } else {
      re += ch;
    }
  }
  return new RegExp(re + "$");
}

/**
 * Verifies targetPath is both inside the mount and matches at least one readWriteGlobs pattern.
 */
export function assertWriteAllowed(mount, targetPath) {
  const canonical = assertWithinMount(mount.rootPath, targetPath);
  const realRoot = fs.realpathSync(mount.rootPath);
  const rel = path.relative(realRoot, canonical).replace(/\\/g, "/");
  const globs = Array.isArray(mount.readWriteGlobs) && mount.readWriteGlobs.length > 0
    ? mount.readWriteGlobs
    : ["**/*"];
  const allowed = globs.some((g) => globToRegExp(g).test(rel));
  if (!allowed) {
    throw new Error(`Write blocked: '${rel}' is outside allowed readWriteGlobs (${globs.join(", ")})`);
  }
  return canonical;
}

function isGitRepo(dir) {
  try {
    execFileSync("git", ["-C", dir, "rev-parse", "--is-inside-work-tree"], {
      stdio: "ignore",
    });
    return true;
  } catch {
    return false;
  }
}

const DEFAULT_IGNORED_DIRS = new Set([".git", "node_modules", "__pycache__", ".venv"]);

function walkWorkingTree(rootDir, currentDir = rootDir, out = [], ignoredDirs = DEFAULT_IGNORED_DIRS) {
  for (const entry of fs.readdirSync(currentDir, { withFileTypes: true })) {
    if (ignoredDirs.has(entry.name)) continue;
    const full = path.join(currentDir, entry.name);
    const rel = path.relative(rootDir, full);
    if (entry.isDirectory()) {
      walkWorkingTree(rootDir, full, out, ignoredDirs);
    } else if (entry.isFile()) {
      out.push(rel);
    }
  }
  return out;
}

function removeEmptyDirs(rootDir, currentDir = rootDir, ignoredDirs = DEFAULT_IGNORED_DIRS) {
  for (const entry of fs.readdirSync(currentDir, { withFileTypes: true })) {
    if (!entry.isDirectory() || ignoredDirs.has(entry.name)) continue;
    const full = path.join(currentDir, entry.name);
    removeEmptyDirs(rootDir, full, ignoredDirs);
    if (fs.readdirSync(full).length === 0) {
      fs.rmdirSync(full);
    }
  }
}

/**
 * Captures a byte-for-byte snapshot inside .git/dost-snapshots/<snapshotId>
 * without modifying git index, branches, or commit history.
 */
export function createSnapshot(repoRoot) {
  const realRoot = fs.realpathSync(repoRoot);
  const snapshotId = `snap_${Date.now()}_${randomBytes(3).toString("hex")}`;
  const snapDir = path.join(realRoot, ".git", "dost-snapshots", snapshotId);
  const filesDir = path.join(snapDir, "files");
  fs.mkdirSync(filesDir, { recursive: true });

  const relFiles = walkWorkingTree(realRoot).sort();
  for (const rel of relFiles) {
    const src = path.join(realRoot, rel);
    const dst = path.join(filesDir, rel);
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.copyFileSync(src, dst);
  }

  fs.writeFileSync(
    path.join(snapDir, "manifest.json"),
    JSON.stringify({ snapshotId, createdAt: new Date().toISOString(), files: relFiles }, null, 2) + "\n",
    "utf8"
  );

  return snapshotId;
}

/**
 * Registers a local git repository as a scoped Workspace Mount and takes an initial snapshot.
 */
export function attachRepo(repoPath, options = {}) {
  const realRoot = fs.realpathSync(repoPath);
  if (!isGitRepo(realRoot)) {
    throw new Error(`Refusing to attach '${realRoot}': not a git repository.`);
  }

  const mountId = `mnt_${randomBytes(4).toString("hex")}`;
  const readWriteGlobs = options.rwGlobs ?? ["**/*"];
  const snapshotId = createSnapshot(realRoot);

  const record = {
    mountId,
    rootPath: realRoot,
    readWriteGlobs,
    latestSnapshotId: snapshotId,
    attachedAt: new Date().toISOString(),
  };

  const mounts = readMounts(options.env);
  mounts.push(record);
  writeMounts(mounts, options.env);
  return record;
}

/**
 * Restores an attached repository byte-for-byte to its latest (or specified) snapshot:
 * restores modified & deleted files and removes any newly created files & empty dirs outside .git.
 */
export function undoMount(mountId, options = {}) {
  const mounts = readMounts(options.env);
  const mount = mounts.find((m) => m.mountId === mountId);
  if (!mount) {
    throw new Error(`Mount '${mountId}' not found.`);
  }

  const snapId = options.snapshotId ?? mount.latestSnapshotId;
  const snapDir = path.join(mount.rootPath, ".git", "dost-snapshots", snapId);
  const manifestPath = path.join(snapDir, "manifest.json");
  if (!fs.existsSync(manifestPath)) {
    throw new Error(`Snapshot '${snapId}' missing for mount '${mountId}'.`);
  }

  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  const expectedSet = new Set(manifest.files);

  // 1. Delete files created after the snapshot
  const currentFiles = walkWorkingTree(mount.rootPath);
  for (const rel of currentFiles) {
    if (!expectedSet.has(rel)) {
      fs.rmSync(assertWithinMount(mount.rootPath, rel), { force: true });
    }
  }

  // 2. Restore all snapshot files byte-for-byte
  for (const rel of manifest.files) {
    const src = path.join(snapDir, "files", rel);
    const dst = assertWithinMount(mount.rootPath, rel);
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.copyFileSync(src, dst);
  }

  // 3. Remove newly created empty directories
  removeEmptyDirs(mount.rootPath);

  return {
    mountId,
    restoredSnapshotId: snapId,
    fileCount: manifest.files.length,
  };
}

export function listMounts(env = process.env) {
  return readMounts(env);
}

export function detachMount(mountId, env = process.env) {
  const mounts = readMounts(env);
  const remaining = mounts.filter((m) => m.mountId !== mountId);
  writeMounts(remaining, env);
  return { removed: mounts.length - remaining.length, mountId };
}
