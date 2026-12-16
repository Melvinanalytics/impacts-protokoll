"""Install the public wheel away from the source checkout and exercise its own executable."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tests import VERSION
from tests.test_public_release import export_files

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    outside = tmp_path_factory.mktemp("installed-package")
    source, target = outside / "source", outside / "site"
    for name in export_files(ROOT):
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)

    def pip(command, *args):
        subprocess.run(
            [sys.executable, "-m", "pip", command, "--no-index", "--no-deps", *args],
            cwd=outside, check=True,
        )

    pip("wheel", "--no-build-isolation", "--wheel-dir", outside, source)
    wheel, = outside.glob("*.whl")
    pip("install", "--target", target, wheel)
    return target


@pytest.fixture
def impacts(installed, tmp_path):
    script = installed / ("Scripts/impacts.exe" if os.name == "nt" else "bin/impacts")

    def invoke(*args):
        return subprocess.check_output(
            [script, *args], cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(installed)}
        )

    return invoke


@pytest.mark.parametrize("language", ["en", "de"])
def test_wheel_initializes_validates_and_renders_workspace(impacts, tmp_path, language):
    workspace = tmp_path / "workspace"
    impacts("init", workspace, "--language", language)
    assert "[CONTEXT.md](CONTEXT.md)" in (workspace / "AGENTS.md").read_text()
    assert f"Working language: {language}" in (workspace / "CONTEXT.md").read_text()
    report = json.loads(impacts("validate", workspace, "--json", "--require-judged"))
    assert report["valid"] and report["pin"] == report["release"] == f"v{VERSION}"
    subprocess.run(["git", "init", "-q", workspace], check=True)
    impacts("view", workspace, "--out", tmp_path / "view")
    assert "<html" in (tmp_path / "view/index.html").read_text()


@pytest.mark.parametrize("language", ["en", "de"])
def test_wheel_emits_the_complete_step_and_provenance_templates(impacts, language):
    directory = ROOT / "02_protocol/templates" / ("de" if language == "de" else "")
    flags = () if language == "en" else ("--language", language)
    for kind in ("arbeitsschritt", "herkunft"):
        expected = (directory / f"{kind}.md").read_bytes()
        if language == "de":
            markers = [
                line for line in expected.splitlines(keepends=True)
                if line.startswith(b"<!-- Translation source: ")
            ]
            assert len(markers) == 1
            (marker,) = markers
            assert marker + b"\n" in expected
            expected = expected.replace(marker + b"\n", b"", 1)
        assert impacts("template", kind, *flags) == expected


def test_wheel_hashes_a_supplied_input(impacts, tmp_path):
    attempt = tmp_path / "001"
    (attempt / "input").mkdir(parents=True)
    data = b"Auftrag"
    (attempt / "input/auftrag.md").write_bytes(data)
    assert json.loads(impacts("hash", attempt, "input/auftrag.md")) == [
        {"pfad": "input/auftrag.md", "sha256": "sha256:" + sha256(data).hexdigest()}
    ]


def test_wheel_contains_the_public_api_schemas_metadata_and_license(installed, tmp_path):
    probe = """
from importlib import metadata, resources
import impacts_protocol, json
dist = metadata.distribution("impacts-protocol")
schemas = resources.files("impacts_protocol.schemas")
print(json.dumps({
    "module": impacts_protocol.__file__,
    "api": sorted(impacts_protocol.__all__),
    "schemas": sorted(p.name for p in schemas.iterdir() if p.name.endswith(".json")),
    "version": dist.version, "requires": dist.requires,
    "license": dist.metadata["License-Expression"], "files": [str(p) for p in dist.files]
}))
"""
    data = json.loads(subprocess.check_output(
        [sys.executable, "-c", probe], cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(installed)}
    ))
    assert Path(data["module"]).resolve().is_relative_to(installed.resolve())
    assert data["api"] == [
        "HashSurfaceError",
        "Issue",
        "ValidationReport",
        "file_references",
        "init_workspace",
        "validate",
    ]
    assert data["schemas"] == [
        "arbeitsschritt.schema.json", "hauptprozess.schema.json", "leistung.schema.json",
        "teilprozess.schema.json", "vorgang.schema.json",
    ]
    assert data["version"] == VERSION
    assert "referencing>=0.28.4" in data["requires"]
    assert data["license"] == "Apache-2.0"
    license_path = f"impacts_protocol-{VERSION}.dist-info/licenses/LICENSE"
    assert license_path in data["files"]
    assert (installed / license_path).read_bytes() == (ROOT / "LICENSE").read_bytes()
