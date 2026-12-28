"""Build a disposable Doorstop trace from a pinned Loonwerks project and Rust run."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

import doorstop
from doorstop import settings
from doorstop.assurance import digest
from doorstop.core.identities import initialize

PIN = "aa5e1c42f08e11df31e398937fa1d72150013f21"
HERE = Path(__file__).resolve().parent
MODEL = "isolette/sysml/Regulate.sysml"
CRATES = "isolette/hamr/microkit/crates"
CRATE = f"{CRATES}/thermostat_rt_mhs_mhs"
APP = f"{CRATE}/src/component/thermostat_rt_mhs_mhs_app.rs"
LOCK = f"{CRATE}/Cargo.lock"
LOG = "evidence/libtest.log"
RUN = "evidence/run.json"

# Model keyword, behavior, executable anchor. REQ_MHS_1 occurs in two phases.
CLAUSES = [
    (
        "guarantee REQ_MHS_1",
        "Initialize heat control to off.",
        "let currentCmd = On_Off::Off",
    ),
    (
        "case REQ_MHS_2",
        "In NORMAL mode below the lower limit, turn heat on.",
        "currentTemp.degrees < lower.degrees",
    ),
    (
        "case REQ_MHS_3",
        "In NORMAL mode above the upper limit, turn heat off.",
        "currentTemp.degrees > upper.degrees",
    ),
    (
        "case REQ_MHS_4",
        "In NORMAL mode within the inclusive limits, retain the last command.",
        "let mut currentCmd: On_Off = self.lastCmd",
    ),
    (
        "case REQ_MHS_5",
        "In FAILED mode turn heat off.",
        "Regulator_Mode::Failed_Regulator_Mode =>",
    ),
]
# Local rationale for selecting each case. These are fixture annotations.
RATIONALES = [
    "Start from a defined command before the first temperature sample.",
    "Request heat when the valid reading is below the configured lower limit.",
    "Stop heating when the valid reading exceeds the configured upper limit.",
    "Avoid toggling the heater while the reading remains within the deadband.",
    "Avoid continuing a heat request after the regulator reports failure.",
    "Override a previous on command when the regulator re-enters INIT.",
]
GUMBOX = "manual_GUMBOX_unit_tests"
MANUAL = [
    (1, GUMBOX, "test_initialization_REQ_MHS_1"),
    (2, "manual_unit_tests", "test_compute_REQ_MHS_2"),
    (2, GUMBOX, "test_compute_REQ_MHS_2"),
    (2, GUMBOX, "test_compute_REQ_MHS_2_alt"),
    (3, GUMBOX, "test_compute_REQ_MHS_3"),
    (4, GUMBOX, "test_compute_REQ_MHS_4"),
    (5, GUMBOX, "test_compute_REQ_MHS_5"),
]


def extract(source, root, seed_error):
    """Copy only Git blobs at PIN. Never run tests in the original checkout."""

    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args])

    names = (
        git(
            "ls-tree",
            "-r",
            "--name-only",
            PIN,
            "--",
            "LICENSE",
            MODEL,
            CRATE,
            f"{CRATES}/data",
            f"{CRATES}/GUMBO_Library",
        )
        .decode()
        .splitlines()
    )
    for name in names:
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(git("show", f"{PIN}:{name}"))
    if seed_error:
        app = root / APP
        data = app.read_bytes()
        target = b"currentCmd = On_Off::Onn;"
        if data.count(target) != 1:
            raise ValueError("expected a unique low-temperature command")
        app.write_bytes(data.replace(target, b"currentCmd = On_Off::Off;"))
    shutil.copyfile(HERE / "Cargo.lock", root / LOCK)
    return names + [LOCK]


def native_tests():
    """Preserve both module names when two cases have the same short name."""
    return [
        (parent, f"{CRATE}/src/test/{module}.rs", f"test::{module}::{module}::{name}")
        for parent, module, name in MANUAL
    ]


EXTRA = f"{CRATE}/src/trace_cases.rs"
EXTRA_TESTS = [
    (6 if name == "init_compute_after_on" else 4, EXTRA, f"trace_cases::{name}")
    for name in (
        "init_compute_after_on",
        "lower_keeps_off",
        "lower_keeps_on",
        "upper_keeps_off",
        "upper_keeps_on",
        "equal_limits_keep_off",
        "equal_limits_keep_on",
        "interior_keeps_off",
    )
]


def supplement(root, cases, clauses, names):
    """Test both endpoints and the distinct INIT compute case in a copied crate."""
    clauses.append(
        (
            "case REQ_MHS_1",
            "In INIT mode command heat off during computation.",
            "Regulator_Mode::Init_Regulator_Mode =>",
        )
    )
    shutil.copyfile(HERE / "trace_cases.rs", root / EXTRA)
    names.append(EXTRA)
    with (root / CRATE / "src/lib.rs").open("ab") as lib:
        lib.write(b"\n#[cfg(test)]\nmod trace_cases;\n")
    cases.extend(EXTRA_TESTS)


def results(output, cases):
    """Bind the complete libtest selection to explicit IDs, never by substring."""
    rows = re.findall(r"^test (\S+) \.\.\. (\S+)$", output, re.MULTILINE)
    if sorted(name for name, _ in rows) != sorted(case[2] for case in cases):
        raise ValueError("unexpected, missing or duplicate libtest result")
    observed = dict(rows)
    return [
        {
            "item": f"TST{i:03}",
            "name": name,
            "status": "passed" if observed[name] == "ok" else observed[name],
        }
        for i, (_, _, name) in enumerate(cases, 1)
    ]


def measure(root, names, cases, variant):
    """Run the original manual suite serially because the test API shares state."""
    command = [
        "cargo",
        "test",
        "--locked",
        "--lib",
        "manual_",
        "--",
        "--test-threads=1",
    ]
    if variant == "supplemented":
        command = [
            "cargo",
            "test",
            "--locked",
            "--lib",
            "--",
            "--test-threads=1",
            "manual_",
            "trace_cases::",
        ]
    rustc = subprocess.check_output(["rustc", "-vV"], text=True)
    host = next(line[6:] for line in rustc.splitlines() if line.startswith("host: "))
    version = rustc.split()[1]
    scope = f"isolette/{PIN}/{host}/rust-{version}/{variant}"
    inputs = {name: digest(root / name) for name in names}
    (root / "evidence").mkdir()
    with tempfile.TemporaryDirectory() as target:
        env = {**os.environ, "RUSTC_BOOTSTRAP": "1", "CARGO_BUILD_TARGET": host}
        env.setdefault("CARGO_TARGET_DIR", target)
        run = subprocess.run(
            command, cwd=root / CRATE, env=env, stdout=subprocess.PIPE, check=False
        )
    (root / LOG).write_bytes(run.stdout)
    if any(digest(root / name) != value for name, value in inputs.items()):
        raise ValueError("the test run changed an input")
    receipt = {
        "scope": scope,
        "source_revision": PIN,
        "variant": variant,
        "rustc": rustc.splitlines(),
        "cargo": subprocess.check_output(["cargo", "-V"], text=True).strip(),
        "command": command,
        "environment": {"RUSTC_BOOTSTRAP": "1", "CARGO_BUILD_TARGET": host},
        "exit_code": run.returncode,
        "inputs": inputs,
        "log": {"path": LOG, "sha256": digest(root / LOG)},
        "tests": results(run.stdout.decode(), cases),
    }
    (root / RUN).write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return scope


def documents(root, scope, cases, clauses):
    """Generate stamped test fixtures. The stamps are not human approvals."""
    settings.ADDREMOVE_FILES = False
    order = []
    for prefix, parent in [("REQ", None), ("SWR", "REQ"), ("TST", "SWR")]:
        directory = root / prefix
        directory.mkdir()
        config = {
            "settings": {"prefix": prefix, "sep": "", "digits": 3},
            "attributes": {"reviewed": ["assurance", "header"]},
            "extensions": {"item_sha_required": True, "review_all": True},
        }
        if parent:
            config["settings"]["parent"] = parent
        (directory / ".doorstop.yml").write_text(
            yaml.safe_dump(config), encoding="utf-8"
        )

    def add(uid, text, refs, link=None, test=None):
        path = RUN if test else refs[0][0]
        record = {"path": path, "sha256": digest(root / path), "scope": scope}
        if test:
            record["test"] = test
        data = {
            "level": int(uid[3:]),
            "text": text,
            "header": refs[0][1],
            "links": [link] if link else [],
            "assurance": record,
            "references": [
                {"path": name, "type": "file", "keyword": keyword}
                for name, keyword in refs
            ],
        }
        if link:
            data["link_attributes"] = {
                link: {
                    "role": "verifies" if test else "implements",
                    "include_text": bool(test),
                    "enabled_by": scope,
                }
            }
        rationale = RATIONALES[int((link or uid)[3:]) - 1]
        data["rationale"] = (
            "Exercise this controller decision. " if test else ""
        ) + rationale
        (root / uid[:3] / f"{uid}.yml").write_text(
            yaml.safe_dump(data), encoding="utf-8"
        )
        order.append(uid)

    for i, (clause, behavior, anchor) in enumerate(clauses, 1):
        add(f"REQ{i:03}", f"{clause} — {behavior}", [(MODEL, clause)])
        add(
            f"SWR{i:03}",
            f"Implement {clause} in the Rust controller. {behavior} Store the output in lastCmd.",
            [(APP, clause), (APP, anchor)],
            f"REQ{i:03}",
        )
    for i, (parent, source, name) in enumerate(cases, 1):
        short = name.split("::")[-1]
        add(
            f"TST{i:03}",
            f"Run {name} and check the output and stored command.",
            [(source, f"fn {short}")],
            f"SWR{parent:03}",
            name,
        )
    tree = doorstop.build(root=str(root))
    initialize(tree)
    for uid in order:
        item = tree.find_item(uid)
        item.auto = False
        item.clear()
        item.review()
        item.save()


def main():
    """Create a fresh project, run native validation and emit a scoped report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="local INSPECTA-models Git clone")
    parser.add_argument(
        "output", type=Path, help="new directory, outside any Doorstop project"
    )
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument(
        "--supplement",
        action="store_true",
        help="also build the local host test overlay",
    )
    variants.add_argument(
        "--seed-error",
        action="store_true",
        help="mutate the copied lower-limit command",
    )
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True)
    names = extract(args.source.resolve(), root, args.seed_error)
    cases = native_tests()
    clauses = CLAUSES.copy()
    variant = "manual-mutant" if args.seed_error else "manual"
    if args.supplement:
        variant = "supplemented"
        supplement(root, cases, clauses, names)
    scope = measure(root, names, cases, variant)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    documents(root, scope, cases, clauses)
    subprocess.run(["doorstop", "--no-reformat"], cwd=root, check=True)
    audit = [
        sys.executable,
        "-m",
        "doorstop.assurance",
        "--scope",
        scope,
        "--test-document",
        "TST",
    ]
    with (root / "report.json").open("wb") as report:
        status = subprocess.run(audit, cwd=root, stdout=report, check=False)
    print(root / "report.json", "audit exit", status.returncode)
    return status.returncode


if __name__ == "__main__":
    raise SystemExit(main())
