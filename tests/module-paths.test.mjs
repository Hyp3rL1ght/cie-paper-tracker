import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { join, posix, relative, sep } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

test("frontend paths and extensionless module names are unique on case-insensitive filesystems", () => {
  const root = fileURLToPath(new URL("../src/", import.meta.url));
  const paths = new Map();
  const modules = new Map();

  function register(names, name, path) {
    const key = name.normalize("NFC").toLowerCase();
    const existing = names.get(key);
    assert.ok(!existing || existing === path, `Ambiguous path "${name}": ${existing} and ${path}`);
    names.set(key, path);
  }

  for (const entry of readdirSync(root, { recursive: true, withFileTypes: true })) {
    const path = relative(root, join(entry.parentPath, entry.name)).split(sep).join("/");
    register(paths, path, path);
    if (!entry.isFile()) continue;

    const module = path.replace(/(?:\.d)?\.(?:[cm]?[jt]s|[jt]sx|json)$/i, "");
    if (module === path) continue;
    register(modules, module, path);
    if (posix.basename(module).toLowerCase() === "index") {
      register(modules, posix.dirname(module), path);
    }
  }
});
