# Publish review material

## Identify the source revision

Use this fork's `doorstop` executable in a Git checkout. Choose a dedicated
output directory outside the project so generated files do not affect the
next Git status check. The existing publisher replaces template and asset
directories in its output location.

```sh
doorstop publish all ../review-web --html --git-hash
doorstop publish all ../review-md --markdown --index --git-hash
doorstop publish all ../review-tex --latex --git-hash
doorstop publish REQ --text --git-hash > ../requirements.txt
```

The flag records the full Git HEAD in the documents, generated index and
traceability files where applicable. It adds a Git revision column to the
CSV matrix. LaTeX prints the revision in the document body. Custom HTML
templates must render the body. The default output stays unchanged without
the flag.

Doorstop checks Git status once before creating output and labels uncommitted
changes, including untracked files. The flag requires an existing commit.
Git status omits ignored files. Before relying on a release, verify that all
inputs are versioned and use a clean checkout with no concurrent edits.
Store the reviewed graph and evidence separately as described in
[the audit guide](ASSURANCE.md).

## Quote parent requirements

Choose individual links in the consumer item's YAML. Keep the normal
`links` entry and its parent stamp. For example, a test with links to
`SWR001` and `SWR002` can quote only the first one.

```yaml
link_attributes:
  SWR001:
    role: verifies
    include_text: true
  SWR002:
    role: verifies
```

Review the updated consumer and inspect the source and link stamps before
publishing. The following command quotes the selected parent text, including
its UID, in a Markdown document.

```sh
doorstop publish TST ../review-md/tests.md --include-linked-text --git-hash
```

The option works with all four publication formats. It copies the parent's
text into the output as a literal quotation and leaves every source item
unchanged. Only direct links are expanded. Markdown uses an escaped HTML
block, so the viewer must support inline HTML. The publisher checks all
selected links before opening output files. Missing or inactive parents,
empty source text, suspect links and malformed metadata stop publication.
Review the cause before accepting a change to a parent.

## Publish a change report

Use full commit IDs for the earlier and later versions. This example resolves
two commits before calling the report generator.

```sh
base=$(git rev-parse HEAD^)
head=$(git rev-parse HEAD)
python -m doorstop.publish_diff "$base" "$head" ../review-changes.html
```

The standalone report lists changed repository paths with Git's detected
renames, additions and deletions, then displays an escaped patch. It accepts
full commit object IDs in the repository's hash format, rejects symbolic
names, abbreviated revisions and non-commit objects, and reads both snapshots
without changing the checkout. Uncommitted edits are excluded. Binary changes
are identified by Git. A report may contain sensitive file contents from
any directory in the repository. Check its audience before sharing.

## Check the review copy

Without a configured PlantUML server, HTML shows diagrams as literal source.
Offline publication keeps subsequent headings and code samples separate from
the diagram. If you configure a server, choose one approved to receive the
project's diagram content.

When publishing the whole tree, compare the HTML export's traceability CSV
with the LaTeX matrix. The LaTeX table uses the document prefixes as headers,
including on continued pages, and retains all paths. The CSV has a separate
revision column when requested. LaTeX prints the revision before the table.
Inspect the generated documents, included assets and supported rendering
tools before distributing a PDF.
