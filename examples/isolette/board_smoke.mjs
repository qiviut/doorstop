// SPDX-License-Identifier: LGPL-3.0-only
// Run with Node 24.2+, the paired Doorstop installed and a trusted Northstar checkout.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { cp, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

if (process.argv.length !== 4) {
  throw new Error("Usage: node board_smoke.mjs NORTHSTAR_CHECKOUT MANUAL_PROJECT");
}
const [checkout, source] = process.argv.slice(2).map(path => resolve(path));
const moduleUrl = name => pathToFileURL(join(checkout, "dist", name)).href;
const { decodeGraphImport, encodeNetworkX } = await import(moduleUrl("graph-import.mjs"));
const { createGraphCore } = await import(moduleUrl("graph-core.mjs"));
const { encodeBoard, decodeBoard } = await import(moduleUrl("board-store.mjs"));
const tmp = await mkdtemp(join(tmpdir(), "isolette-board-"));
const root = join(tmp, "copy");

function checked(result) {
  if (!result.ok) throw new Error(result.message ?? result.error?.message);
  return result;
}

function python(expectedStatus, module, ...args) {
  const result = spawnSync(process.env.PYTHON || "python", ["-m", module, ...args], {
    cwd: root, encoding: "utf8",
  });
  assert.equal(result.status, expectedStatus, result.stderr || result.error?.message);
  return JSON.parse(result.stdout);
}

try {
  await cp(source, root, { recursive: true, filter: path => !path.endsWith(".git") });
  const text = await readFile(join(root, "report.json"), "utf8");
  const original = JSON.parse(text);
  assert.ok(original.graph.scope.endsWith("/manual"));
  const board = checked(decodeGraphImport(text)).board;
  const id = uid => board.graph.nodes.find(n => n.externalId === uid).id;
  const core = createGraphCore(board.graph);
  const replacement = "Turn heat on strictly below the lower limit during normal operation.";
  checked(core.execute([
    { type: "rename_node", id: id("SWR002"), label: "SWR002 | " + replacement },
    { type: "connect", from: id("TST002"), to: id("SWR004"), label: "traces to" },
  ]));
  const { nodes, edges, parents, positions } = core.getState();
  const saved = checked(encodeBoard({
    ...board, graph: { ...board.graph, nodes, edges, parents, positions },
  })).text;
  const reopened = checked(decodeBoard(saved)).board;
  const portable = checked(encodeNetworkX(reopened)).text;
  await writeFile(join(root, "native.json"), saved);
  await writeFile(join(root, "portable.json"), portable);

  const exchange = (...args) => python(0, "doorstop.board", "report.json", ...args);
  const audit = status => python(status, "doorstop.assurance",
    "--scope", original.graph.scope, "--test-document", "TST");
  const preview = exchange("native.json");
  assert.equal(preview.applied, false);
  assert.deepEqual(preview.changes.map(change => change.uid), ["SWR002", "TST002"]);
  assert.equal(preview.changes[0].text.after, replacement);
  assert.deepEqual(preview.changes[1].added, ["SWR004"]);
  // The portable export retains the original imported label, so only the link changes.
  assert.deepEqual(exchange("portable.json").changes, [preview.changes[1]]);
  assert.deepEqual(audit(0), original);

  assert.equal(exchange("native.json", "--apply", preview.preview_id).applied, true);
  const after = audit(1);
  assert.deepEqual(after.graph.findings, [
    "REQ002: no passing test trace", "SWR002: no passing test trace", "SWR002: unreviewed",
    "TST002: suspect parent SWR002", "TST002: suspect parent SWR004", "TST002: unreviewed",
    "TST003: suspect parent SWR002", "TST004: suspect parent SWR002",
  ]);
  assert.deepEqual(after.nodes.map(node => node.artifact), original.nodes.map(node => node.artifact));
  console.log("Verified both previews, the selected text and link edits, stale stamps and intact evidence.");
} finally {
  await rm(tmp, { recursive: true, force: true });
}
