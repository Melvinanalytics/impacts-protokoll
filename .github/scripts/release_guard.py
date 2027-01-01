#!/usr/bin/env python3
"""Fail-closed checks for one IMPACTS Protocol GitHub Release."""

from __future__ import annotations

import argparse
from collections.abc import Iterable
import configparser
from email.parser import BytesHeaderParser
import fnmatch
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zipfile


REPOSITORY = "Melvinanalytics/impacts-protokoll"
DOC_PATHS = ("README.md",)
PUBLIC_PATHS = (
    ".gitignore",
    ".gitattributes",
    ".github/",
    "AGENTS.md",
    "CONTEXT.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "FIRST-WIN.md",
    "pyproject.toml",
    "02_protocol/",
    "06_evaluations/",
    "src/",
    "tests/",
)
PINNED_VERSION_FILES = (
    ("FIRST-WIN.md", re.compile(r"protocol:\s+v(\d+\.\d+\.\d+)")),
    ("02_protocol/templates/workspace.md", re.compile(r"protocol:\s+v(\d+\.\d+\.\d+)")),
    ("02_protocol/templates/de/workspace.md", re.compile(r"protocol:\s+v(\d+\.\d+\.\d+)")),
    ("02_protocol/templates/case.md", re.compile(r"protocol:\s+v(\d+\.\d+\.\d+)")),
    ("02_protocol/templates/de/case.md", re.compile(r"protocol:\s+v(\d+\.\d+\.\d+)")),
    (".github/assets/architecture-light.svg", re.compile(r"pin:\s+v(\d+\.\d+\.\d+)")),
    (".github/assets/architecture-dark.svg", re.compile(r"pin:\s+v(\d+\.\d+\.\d+)")),
)


PAIRS = [(f"02_protocol/templates/{kind}.md", f"02_protocol/templates/de/{kind}.md") for kind in ("process", "step", "case", "provenance", "level", "workspace", "agents")]
PAIRS += [("02_protocol/impacts-architect/templates/as-is-process.md", "02_protocol/impacts-architect/templates/de/as-is-process.md"),
          ("02_protocol/impacts-architect/templates/subject-record.md", "02_protocol/impacts-architect/templates/de/subject-record.md"),
          ("02_protocol/impacts-architect/templates/bridge.md", "02_protocol/impacts-architect/templates/de/bridge.md")]

MARKER = re.compile(r"<!-- Translation source: (\S+); sha256: ([0-9a-f]{64}) -->")


class ReleaseGuardError(RuntimeError):
    """A release identity or artifact invariant failed."""


class _RetryableReleaseLookupError(ReleaseGuardError):
    """A read-only GitHub Release lookup may succeed on another attempt."""


_RETRYABLE_HTTP_STATUSES = frozenset({408, 500, 502, 503, 504})


def project_version(root: Path) -> str:
    with (root / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def version_from_tag(tag: str) -> str:
    match = re.fullmatch(r"v(\d+\.\d+\.\d+)", tag)
    if not match:
        raise ReleaseGuardError(f"Release tag must be vMAJOR.MINOR.PATCH, got {tag!r}")
    return match.group(1)


def expected_assets(version: str) -> tuple[str, str, str]:
    return (
        f"impacts_protocol-{version}-py3-none-any.whl",
        f"impacts-protokoll-{version}-source.tar.gz",
        "SHA256SUMS",
    )


def doc_versions(text: str) -> set[str]:
    release_tags = re.findall(r"releases/tag/v([^/)\s]+)", text)
    clone_tags = re.findall(r"git clone --branch v(\S+)", text)
    wheel_versions = re.findall(r"impacts_protocol-([^-\s]+)-py3-none-any\.whl", text)
    edition_versions = re.findall(r"(?:Edition|Ausgabe)\s+v(\d+\.\d+\.\d+)", text)
    badge_versions = re.findall(r"Edition-v(\d+\.\d+\.\d+)_", text)
    protocol_versions = re.findall(r"protocol:\s+v(\d+\.\d+\.\d+)", text)
    link_label_versions = re.findall(
        r"\[(?:Releases?\s+)?v(\d+\.\d+\.\d+)(?:\s+release)?\]", text, re.I
    )
    if not release_tags or not wheel_versions:
        raise ReleaseGuardError("Release URL and wheel filename must both be present")
    return set(
        release_tags
        + clone_tags
        + wheel_versions
        + edition_versions
        + badge_versions
        + protocol_versions
        + link_label_versions
    )


def translation_stale(root: Path, source: str, target: str) -> bool:
    """Validate one mirror's marker and report whether its source bytes changed."""
    path = root / target
    if not path.is_file():
        raise ReleaseGuardError(f"Missing translation: {target}")
    text = path.read_text(encoding="utf-8")
    markers = MARKER.findall(text)
    if len(markers) != 1 or text.count("<!-- Translation source:") != 1:
        raise ReleaseGuardError(f"Missing, malformed or repeated translation marker: {target}")
    named_source, digest = markers[0]
    if named_source != source:
        raise ReleaseGuardError(f"Unpaired translation source {named_source}: {target}")
    return digest != file_sha256(root / source)


def verify_translations(root: Path) -> None:
    stale = [target for source, target in PAIRS if translation_stale(root, source, target)]
    if stale:
        raise ReleaseGuardError(f"Stale translations: {', '.join(stale)}")


def verify_source_claims(root: Path, tag: str) -> str:
    version = version_from_tag(tag)
    declared = project_version(root)
    if declared != version:
        raise ReleaseGuardError(
            f"pyproject.toml declares {declared}, but tag {tag} declares {version}"
        )
    for relative in DOC_PATHS:
        found = doc_versions((root / relative).read_text(encoding="utf-8"))
        if found != {version}:
            raise ReleaseGuardError(
                f"{relative} contains release versions {sorted(found)}, expected only {version}"
            )
    for relative, pattern in PINNED_VERSION_FILES:
        path = root / relative
        if not path.is_file():
            raise ReleaseGuardError(f"Missing versioned source file: {relative}")
        found = set(pattern.findall(path.read_text(encoding="utf-8")))
        if found != {version}:
            raise ReleaseGuardError(
                f"{relative} contains version pins {sorted(found)}, expected only {version}"
            )
    verify_translations(root)
    verify_release_notes(root, tag)
    return version


def verify_generated_roots(root: Path, version: str) -> None:
    """Verify `impacts init` in both EN and DE stamps the release pin, English Core folders, and validates cleanly."""
    env = dict(os.environ)
    src_path = str((root / "src").resolve())
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    expected_pin = f"v{version}"
    cli_entry = (
        "import importlib.metadata as _m, sys; "
        "_orig = _m.distribution; "
        "_m.distribution = lambda n: (_ for _ in ()).throw(_m.PackageNotFoundError(n)) if n == 'impacts-protocol' else _orig(n); "
        "from impacts_protocol.cli import main; "
        "raise SystemExit(main(sys.argv[1:]))"
    )
    with tempfile.TemporaryDirectory(prefix="impacts-release-guard-") as tmp:
        base = Path(tmp)
        for lang in ("en", "de"):
            ws = base / f"ws-{lang}"
            init_run = subprocess.run(
                [sys.executable, "-c", cli_entry, "init", str(ws), "--language", lang],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            if init_run.returncode != 0:
                detail = init_run.stderr.strip() or init_run.stdout.strip()
                raise ReleaseGuardError(f"impacts init ({lang}) failed ({init_run.returncode}): {detail}")
            for folder in ("processes", "cases"):
                if not (ws / folder).is_dir():
                    raise ReleaseGuardError(f"impacts init ({lang}) omitted required folder {folder}/")
            for legacy_folder in ("hauptprozesse", "vorgaenge"):
                if (ws / legacy_folder).exists():
                    raise ReleaseGuardError(f"impacts init ({lang}) created retired folder {legacy_folder}/")
            context_text = (ws / "CONTEXT.md").read_text(encoding="utf-8")
            agents_text = (ws / "AGENTS.md").read_text(encoding="utf-8")
            if f"protocol: {expected_pin}" not in context_text:
                raise ReleaseGuardError(
                    f"impacts init ({lang}) CONTEXT.md does not declare protocol: {expected_pin}"
                )
            if f"Working language: {lang}" not in context_text:
                raise ReleaseGuardError(
                    f"impacts init ({lang}) CONTEXT.md does not declare Working language: {lang}"
                )
            if "<!-- Translation source:" in context_text or "<!-- Translation source:" in agents_text:
                raise ReleaseGuardError(
                    f"impacts init ({lang}) leaked translation marker into generated workspace"
                )
            val_run = subprocess.run(
                [sys.executable, "-c", cli_entry, "validate", str(ws), "--json"],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
            )
            try:
                report = json.loads(val_run.stdout)
            except json.JSONDecodeError as error:
                raise ReleaseGuardError(f"impacts validate ({lang}) emitted invalid JSON: {error}") from error
            if (
                val_run.returncode != 0
                or report.get("valid") is not True
                or report.get("workspace_judged") is not True
                or report.get("pin") != expected_pin
                or report.get("release") != expected_pin
            ):
                raise ReleaseGuardError(
                    f"impacts validate ({lang}) failed on generated root (rc={val_run.returncode}, "
                    f"valid={report.get('valid')}, judged={report.get('workspace_judged')}, "
                    f"pin={report.get('pin')!r}, release={report.get('release')!r})"
                )


def release_section(text: str, tag: str) -> tuple[str, str] | None:
    """The heading suffix and body of this version's CONTRIBUTING section; the tag workflow
    copies the body into the Release (test_evidence.py release_scope)."""
    match = re.search(r"^### " + re.escape(tag) + r"((?: [^\n]*)?)\n(.*?)(?=^#{1,3} |\Z)", text, re.M | re.S)
    return (match[1], match[2]) if match else None


def verify_release_notes(root: Path, tag: str) -> None:
    path = root / "CONTRIBUTING.md"
    section = release_section(path.read_text(encoding="utf-8"), tag) if path.is_file() else None
    if section is None:
        raise ReleaseGuardError(f"CONTRIBUTING.md has no section {tag}; write its release notes before tagging")
    heading, body = section
    if not body.strip():
        raise ReleaseGuardError(f"CONTRIBUTING.md section {tag} is empty; write its release notes before tagging")
    # A status line marks a draft: an optional quote, list or emphasis marker, optional
    # "Status:", then "draft" or "Entwurf" ending the line or followed by punctuation, so
    # "Draft Releases stay hidden" in a list item is prose, "- Draft" is a status.
    mark = r"(?:\*\*|__|\*|_)?"
    status = re.compile(r"[ \t]*(?:>[ \t]*)?(?:[-*+][ \t]+)?" + mark + r"[ \t]*(?:status[ \t]*" + mark
                        + r"[ \t]*:[ \t]*" + mark + r"[ \t]*)?(?:draft|entwurf)(?=[ \t]*(?:$|[.:,;!)*_\u2013\u2014-]))", re.I)
    if re.search(r"\b(?:draft|entwurf)\b", heading, re.I) or any(status.match(line) for line in body.splitlines()):
        raise ReleaseGuardError(
            f"CONTRIBUTING.md section {tag} is marked Draft; finish its release notes before tagging"
        )


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checksum_entries(path: Path) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = re.fullmatch(r"([0-9a-f]{64})  ([^/]+)", line)
        if not match:
            raise ReleaseGuardError(f"Invalid SHA256SUMS line {number}: {line!r}")
        entries.append((match.group(1), match.group(2)))
    return entries


def _run_git(cwd: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
    except OSError as error:
        raise ReleaseGuardError(f"git {' '.join(args)} failed in {cwd}: {error}") from error
    if result.returncode != 0:
        detail = (
            result.stderr.decode("utf-8", errors="replace").strip()
            or result.stdout.decode("utf-8", errors="replace").strip()
        )
        raise ReleaseGuardError(f"git {' '.join(args)} failed in {cwd}: {detail}")
    return result.stdout


def _tree_entries(
    root: Path, rev: str = "HEAD", pathspecs: Iterable[str] = ()
) -> dict[str, tuple[str, str]]:
    args = ["ls-tree", "-r", "-z", rev]
    specs = list(pathspecs)
    if specs:
        args.extend(["--", *specs])
    output = _run_git(root, *args)
    entries: dict[str, tuple[str, str]] = {}
    for row in output.split(b"\0"):
        if not row:
            continue
        meta, raw_path = row.split(b"\t", 1)
        mode, obj_type, oid = meta.decode("ascii").split(" ")
        try:
            rel = raw_path.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ReleaseGuardError(
                f"Non-UTF-8 path in Git tree {rev}: {raw_path!r}"
            ) from error
        if mode == "120000":
            raise ReleaseGuardError(f"Symlink in Git tree {rev}: {rel}")
        if mode not in ("100644", "100755") or obj_type != "blob":
            raise ReleaseGuardError(
                f"Unsupported Git entry {mode} {obj_type} at {rev}: {rel}"
            )
        entries[rel] = (mode, oid)
    return entries


def _head_blobs(root: Path, paths: Iterable[str]) -> dict[str, bytes]:
    requested = list(dict.fromkeys(paths))
    if not requested:
        return {}
    tree = _tree_entries(root, "HEAD")
    missing = [rel for rel in requested if rel not in tree]
    if missing:
        raise ReleaseGuardError(f"Paths missing from committed HEAD: {sorted(missing)}")
    oids = list(dict.fromkeys(tree[rel][1] for rel in requested))
    try:
        proc = subprocess.Popen(
            ["git", "cat-file", "--batch"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as error:
        raise ReleaseGuardError(f"Cannot start git cat-file in {root}: {error}") from error
    stdout, stderr = proc.communicate(("".join(f"{oid}\n" for oid in oids)).encode("ascii"))
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip()
        raise ReleaseGuardError(f"git cat-file --batch failed ({proc.returncode}): {detail}")
    stream = io.BytesIO(stdout)
    by_oid: dict[str, bytes] = {}
    for expected_oid in oids:
        header = stream.readline()
        if not header:
            raise ReleaseGuardError(f"Unexpected EOF from git cat-file for {expected_oid}")
        parts = header.decode("ascii").strip().split(" ")
        if len(parts) != 3 or parts[1] != "blob":
            raise ReleaseGuardError(
                f"Cannot read committed HEAD blob {expected_oid}: {header!r}"
            )
        size = int(parts[2])
        data = stream.read(size)
        trailing = stream.read(1)
        if len(data) != size or trailing != b"\n":
            raise ReleaseGuardError(f"Truncated blob read for {expected_oid}")
        by_oid[expected_oid] = data
    return {rel: by_oid[tree[rel][1]] for rel in requested}


def export_tree(source: Path, rev: str, dest: Path) -> dict[str, object]:
    """Deterministically export PUBLIC_PATHS from a committed revision to a clean Git checkout."""
    source_root = source.resolve()
    dest_root = dest.resolve()
    if not source_root.is_dir():
        raise ReleaseGuardError(f"Source repository not found: {source_root}")
    commit = (
        _run_git(source_root, "rev-parse", "--verify", "--end-of-options", f"{rev}^{{commit}}")
        .decode("ascii")
        .strip()
    )
    src_top = Path(
        _run_git(source_root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
    ).resolve()
    src_common = (
        source_root
        / _run_git(source_root, "rev-parse", "--git-common-dir").decode("utf-8").strip()
    ).resolve()

    if not dest_root.is_dir():
        raise ReleaseGuardError(f"Destination checkout does not exist: {dest_root}")
    inside = _run_git(dest_root, "rev-parse", "--is-inside-work-tree").decode("ascii").strip()
    if inside != "true":
        raise ReleaseGuardError(f"Destination is not a Git working tree: {dest_root}")
    dst_top = Path(
        _run_git(dest_root, "rev-parse", "--show-toplevel").decode("utf-8").strip()
    ).resolve()
    if dst_top != dest_root:
        raise ReleaseGuardError(
            f"Destination must be a Git checkout root, got {dest_root} inside {dst_top}"
        )
    dst_common = (
        dest_root
        / _run_git(dest_root, "rev-parse", "--git-common-dir").decode("utf-8").strip()
    ).resolve()
    if dst_top == src_top or dst_common == src_common:
        raise ReleaseGuardError(
            "Destination checkout must be a separate Git repository from source"
        )
    if _run_git(dest_root, "status", "--porcelain").strip():
        raise ReleaseGuardError(
            "Destination checkout has dirty tracked or untracked state"
        )

    source_entries = _tree_entries(source_root, commit, PUBLIC_PATHS)
    for entry in PUBLIC_PATHS:
        if entry.endswith("/"):
            if not any(rel.startswith(entry) for rel in source_entries):
                raise ReleaseGuardError(
                    f"Allowlisted directory missing or empty at {commit}: {entry}"
                )
        elif entry not in source_entries:
            raise ReleaseGuardError(f"Allowlisted file missing at {commit}: {entry}")

    allowed_top = {entry.rstrip("/") for entry in PUBLIC_PATHS}
    top_names = [
        name.decode("utf-8", errors="replace")
        for name in _run_git(source_root, "ls-tree", "-z", "--name-only", commit).split(b"\0")
        if name
    ]
    excluded = sorted(name for name in top_names if name not in allowed_top)

    tar_bytes = _run_git(source_root, "archive", "--format=tar", commit, "--", *PUBLIC_PATHS)
    _run_git(dest_root, "rm", "-rfq", "--ignore-unmatch", "--", ".")
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as archive:
        archive.extractall(dest_root, filter="data")
    _run_git(dest_root, "add", "--all")

    staged_raw = _run_git(dest_root, "ls-files", "-s", "-z")
    dest_entries: dict[str, tuple[str, str]] = {}
    for row in staged_raw.split(b"\0"):
        if not row:
            continue
        meta, raw_path = row.split(b"\t", 1)
        mode, oid, stage = meta.decode("ascii").split(" ")
        if stage != "0":
            raise ReleaseGuardError(
                f"Unexpected index stage {stage} in destination: {raw_path!r}"
            )
        dest_entries[raw_path.decode("utf-8")] = (mode, oid)

    if dest_entries != source_entries:
        missing = sorted(source_entries.keys() - dest_entries.keys())
        extra = sorted(dest_entries.keys() - source_entries.keys())
        changed = sorted(
            rel
            for rel in source_entries.keys() & dest_entries.keys()
            if source_entries[rel] != dest_entries[rel]
        )
        raise ReleaseGuardError(
            f"Exported tree parity failed (missing={missing}, extra={extra}, changed={changed})"
        )

    tree_oid = _run_git(dest_root, "write-tree").decode("ascii").strip()
    return {
        "source_commit": commit,
        "exported_files": len(dest_entries),
        "tree_oid": tree_oid,
        "excluded_paths": excluded,
    }


def tracked_files(root: Path) -> set[str]:
    output = subprocess.check_output(
        ["git", "ls-tree", "-r", "-z", "--name-only", "HEAD"], cwd=root
    )
    return {path.decode("utf-8") for path in output.split(b"\0") if path}


def expected_wheel_members(root: Path) -> dict[str, str]:
    with (root / "pyproject.toml").open("rb") as handle:
        setuptools_cfg = tomllib.load(handle).get("tool", {}).get("setuptools", {})
    packages = setuptools_cfg.get("packages", [])
    package_dir = {k: v.strip("/") for k, v in setuptools_cfg.get("package-dir", {}).items()}
    package_data = setuptools_cfg.get("package-data", {})
    tracked = tracked_files(root)

    def source_dir_for(package: str) -> str:
        parts = package.split(".")
        for i in range(len(parts), 0, -1):
            prefix = ".".join(parts[:i])
            if prefix in package_dir:
                rest = parts[i:]
                base = package_dir[prefix]
                return "/".join([base, *rest]) if base else "/".join(rest)
        base = package_dir.get("", "")
        return "/".join([base, *parts]) if base else "/".join(parts)

    expected: dict[str, str] = {}
    for pkg in packages:
        src_dir = source_dir_for(pkg)
        wheel_dir = pkg.replace(".", "/")
        prefix = f"{src_dir}/" if src_dir else ""
        patterns = [*package_data.get("*", []), *package_data.get(pkg, [])]
        for rel in tracked:
            if not rel.startswith(prefix):
                continue
            rel_in_pkg = rel.removeprefix(prefix)
            if not rel_in_pkg:
                continue
            is_direct = "/" not in rel_in_pkg
            if is_direct and rel_in_pkg.endswith(".py"):
                expected[f"{wheel_dir}/{rel_in_pkg}"] = rel
                continue
            for pattern in patterns:
                if ("/" in pattern and fnmatch.fnmatchcase(rel_in_pkg, pattern)) or (
                    "/" not in pattern and is_direct and fnmatch.fnmatchcase(rel_in_pkg, pattern)
                ):
                    expected[f"{wheel_dir}/{rel_in_pkg}"] = rel
                    break
    return expected


def verify_wheel_version(wheel: Path, version: str, root: Path | None = None) -> None:
    dist_info = f"impacts_protocol-{version}.dist-info/"
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ReleaseGuardError("Duplicate wheel member")
        metadata = f"{dist_info}METADATA"
        if [name for name in names if name.endswith(".dist-info/METADATA")] != [metadata]:
            raise ReleaseGuardError(f"Wheel must contain a single matching {metadata}")
        headers = BytesHeaderParser().parsebytes(archive.read(metadata))
        if headers.get_all("Name") != ["impacts-protocol"] or headers.get_all("Version") != [version]:
            raise ReleaseGuardError(f"Wheel headers must identify impacts-protocol {version} exactly once")
        entry_points = f"{dist_info}entry_points.txt"
        entries = configparser.ConfigParser(interpolation=None, delimiters=("=",))
        entries.optionxform = str
        try:
            entries.read_string(archive.read(entry_points).decode("utf-8"))
            command = entries.get("console_scripts", "impacts")
        except (KeyError, UnicodeError, configparser.Error) as error:
            raise ReleaseGuardError(f"Missing or invalid console script in {entry_points}") from error
        if "impacts" in entries.defaults() or command != "impacts_protocol.cli:main":
            raise ReleaseGuardError(f"{entry_points} must declare impacts = impacts_protocol.cli:main under [console_scripts]")
        if root is not None:
            expected = expected_wheel_members(root)
            head_blobs = _head_blobs(root, expected.values())
            found: set[str] = set()
            for name in names:
                if name.endswith("/") or name.startswith(dist_info):
                    continue
                if name not in expected:
                    raise ReleaseGuardError(f"Unexpected wheel member: {name}")
                if archive.read(name) != head_blobs[expected[name]]:
                    raise ReleaseGuardError(f"Wheel member differs from tracked checkout: {name}")
                found.add(name)
            missing = sorted(expected.keys() - found)
            if missing:
                raise ReleaseGuardError(f"Wheel omits expected members: {missing}")


def verify_source_archive(root: Path, archive_path: Path, version: str) -> None:
    prefix = f"impacts-protokoll-{version}/"
    expected = tracked_files(root)
    head_blobs = _head_blobs(root, expected)
    found: set[str] = set()
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive.getmembers():
            if member.name == prefix.rstrip("/") and member.isdir():
                continue
            if not member.name.startswith(prefix):
                raise ReleaseGuardError(f"Source member outside {prefix}: {member.name}")
            relative = member.name.removeprefix(prefix)
            if not relative or member.isdir():
                continue
            if not member.isfile():
                raise ReleaseGuardError(f"Source archive contains non-file member: {member.name}")
            if relative not in expected:
                raise ReleaseGuardError(f"Unexpected source member: {relative}")
            if relative in found:
                raise ReleaseGuardError(f"Duplicate source member: {relative}")
            extracted = archive.extractfile(member)
            if extracted is None or extracted.read() != head_blobs[relative]:
                raise ReleaseGuardError(f"Source member differs from tagged checkout: {relative}")
            found.add(relative)
    missing = sorted(expected - found)
    if missing:
        raise ReleaseGuardError(f"Source archive omits tracked files: {missing}")


def verify_artifacts(root: Path, dist: Path, tag: str) -> str:
    version = verify_source_claims(root, tag)
    wheel_name, source_name, checksum_name = expected_assets(version)
    actual = {path.name for path in dist.iterdir() if path.is_file()}
    expected = {wheel_name, source_name, checksum_name}
    if actual != expected:
        raise ReleaseGuardError(
            f"Release directory contains {sorted(actual)}, expected exactly {sorted(expected)}"
        )
    entries = checksum_entries(dist / checksum_name)
    listed = [name for _, name in entries]
    if listed != [wheel_name, source_name]:
        raise ReleaseGuardError(
            f"SHA256SUMS must list wheel then source archive exactly once, got {listed}"
        )
    for claimed, name in entries:
        observed = file_sha256(dist / name)
        if observed != claimed:
            raise ReleaseGuardError(f"Checksum mismatch for {name}: {claimed} != {observed}")
    verify_wheel_version(dist / wheel_name, version, root=root)
    verify_source_archive(root, dist / source_name, version)
    return version


def _fetch_release_url(
    url: str,
    token: str | None = None,
    *,
    retry_not_found: bool = False,
) -> dict:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "impacts-protocol-release-guard",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
            if not isinstance(payload, dict):
                raise ReleaseGuardError(
                    f"GitHub Release lookup for {url} returned JSON that is not an object"
                )
            return payload
    except HTTPError as error:
        message = f"GitHub Release lookup failed for {url}: HTTP {error.code}"
        retry_after = (
            error.headers.get("Retry-After") if error.headers is not None else None
        )
        if retry_after is not None:
            raise ReleaseGuardError(
                f"{message}; Retry-After {retry_after!r} requires a later invocation"
            ) from error
        if error.code in _RETRYABLE_HTTP_STATUSES or (
            retry_not_found and error.code == 404
        ):
            raise _RetryableReleaseLookupError(message) from error
        raise ReleaseGuardError(message) from error
    except (URLError, TimeoutError) as error:
        reason = error.reason if isinstance(error, URLError) else error
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise ReleaseGuardError(
                f"GitHub Release lookup failed for {url}: certificate verification failed: {reason}"
            ) from error
        raise _RetryableReleaseLookupError(
            f"GitHub Release lookup failed for {url}: {error}"
        ) from error
    except ssl.SSLCertVerificationError as error:
        raise ReleaseGuardError(
            f"GitHub Release lookup failed for {url}: certificate verification failed: {error}"
        ) from error
    except (
        OSError,
        http.client.HTTPException,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ) as error:
        raise _RetryableReleaseLookupError(
            f"GitHub Release lookup failed for {url}: {type(error).__name__}: {error}"
        ) from error


def fetch_release(
    repository: str,
    tag: str,
    token: str | None = None,
    *,
    retry_not_found: bool = False,
) -> dict:
    """Fetch a published release by tag; GitHub's tag endpoint excludes drafts."""
    return _fetch_release_url(
        f"https://api.github.com/repos/{repository}/releases/tags/{tag}",
        token,
        retry_not_found=retry_not_found,
    )


def fetch_release_by_id(
    repository: str, release_id: int, token: str | None = None
) -> dict:
    """Fetch a release, including a draft, by its numeric GitHub ID."""
    return _fetch_release_url(
        f"https://api.github.com/repos/{repository}/releases/{release_id}", token
    )


def verify_release_payload(
    payload: dict,
    version: str,
    dist: Path | None = None,
    *,
    require_exact: bool = False,
    require_digests: bool = False,
    expected_tag: str | None = None,
    expected_draft: bool | None = None,
    await_propagation: bool = False,
) -> None:
    tag = payload.get("tag_name", payload.get("tagName"))
    draft = payload.get("draft", payload.get("isDraft"))
    if expected_tag is not None and tag != expected_tag:
        raise ReleaseGuardError(f"GitHub Release tag is {tag!r}, expected {expected_tag!r}")
    transient_draft = await_propagation and expected_draft is False and draft is True
    if expected_draft is not None and draft is not expected_draft and not transient_draft:
        raise ReleaseGuardError(
            f"GitHub Release draft state is {draft!r}, expected {expected_draft!r}"
        )
    expected = set(expected_assets(version))
    rows = payload.get("assets")
    if not isinstance(rows, list):
        raise ReleaseGuardError("GitHub Release assets must be a list")
    assets = {}
    for asset in rows:
        name = asset.get("name") if isinstance(asset, dict) else None
        if not isinstance(name, str) or not name.strip() or name in assets:
            raise ReleaseGuardError(f"Missing, invalid or duplicate release asset name: {name!r}")
        assets[name] = asset
    actual = set(assets)
    extra = sorted(actual - expected)
    if require_exact and extra:
        raise ReleaseGuardError(f"GitHub Release has unexpected assets: {extra}")
    missing_digests: list[tuple[str, str]] = []
    if dist is not None and require_digests:
        for name in sorted(expected & actual):
            remote = assets[name].get("digest")
            local = f"sha256:{file_sha256(dist / name)}"
            if remote is None:
                missing_digests.append((name, local))
            elif remote != local:
                raise ReleaseGuardError(
                    f"Remote digest for {name} is {remote!r}, expected {local}"
                )
    propagation_error = (
        _RetryableReleaseLookupError if await_propagation else ReleaseGuardError
    )
    if transient_draft:
        raise propagation_error(
            f"GitHub Release draft state is {draft!r}, expected {expected_draft!r}"
        )
    missing = sorted(expected - actual)
    if missing:
        raise propagation_error(f"GitHub Release omits assets: {missing}")
    if missing_digests:
        name, local = missing_digests[0]
        raise propagation_error(
            f"Remote digest for {name} is None, expected {local}"
        )


def verify_live_release(
    repository: str,
    tag: str,
    token: str | None,
    dist: Path | None,
    retries: int,
    release_id: int | None = None,
    expected_draft: bool | None = None,
    *,
    await_propagation: bool = False,
) -> None:
    if retries < 1:
        raise ReleaseGuardError("Release lookup retries must be at least 1")
    version = version_from_tag(tag)
    allow_propagation_retry = await_propagation and retries > 1
    last_error: _RetryableReleaseLookupError | None = None
    for attempt in range(retries):
        try:
            payload = (
                fetch_release_by_id(repository, release_id, token)
                if release_id is not None
                else fetch_release(
                    repository,
                    tag,
                    token,
                    retry_not_found=allow_propagation_retry,
                )
            )
            verify_release_payload(
                payload,
                version,
                dist,
                require_exact=dist is not None,
                require_digests=dist is not None,
                expected_tag=tag,
                expected_draft=expected_draft,
                await_propagation=allow_propagation_retry,
            )
            return
        except _RetryableReleaseLookupError as error:
            last_error = error
            if attempt + 1 < retries:
                time.sleep(5)
                continue
            break
    assert last_error is not None
    raise last_error


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    sub = result.add_subparsers(dest="command", required=True)
    source = sub.add_parser("source")
    source.add_argument("--root", type=Path, default=Path("."))
    source.add_argument("--tag", required=True)
    artifacts = sub.add_parser("artifacts")
    artifacts.add_argument("--root", type=Path, default=Path("."))
    artifacts.add_argument("--dist", type=Path, required=True)
    artifacts.add_argument("--tag", required=True)
    export = sub.add_parser("export")
    export.add_argument("--source", type=Path, required=True)
    export.add_argument("--rev", required=True)
    export.add_argument("--dest", type=Path, required=True)
    live = sub.add_parser("live")
    live.add_argument("--repository", default=REPOSITORY)
    live.add_argument("--tag", required=True)
    live.add_argument("--token", default=os.environ.get("GH_TOKEN"))
    live.add_argument("--dist", type=Path)
    live.add_argument("--retries", type=int, default=1)
    live.add_argument("--release-id", type=int)
    draft_group = live.add_mutually_exclusive_group()
    draft_group.add_argument("--expect-draft", action="store_true")
    draft_group.add_argument("--expect-published", action="store_true")
    live.add_argument("--await-propagation", action="store_true")
    return result


def main() -> int:
    args = parser().parse_args()
    if args.command == "source":
        verify_source_claims(args.root.resolve(), args.tag)
    elif args.command == "artifacts":
        verify_artifacts(args.root.resolve(), args.dist.resolve(), args.tag)
    elif args.command == "export":
        summary = export_tree(args.source, args.rev, args.dest)
        excluded = ", ".join(summary["excluded_paths"]) or "none"
        print(
            f"exported_files={summary['exported_files']} "
            f"tree_oid={summary['tree_oid']} "
            f"excluded={excluded}"
        )
    else:
        expected_draft = (
            True if args.expect_draft else False if args.expect_published else None
        )
        verify_live_release(
            args.repository,
            args.tag,
            args.token,
            args.dist,
            args.retries,
            args.release_id,
            expected_draft,
            await_propagation=args.await_propagation,
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReleaseGuardError as error:
        raise SystemExit(f"release guard: {error}") from error
