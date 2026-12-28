# Doorstop

[Review and policy guide](REVIEW.md) · [Traceability guide](ASSURANCE.md) · [Beads issue tracker](BEADS.md) · [Contributing](CONTRIBUTING.md)

Audit requirement links, compare reviewed baselines and check evidence for a specific build and target.
Run `python -m doorstop.assurance --help` after installing from this checkout.
The [traceability guide](ASSURANCE.md) covers the checks and their limits.

New projects retain issued UIDs and review all custom fields. Follow the [migration guide](IDENTITY.md) and [review workflow](REVIEW.md) for existing projects. See [Isolette](examples/isolette/README.md) for a replay with real Rust test results.

PlantUML source stays local by default. Set `DOORSTOP_PLANTUML_SERVER` before startup only to send diagrams to an approved rendering server.

## Overview

Doorstop is a [requirements management](https://alternativeto.net/software/doorstop/) tool that facilitates the storage of textual requirements alongside source code in version control.

<img align="left" width="100" src="https://raw.githubusercontent.com/doorstop-dev/doorstop/develop/docs/images/logo-black-white.png"/>

When a project leverages this tool, each linkable item (requirement, test case, etc.) is stored as a YAML file in a designated directory. The items in each directory form a document. The relationship between documents forms a tree hierarchy. Doorstop provides mechanisms for modifying this tree, validating item traceability, and publishing documents in several formats.

Doorstop is under active development and we welcome contributions.
The project is licensed as [LGPLv3](https://github.com/doorstop-dev/doorstop/blob/develop/LICENSE.md).
Track work in [Beads](BEADS.md). Keep sensitive details out of public issue trackers.

Additional references:

- Publication: [JSEA Paper](http://www.scirp.org/journal/PaperInformation.aspx?PaperID=44268#.UzYtfWRdXEZ)
- Talks: [GRDevDay](https://speakerdeck.com/jacebrowning/doorstop-requirements-management-using-python-and-version-control), [BarCamp](https://speakerdeck.com/jacebrowning/strip-searched-a-rough-introduction-to-requirements-management)
- Sample: [Generated HTML](https://doorstop-dev.github.io/doorstop/)

# Setup

## Requirements

- Python 3.10+
- A version control system for requirements storage

## Installation

From this checkout, use a virtual environment and install the fork locally.
The package on PyPI follows upstream.

```sh
python -m pip install -e .
python -m doorstop.assurance --help
```

After installation, Doorstop is available on the command-line:

```sh
$ doorstop --help
```

And the package is available under the name 'doorstop':

```sh
$ python
>>> import doorstop
>>> doorstop.__version__
```

# Usage

Switch to an existing version control working directory, or create one:

```sh
$ git init .
```

## Create documents

Create a new parent requirements document:

```sh
$ doorstop create SRD ./reqs/srd
```

Add a few items to that document:

```sh
$ doorstop add SRD
$ doorstop add SRD
$ doorstop add SRD
```

## Link items

Create a child document to link to the parent:

```sh
$ doorstop create HLTC ./tests/hl --parent SRD
$ doorstop add HLTC
```

Link items between documents:

```sh
$ doorstop link HLTC001 SRD002
```

## Publish reports

Run integrity checks on the document tree:

```sh
$ doorstop
```

Publish the documents as HTML:

```sh
$ doorstop publish all ./public
```

## Upstream history

The imported history ends at [doorstop-dev/doorstop commit `4d435cb1e452`](https://github.com/doorstop-dev/doorstop/commit/4d435cb1e4521b1e533bb71c8fb241c3cef05575).
Its equivalent in this repository is `094d89646ea29a90f9cd26a99bb8fef8185e977d555c963908411de44fb683fa`.
This repository uses Git SHA-256, so commit IDs differ from upstream SHA-1 IDs.
Use a recent Git release with SHA-256 support. Verify historical signatures against the original upstream commits.
