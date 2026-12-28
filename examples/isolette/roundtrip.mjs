// SPDX-License-Identifier: LGPL-3.0-only
// Run with Node 24.2+ and a trusted local checkout of Northstar.
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

if (process.argv.length !== 4) {
  throw new Error("Usage: node roundtrip.mjs NORTHSTAR_CHECKOUT REPORT.json");
}
const [checkout, report] = process.argv.slice(2).map(arg => resolve(arg));
const moduleUrl = name => pathToFileURL(join(checkout, "dist", name)).href;
const { decodeGraphImport, encodeNetworkX } = await import(moduleUrl("graph-import.mjs"));
const { encodeBoard, decodeBoard } = await import(moduleUrl("board-store.mjs"));

function checked(result) {
  if (!result.ok) throw new Error(`${result.code}: ${result.message}`);
  return result;
}

// Only node and link order are incidental. Preserve all nested attributes,
// including reference locations, named evidence and their exact scope.
function canonical(graph) {
  const by = key => (a, b) => key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0;
  return {
    ...graph,
    nodes: graph.nodes.toSorted(by(node => node.id)),
    edges: graph.edges.toSorted(by(edge => JSON.stringify([edge.source, edge.target]))),
  };
}

const source = await readFile(report, "utf8");
const original = JSON.parse(source);
assert.equal(original.directed, true);
assert.equal(original.multigraph, false);
assert.ok(original.edges.length, "The deletion control needs at least one link.");

const imported = checked(decodeGraphImport(source)).board;
const saved = checked(encodeBoard(imported)).text;
const reopened = checked(decodeBoard(saved)).board;
const exported = checked(encodeNetworkX(reopened)).text;
assert.deepEqual(canonical(JSON.parse(exported)), canonical(original));

// Delete one authored link on the reopened board, then verify that this is
// the only change visible in the second portable export.
const { nodes, edges } = reopened.graph;
const ids = new Map(nodes.map(node => [node.id, node.externalId]));
const { from, to } = edges.pop();
const child = ids.get(from);
const parent = ids.get(to);
const remaining = original.edges.filter(e => e.source !== child || e.target !== parent);
assert.equal(remaining.length, original.edges.length - 1);
const edited = checked(encodeNetworkX(reopened)).text;
assert.deepEqual(canonical(JSON.parse(edited)), canonical({ ...original, edges: remaining }));

const output = name => join(dirname(report), name);
const intact = output("northstar.json");
const deleted = output("deleted-edge.json");
assert.ok(![intact, deleted].includes(report), "Use a distinct input filename.");
await writeFile(intact, exported);
await writeFile(deleted, edited);
console.log(`Preserved ${nodes.length} items, ${original.edges.length} links and all attributes in northstar.json.`);
console.log(`Removed only ${child} -> ${parent} in deleted-edge.json.`);
