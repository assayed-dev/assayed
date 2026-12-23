// The type check. The TypeScript compiler, with no output files, checks the
// JSDoc-annotated JavaScript against the hand-written declarations (its parameter and return
// types name the declared types) and a typed usage file against those declarations. Each planted
// mismatch must fail it, or the check proves nothing. TypeScript is a development dependency only.

import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const HERE = dirname(fileURLToPath(import.meta.url));
// The compiler npm installs for the development dependency (TypeScript 7 does not export its bin path).
const TSC = join(HERE, "node_modules", ".bin", "tsc");
const CHECKED = ["tsconfig.json", "capabilities.js", "capabilities.d.ts", "index.js", "index.d.ts", "types-usage.ts"];

async function tsc(dir) {
  try {
    await promisify(execFile)(TSC, ["-p", join(dir, "tsconfig.json")]);
    return { code: 0, output: "" };
  } catch (error) {
    return { code: error.code, output: `${error.stdout ?? ""}${error.stderr ?? ""}` };
  }
}

async function plantedRun(file, from, to) {
  const dir = mkdtempSync(join(tmpdir(), "assayed-typecheck-"));
  try {
    for (const name of CHECKED) cpSync(join(HERE, name), join(dir, name));
    const text = readFileSync(join(dir, file), "utf-8");
    assert.ok(text.includes(from), `the plant needs ${JSON.stringify(from)} in ${file}`);
    writeFileSync(join(dir, file), text.replace(from, to));
    return await tsc(dir);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

test("the JavaScript and its declarations type-check, and so does a typed use of them", async () => {
  const { code, output } = await tsc(HERE);
  assert.equal(code, 0, output);
});

test("a declared field the code does not return fails the check", async () => {
  const { code, output } = await plantedRun(
    "capabilities.d.ts",
    '  readonly kind: "rail_list";\n',
    '  readonly kind: "rail_list";\n  readonly planted: string;\n',
  );
  assert.notEqual(code, 0);
  assert.match(output, /capabilities\.js.*planted/);
});

test("a call with a wrong type in the typed use fails the check", async () => {
  const { code, output } = await plantedRun("types-usage.ts", 'getRailCapabilities(reader, ids[0] ?? "")', "getRailCapabilities(reader, 42)");
  assert.notEqual(code, 0);
  assert.match(output, /types-usage\.ts.*number/);
});
