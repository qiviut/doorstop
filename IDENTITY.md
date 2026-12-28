# Item identity and document outlines

## Keep IDs after deletion

When `doorstop create` creates a new root document, it also creates
`.doorstop-ids.json` in the project root. Commit that file and the document
configuration with your items. Each issued ID stays in the ledger, including
a named ID or an ID explicitly supplied during import. Deleting the highest
numbered item does not make that number available again. An inactive item
keeps its ID. Deleting the entire document leaves the project ledger in place.

The ledger separates live and retired IDs. Numeric aliases such as `req1`
and `REQ001` refer to one identity. Importing a record with an existing live
ID updates that item in place and preserves its path. A bulk import processes
one row at a time, so earlier rows can be saved before a later row fails.
Use a clean working copy and inspect the diff.

## Adopt an existing project

Legacy projects retain their numbering behavior until migration. From the
project root in a complete Git clone, fetch the histories you need, stop any
concurrent edits and run the following.

```sh
python -m doorstop.identities init --from-git
python -m doorstop.identities check
git diff HEAD
```

Migration records every existing UID, including inactive items. It scans the
names of YAML and Markdown files reachable from local Git refs for IDs matching
current document prefixes and reserves historical IDs no longer present.
The scan cannot recover discarded commits, removed prefixes or IDs that were
never committed. A matching non-item filename may conservatively reserve an ID.
Review the resulting ledger before adoption. For a project with no Git history,
`python -m doorstop.identities init` records only the current inventory.

Migration inserts `uid_registry: true` under `extensions` in the root
`.doorstop.yml`. It preserves other settings, comments and include directives.
If `extensions` itself is an include, move those extension entries into a local
mapping first, verify its values and rerun migration. The command refuses to
reset an existing ledger. A missing ledger in a marked project is an error.
Restore the original from version control.

Validation and scoped audits flag missing, unregistered and revived items.
The graph baseline also includes the ledger digest. A short-lived
`.doorstop-ids.json.lock` serializes reservations within one working copy.
Each ledger update is written before the item change. If interrupted, inspect
the ledger and worktree together, resolve the interrupted operation and check
again. Remove a leftover lock only after confirming no writer is running.
When merging independent branches, reconcile competing assignments and retain
every retired identity. Use a shared number server or coordinated allocations
if multiple branches create items concurrently.

## Reorder a complete document

The outline command provides a list-based alternative to editing individual
levels. It leaves the existing `doorstop reorder` workflow available. Export a
list outside the document directory, then move the UIDs into the desired order.

```sh
python -m doorstop.outline REQ > order.yml
```

A flat list gives sibling levels. A nested list specifies subsections.

```yaml
- REQ001:
  - REQ003
  - REQ002
- REQ004
```

Use the complete set of exact UIDs, including inactive items, once each. The
preview rejects incomplete or ambiguous outlines before attempting any writes.
Inspect the proposed level changes and pass the returned `preview_id` to apply
that exact plan.

```sh
python -m doorstop.outline REQ order.yml
python -m doorstop.outline REQ order.yml --apply PREVIEW_ID
```

The writer retains heading flags, normative status and other item attributes.
It reloads each draft and checks that the only changed field is the level.
Changed source bytes invalidate a prior preview. Each file replacement is
atomic. The batch attempts a rollback on failure, but a process interruption
can still require manual recovery. Keep other writers stopped during the
operation. Review and stage the resulting diff and rerun your normal checks.
