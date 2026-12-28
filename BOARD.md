# Review Northstar changes in Doorstop

Use a trusted project checkout and a protected copy of its original, finding-free
[assurance report](ASSURANCE.md). The report identifies the items, evidence,
policy and configuration. A board is a proposal. Only a separate apply operation
changes files. Review stamps and test results cannot be imported from a board.

## Export, edit and preview

1. From the project root, run `python -m doorstop.assurance > original.json`
   with the scope, test document and rules appropriate for your project. Check
   for exit 0 and store an independent copy. Keep sensitive exports private.
2. Import the report into Northstar through Boards. Draw an arrow **from the
   child to its parent**. Leave the relation blank or use `traces to`.
   To propose replacement text, rename a node to its original UID, a space,
   a vertical bar, a space and the entire proposed text. For example,
   `SWR002 | Turn heat on below the lower temperature limit.`
3. Export **Northstar board JSON** to retain node renames. NetworkX export
   retains original imported labels, so it only conveys link edits from the
   canvas. You can also propose longer text by editing just a node's `text`
   field in a separate copy of the portable node-link JSON. Keep all original
   UIDs and metadata.
4. Preview the proposal. Use the original rules file if the export used
   `--rules`. Scope and test document come from the protected report.
   The editor provides the same operation via **View → Preview board changes**.

```sh
python -m doorstop.board original.json proposal.json
```

The JSON response includes each changed UID, old and new text, and parent
IDs to add or remove. Check the full replacement text and the direction of
every link. An empty list means no edits. The preview ID binds the project
path, both inputs, policy and edits. It has no authority as a signature or
approval.

## Apply and review

Keep a recoverable checkpoint and exclude concurrent writers. Pass the exact
preview ID after inspecting the edits. Supply the same rules option as before.

```sh
python -m doorstop.board original.json proposal.json --apply PREVIEW_ID
git diff
```

The command rebuilds the report, checks every proposed item through a separate
serialization and reload, and rechecks the source project before applying.
An invalid input or stale preview stops the operation. Each checked file is
replaced atomically. A detected write failure triggers rollback without
overwriting a later external edit. The batch has no cross-process lock or
crash recovery. Inspect the working tree after interruption. Saving formats
the complete edited file with Doorstop's normal serializer, which can alter
layout and remove YAML comments.

Changed items require review. New links and links pointing at revised text
require a fresh check. Run the same audit again, inspect stale approvals and
test coverage, then review any new baseline independently. No Git commit or
automatic review is performed.

### Boundaries

- A board may edit only active, normative item text and ordinary directed
  links. Existing link attributes, approval history, test records, file paths,
  IDs, graph metadata, hashes and evidence remain protected. Remove authored
  link metadata in Doorstop before proposing deletion of such a link.
- Reject duplicate or unknown IDs, cycles, loss of a required last parent, and
  changes that remove a required scoped test path. An extra link is an authored
  claim and still needs human verification.
- Native board version 1 uses external IDs. Positions, nesting, routing and
  board-only observations stay local. Use the portable format for text that
  exceeds the native label length.

## Reproduce the exchange

After generating the [manual Isolette case](examples/isolette/README.md),
run the following with Node 24.2+, Python and a trusted local Northstar build.

```sh
node examples/isolette/board_smoke.mjs /path/to/Northstar /path/to/manual
```

It uses a temporary project, executes a real board rename and link addition,
saves and reopens the board, verifies the two export formats, then applies
and checks the expected audit findings. The added test link is a deliberate
review challenge. The original project stays unchanged.
