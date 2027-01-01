"""Check the existing release allowlist; this neither exports nor approves a release."""
from pathlib import Path, PurePosixPath
import importlib.util
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import textwrap
from urllib.parse import unquote, urlsplit
import zipfile

import yaml

import pytest
from tests import VERSION

ROOT = Path(__file__).resolve().parents[1]


def _load_release_guard():
    path = ROOT / ".github/scripts/release_guard.py"
    spec = importlib.util.spec_from_file_location("release_guard_for_public_release", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# One canonical allowlist owned by .github/scripts/release_guard.py.
PUBLIC_PATHS = _load_release_guard().PUBLIC_PATHS
RULE_ANCHOR = re.compile(r"(?<![\w./-])(02_protocol/[A-Za-z0-9_./-]+\.md)#([^\s`)\];,'\"]+)")


def export_files(root):
    files = {}
    root = Path(root)
    if (root / ".git").exists():
        raw = subprocess.check_output(
            ["git", "ls-tree", "-r", "-z", "HEAD", "--", *PUBLIC_PATHS],
            cwd=root,
        )
        entries = []
        for row in raw.split(b"\0"):
            if not row:
                continue
            meta, rel_bytes = row.split(b"\t", 1)
            mode = meta.split(b" ", 1)[0]
            relative = rel_bytes.decode("utf-8")
            assert mode != b"120000", f"Symlink in export: {relative}"
            entries.append(relative)
        for entry in PUBLIC_PATHS:
            if entry.endswith("/"):
                assert any(rel.startswith(entry) for rel in entries), f"Missing allowlisted path: {entry}"
            else:
                assert entry in entries, f"Missing allowlisted path: {entry}"
        for relative in entries:
            candidate = root / relative
            assert not candidate.is_symlink(), f"Symlink in export: {relative}"
            assert candidate.is_file(), f"Missing tracked export file: {relative}"
            files[relative] = (
                candidate.read_text(encoding="utf-8")
                if relative.endswith(".md")
                else candidate.read_bytes()
            )
        return files
    for entry in PUBLIC_PATHS:
        path = root / entry
        assert path.exists(), f'Missing allowlisted path: {entry}'
        candidates = path.rglob('*') if path.is_dir() else [path]
        for candidate in candidates:
            assert not candidate.is_symlink(), f'Symlink in export: {candidate.relative_to(root)}'
            if not candidate.is_file() or '__pycache__' in candidate.parts or candidate.suffix == '.pyc':
                continue
            relative = candidate.relative_to(root).as_posix()
            files[relative] = (
                candidate.read_text(encoding='utf-8')
                if relative.endswith('.md')
                else candidate.read_bytes()
            )
    return files


def prose(text):
    return re.sub(r'^(`{3,}|~{3,})[^\n]*\n.*?^\1\s*$', '', text, flags=re.M | re.S)


def anchors(text):
    text = prose(text)
    found = set(re.findall(r'<a\s+(?:id|name)=["\x27]([^"\x27]+)', text))
    counts = {}
    for title in re.findall(r'^#{1,6}\s+(.+?)\s*#*$', text, re.M):
        title = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', title).replace('`', '').lower()
        slug = re.sub(r'[^\w\- ]', '', title).replace(' ', '-')
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        found.add(slug + (f'-{count}' if count else ''))
    return found


CONFORMANCE = '06_evaluations/conformance/'
CONFORMANCE_CASE = re.compile(r'06_evaluations/conformance/fixtures/cases/[^/]+/')


def conformance_layers(files):
    """Map each case fixture to the layers run.py copies beneath it, as cases.json declares them."""
    manifest = json.loads(files.get(CONFORMANCE + 'cases.json', '{"cases": []}'))
    base = CONFORMANCE + manifest.get('base_fixture', 'fixtures/base').rstrip('/') + '/'
    return {CONFORMANCE + case['fixture'].rstrip('/') + '/':
            ((CONFORMANCE + 'fixtures/common-run-assets/',) if case.get('git_binding') else ()) + (base,)
            for case in manifest['cases'] if case.get('fixture')}


def link_issues(files):
    """Check Markdown links and root-relative rule pointers inside the selected artifact."""
    directories = {str(parent) for name in files for parent in PurePosixPath(name).parents}
    layers = conformance_layers(files)
    targets = {}

    def has_anchor(path, fragment):
        if path not in targets:
            targets[path] = anchors(files[path])
        return fragment in targets[path]
    issues = []
    for name, text in files.items():
        if not name.endswith('.md'):
            continue
        for target in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)', prose(text)):
            target = target.split(' "', 1)[0].strip('<> ')
            url = urlsplit(target)
            if url.scheme in {'http', 'https', 'mailto'}:
                continue
            if url.scheme or url.netloc or unquote(url.path).startswith('/'):
                issues.append((name, target, 'nonportable reference'))
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(url.path))) if url.path else name
            # Agent templates are installed at the generated workspace root.
            # Resolve their runtime router link to its actual packaged source;
            # init/installed-wheel tests also exercise that delivered link.
            if name in {"02_protocol/templates/agents.md", "02_protocol/templates/de/agents.md"} and url.path == "CONTEXT.md":
                resolved = str(PurePosixPath(name).with_name("workspace.md"))
            # A conformance case overlays its own files on the base and common run fixtures.
            case = CONFORMANCE_CASE.match(resolved)
            if case and name.startswith(case.group()) and resolved not in files and resolved not in directories:
                resolved = next((layer + resolved[case.end():] for layer in layers.get(case.group(), ())
                                 if layer + resolved[case.end():] in files or layer + resolved[case.end():] in directories), resolved)
            if resolved not in files and resolved not in directories:
                issues.append((name, target, 'target outside export'))
            elif url.fragment and resolved.endswith('.md') and not has_anchor(resolved, unquote(url.fragment)):
                issues.append((name, target, 'missing anchor'))
        for path, fragment in RULE_ANCHOR.findall(prose(text)):
            target = f'{path}#{fragment}'
            if path not in files:
                issues.append((name, target, 'target outside export'))
            elif not has_anchor(path, unquote(fragment).rstrip('.')):
                issues.append((name, target, 'missing anchor'))
    return issues


def test_public_markdown_references_resolve_inside_the_allowlisted_export():
    assert link_issues(export_files(ROOT)) == []


def test_native_portability_workflows_bind_reports_to_the_frozen_corpus():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    release = (ROOT / ".github/workflows/release.yml").read_text()
    for workflow in (ci, release):
        native = workflow[workflow.index("  native-conformance:\n") :]
        if "\n  build:\n" in native:
            native = native[: native.index("\n  build:\n")]
        assert "windows-latest" in native
        assert "macos-latest" in native
        assert 'python-version: "3.12"' in native
        assert "06_evaluations/conformance/run.py" in native
        assert "2>&1" not in native
        assert "$runnerExit -ne 0" in native
        assert "cases.json" in (ROOT / ".github/scripts/test_evidence.py").read_text()
        assert not re.search(r"total\s*[=:]\s*\d+", native)
        assert "hash-invalid-utf8-filename" not in native
        assert "run-invalid-utf8-filename" not in native
        assert "shell: pwsh" in native
        assert "pip install --disable-pip-version-check -e ." in native
        assert "pytest" not in native.lower()
        assert (ROOT / ".gitattributes").read_text() == "* -text\n"
    assert "test_evidence.py native-check" in ci
    assert "test_evidence.py native-capture" in release
    assert "--expected-os \"${{ runner.os }}\"" in release
    assert "--source \"$(git rev-parse HEAD)\"" in release
    assert "--run-url $runUrl" in release
    assert "corpus_sha256" in (ROOT / ".github/scripts/test_evidence.py").read_text()
    release_native = release[release.index("  native-conformance:\n") : release.index("\n  build:\n")]
    assert "^v[0-9]+\\.[0-9]+\\.[0-9]+$" in release_native
    assert release_native.index("Validate requested tag name") < release_native.index("Check out the exact tagged source")
    assert "ref: refs/tags/${{ env.RELEASE_TAG }}" in release_native
    assert "fetch-depth: 0" in release_native
    assert "Transfer native conformance evidence" in release_native
    assert "name: release-native-evidence-${{ env.RELEASE_TAG }}-${{ matrix.os }}" in release_native
    assert "overwrite: true" in release_native
    assert "retention-days: 7" in release_native
    build = release[release.index("  build:\n") : release.index("\n  publish:\n")]
    publish = release[release.index("  publish:\n") :]
    assert "needs: native-conformance" in build
    assert "Download native conformance evidence" in build
    assert "pattern: release-native-evidence-${{ env.RELEASE_TAG }}-*" in build
    assert "merge-multiple: true" in build
    assert "release-test-evidence-${{ env.RELEASE_TAG }}" in build
    assert "needs: build" in publish
    assert "--reports \"${RUNNER_TEMP}/test-evidence\"" in publish
    assert "--root ." in publish


def test_ci_workflow_checks_source_invariants_runtime_lock_and_timeouts():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert ci.count("timeout-minutes: 25") == 2
    assert '--no-build-isolation -e ".[test]"' in ci
    assert "Check release source invariants" in ci
    assert "release_guard.py source --root ." in ci
    assert "Smoke-test bounded Linux runtime lock" in ci
    assert "${RUNNER_TEMP}/runtime-lock-venv" in ci
    assert ".github/scripts/install_runtime.py" in ci
    assert '"${venv}/bin/impacts" --version' in ci


def test_public_docs_contain_no_workstation_paths():
    for name, text in export_files(ROOT).items():
        if name.endswith('.md'):
            assert not re.search(r'/Users/|/home/|/var/folders/|file://', text), name


def test_candidate_public_contract_and_scope():
    readme = (ROOT / "README.md").read_text()
    conformance = (ROOT / "06_evaluations/conformance/CONTEXT.md").read_text()
    contributing = (ROOT / "CONTRIBUTING.md").read_text()
    first_win = (ROOT / "FIRST-WIN.md").read_text()

    assert "report_version: 4" in readme
    assert "message" in readme and "diagnostic" in readme.lower()
    assert "does not authenticate people" in readme
    assert "coordinated rewrite" in readme
    assert "permission" in readme
    assert "not a universal line-count rule" in readme
    assert "impacts template provenance" in readme
    boundary = (ROOT / "02_protocol/ontology.md").read_text().split(
        "## Enforcement and completion\n", 1
    )[1].split("\n## ", 1)[0]
    assert "[Core boundary](02_protocol/ontology.md#enforcement-and-completion)" in readme
    assert "checks only that files, IDs and references resolve and match their digest" in boundary
    assert "Core causes no effect and makes no business judgement." in boundary
    assert "Executing harness checks required results and applicable authority before the dependent transition/effect." in boundary
    assert "report_version: 4` protects the JSON report shape" in readme
    assert "Human-readable `message` values are diagnostic and may change" in readme
    assert "frozen `cases.json` corpus defines the issue codes" in readme
    assert "independent defects remain reportable" in readme
    assert "Removing or renaming a key, or changing its meaning, requires a `report_version` change" in readme
    assert "readers ignore keys they do not know" in readme
    assert "No separate protocol-specification version" in readme
    assert "[`report_version` rule](README.md#optional-technical-use)" in contributing
    assert "extra cases authored independently" in conformance
    assert "prior" in conformance.lower() and "source exposure" in conformance.lower()
    assert "Production use outside this inspected scope is unknown." in conformance
    assert "remain **open**" in contributing
    assert "Luna-generated output" in contributing
    assert "optional next proof" in first_win
    assert "first use file based and optional-tool free" in first_win
    assert "CPython 3.11 on Linux x86_64 with glibc 2.17 or newer" in contributing
    assert "--require-hashes" in contributing
    assert "It makes no dependency-closure claim for other Python versions, operating systems, architectures or libc versions." in contributing
    assert "It does not bind Python, pip, the checkout's authenticity, build provenance or package publishers." in contributing
    assert "not independent verification, a build attestation, publisher authentication" in readme
    for gate in (
        "Independent implementation",
        "Unaccompanied first use and correction",
        "Second operator after 168 elapsed hours",
        "Listening intake in authorized Langdock",
        "Bounded domain review",
        "Matched business comparison",
    ):
        assert gate in contributing


def test_public_issue_forms_request_scoped_evidence():
    template_root = ROOT / ".github/ISSUE_TEMPLATE"
    config = yaml.safe_load((template_root / "config.yml").read_text(encoding="utf-8"))
    assert config["blank_issues_enabled"] is False
    assert {entry["name"] for entry in config["contact_links"]} == {
        "Read contribution and evidence scope",
        "Propose a reviewed change",
    }
    forms = {
        path.name: yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in template_root.glob("*.yml")
        if path.name != "config.yml"
    }
    assert set(forms) == {
        "finding.yml",
        "independent-implementation.yml",
        "adoption-record.yml",
    }
    for path, form in forms.items():
        assert set(form) >= {"name", "description", "title", "body"}, path
        field_ids = [item["id"] for item in form["body"] if item.get("id")]
        assert len(field_ids) == len(set(field_ids)), path

    expected_fields = {
        "finding.yml": {
            "source_revision",
            "reproduction",
            "expected_observed",
            "checks_not_performed",
        },
        "adoption-record.yml": {
            "contribution_kind",
            "candidate_revision",
            "participants_and_scope",
            "evidence_kind",
            "public_reference_and_scope",
            "checks_and_adverse_actions",
            "effort_and_limits",
        },
        "independent-implementation.yml": {
            "candidate_revision",
            "prior_exposure",
            "ai_assistance",
            "evidence_record",
        },
    }
    for path, form in forms.items():
        assert {item["id"] for item in form["body"] if item.get("id")} == expected_fields[path]

    finding_text = str(forms["finding.yml"]).lower()
    assert "command" in finding_text and "environment" in finding_text
    assert "expected" in finding_text and "observed" in finding_text
    assert "checks not performed" in finding_text

    adoption = forms["adoption-record.yml"]
    adoption_text = str(adoption).lower()
    evidence_options = next(
        item["attributes"]["options"]
        for item in adoption["body"]
        if item.get("id") == "evidence_kind"
    )
    assert set(evidence_options) == {"Synthetic evidence", "Already-public evidence"}
    assert adoption_text.count("only synthetic or already-public evidence") == 1
    for phrase in (
        "only synthetic or already-public evidence",
        "non-sensitive reference",
        "customer repository",
        "do not link or attach them here",
        "captured outputs",
        "review records",
        "sanitized summary",
    ):
        assert phrase in adoption_text
    assert "specifically authorized" not in adoption_text
    assert "retained input/output evidence" not in adoption_text

    independent_text = str(forms["independent-implementation.yml"]).lower()
    for phrase in ("candidate source and revision", "prior source exposure", "ai assistance", "challenge evidence record"):
        assert phrase in independent_text

    contributing = (ROOT / "CONTRIBUTING.md").read_text().lower()
    assert "public adoption issues accept only synthetic or already-public evidence" in contributing
    assert "never attach or link them in a public issue" in contributing


def test_contribution_dispositions_keep_published_and_external_scope_separate():
    text = (ROOT / "CONTRIBUTING.md").read_text()
    for phrase in (
        "Closed for the published v0.3.20 wheel",
        "Closed for the published v0.3.20 Release",
        "Discussions are for exploratory questions",
        "Open outside named runner results",
        "hash-enforced selected wheels",
        "Open for independent third-party reruns",
        "Production use outside the declared inspected public repository scope is unknown",
    ):
        assert phrase in text


@pytest.mark.parametrize('target', [
    '../research/private.md', '/Users/example/private.md', 'file:///tmp/private.md',
    '../../outside.md', 'included.md#missing',
])
def test_an_omitted_or_nonportable_target_or_missing_anchor_blocks_reference_closure(target):
    files = {'docs/README.md': f'[reference]({target})', 'docs/included.md': '# Present\n'}
    assert len(link_issues(files)) == 1


def test_conformance_case_links_resolve_through_its_fixture_layers_only():
    case = '06_evaluations/conformance/fixtures/cases/synthetic/CONTEXT.md'
    plain = '06_evaluations/conformance/fixtures/cases/plain/CONTEXT.md'
    files = {case: '[layered](records/CONTEXT.md) [absent](records/missing.md)',
             plain: '[run assets are not copied](records/CONTEXT.md) [base](base.md)',
             '06_evaluations/conformance/cases.json': json.dumps({'base_fixture': 'fixtures/base', 'cases': [
                 {'fixture': 'fixtures/cases/synthetic', 'git_binding': True}, {'fixture': 'fixtures/cases/plain'}]}),
             '06_evaluations/conformance/fixtures/base/base.md': '# Base\n',
             '06_evaluations/conformance/fixtures/common-run-assets/records/CONTEXT.md': '# Records\n',
             'docs/README.md': '[other case](../06_evaluations/conformance/fixtures/cases/synthetic/records/CONTEXT.md)'}
    assert link_issues(files) == [(case, 'records/missing.md', 'target outside export'),
                                  (plain, 'records/CONTEXT.md', 'target outside export'),
                                  ('docs/README.md', '../06_evaluations/conformance/fixtures/cases/synthetic/records/CONTEXT.md', 'target outside export')]


def test_anchor_inside_an_example_cannot_satisfy_a_real_link():
    files = {'README.md': '[gone](sample.md#ghost)', 'sample.md': '```html\n<a id="ghost"></a>\n```\n'}
    assert link_issues(files) == [('README.md', 'sample.md#ghost', 'missing anchor')]


def test_export_links_support_relative_paths_unicode_aliases_and_duplicate_headings():
    files = {'README.md': '[one](docs/guide.md#überblick-1) [two](docs/guide.md#legacy) [dir](docs/)',
             'docs/guide.md': '# Überblick\n# Überblick\n<a id="legacy"></a>\n'}
    assert link_issues(files) == []


@pytest.mark.parametrize('delimiter', ['', '`'])
def test_rule_pointer_checks_anchors_with_or_without_delimiters(delimiter):
    target = '02_protocol/binding.md'
    files = {target: '## Waits\n'}
    files['README.md'] = f'Use {delimiter}{target}#waits{delimiter}. Also {delimiter}{target}#wa%69ts{delimiter}.\n'
    assert link_issues(files) == []

    files['README.md'] = f'Use {delimiter}{target}#wait{delimiter}.\n'
    pointer = f'{target}#wait' + ('.' if not delimiter else '')
    assert link_issues(files) == [('README.md', pointer, 'missing anchor')]


def test_rule_pointers_check_export_membership_and_ignore_fenced_and_non_markdown_text():
    files = {
        'README.md': '`02_protocol/omitted.md#rule`\n'
                     '```text\n02_protocol/fenced.md#rule\n```\n',
        'example.py': '02_protocol/code.md#rule',
    }
    assert link_issues(files) == [
        ('README.md', '02_protocol/omitted.md#rule', 'target outside export'),
    ]


def test_export_excludes_all_private_documentation_and_handovers():
    paths = export_files(ROOT)
    assert all(not p.startswith('docs/') for p in paths)
    assert all(not p.startswith('v03_') for p in paths)
    assert set(PUBLIC_PATHS) == {'.gitignore', '.gitattributes', '.github/', 'AGENTS.md', 'CONTEXT.md', 'CONTRIBUTING.md', 'LICENSE', 'README.md', 'FIRST-WIN.md', 'pyproject.toml', '02_protocol/', '06_evaluations/', 'src/', 'tests/'}


def test_current_entry_instructions_match_distribution_version():
    text = (ROOT / "README.md").read_text()
    assert f"Edition v{VERSION}" in text
    assert f"[v{VERSION} release]" in text
    assert set(re.findall(r"releases/tag/v(\d+\.\d+\.\d+)", text)) == {VERSION}
    assert set(re.findall(r"impacts_protocol-(\d+\.\d+\.\d+)-py3-none-any\.whl", text)) == {VERSION}
    assert set(re.findall(r"Edition v(\d+\.\d+\.\d+)", text)) == {VERSION}
    assert set(re.findall(r"\[v(\d+\.\d+\.\d+) release\]", text)) == {VERSION}
    lower_text = text.lower()
    checksum_recipe = next(
        section.lower()
        for section in text.split("\n\n")
        if "shasum -a 256 -c sha256sums" in section.lower()
    )
    publication = "published immutable release"
    stale_terms = (
        f"candidate v{VERSION}",
        f"v{VERSION} candidate",
        "candidate wheel",
        "once available",
        "until publication",
    )
    release_intro = next(
        section.lower()
        for section in text.split("\n\n")
        if f"releases/tag/v{VERSION}" in section
    )
    assert publication in release_intro
    assert not any(term in lower_text for term in stale_terms)
    assert publication in checksum_recipe
    assert checksum_recipe.index("sha256sums") < checksum_recipe.index(
        "python -m pip install"
    )
    assert checksum_recipe.index("sha256sums") < checksum_recipe.index(
        f"impacts_protocol-{VERSION}-py3-none-any.whl"
    )
    for term in ("wheel", "complete source archive", "`sha256sums`", "every listed asset", "sha256sum -c sha256sums"):
        assert term in checksum_recipe


def test_readme_minimal_pipeline_snippet_validates_and_renders_plan(tmp_path):
    from impacts_protocol import validate
    from impacts_protocol.view import selection

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("<summary>Minimal delivery pipeline (3 pipeline files + root router)</summary>", 1)[1]
    section = section.split("</details>", 1)[0]
    files = re.findall(r"^`([^`\n]+)`\n\n```markdown\n(.*?)^```$", section, re.M | re.S)
    assert [name for name, _ in files] == [
        "CONTEXT.md", "delivery/CONTEXT.md", "delivery/brief/CONTEXT.md", "delivery/brief/01-draft.md",
    ]
    demo = tmp_path / "demo"
    for name, body in files:
        path = demo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    report = validate(demo, preview_pin=False)
    assert report.valid, report.issues
    assert report.workspace_judged
    assert report.issues == ()
    assert len(report.plans) == 1
    step, = report.plans[0]["steps"]
    assert step["outputs"] == ["Draft brief"]
    assert step["outcomes"] == ["ready", "needs-input"]
    subprocess.run(["git", "init", "-q", str(demo)], check=True)
    assert selection.workspace_site(demo)["index.html"]["plans"] == list(report.plans)


def test_tag_workflow_separates_read_only_build_from_publication():
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    assert 'tags:\n      - "v*"' in workflow
    assert "workflow_dispatch:" in workflow
    build = workflow[workflow.index("  build:\n") : workflow.index("  publish:\n")]
    publish = workflow[workflow.index("  publish:\n") : workflow.index("  publish-pypi:\n")]
    publish_pypi = workflow[workflow.index("  publish-pypi:\n") :]
    assert "contents: read" in build
    assert "contents: write" not in build
    assert "timeout-minutes: 45" in build
    assert build.count('--no-build-isolation -e ".[test]"') == 2
    assert "pip install" in build
    assert "actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a" in build
    assert "retention-days: 1" not in workflow
    assert workflow.count("retention-days: 7") == 3
    assert workflow.count("ref: refs/tags/${{ env.RELEASE_TAG }}") == 4
    assert "contents: write" in publish
    assert "pip install" not in publish
    assert "python -m build" not in publish
    assert "actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c" in publish
    assert "git cat-file -t" in workflow
    assert "git merge-base --is-ancestor HEAD refs/remotes/origin/main" in workflow
    assert "Expected zero or one Release" in publish
    assert "already_published=true" in publish
    assert "https://uploads.github.com/repos/${GITHUB_REPOSITORY}/releases/${RELEASE_ID}/assets" in publish
    assert "--hostname" not in publish
    assert "python3 -c 'import sys; assert sys.version_info >= (3, 11)'" in publish
    assert "\n          python " not in publish
    assert "--release-id" in workflow
    assert "--expect-draft" in workflow
    assert "--expect-published" in workflow
    assert "--await-propagation" in workflow

    replace_step = publish[
        publish.index("      - name: Replace draft assets with the checked set") :
        publish.index("      - name: Verify existing published Release (read-only)")
    ]
    readonly_step = publish[
        publish.index("      - name: Verify existing published Release (read-only)") :
        publish.index("      - name: Verify draft, publish by ID, then verify public Release")
    ]
    publish_step = publish[
        publish.index("      - name: Verify draft, publish by ID, then verify public Release") :
    ]
    assert "if: steps.draft.outputs.already_published != 'true'" in replace_step
    assert "if: steps.draft.outputs.already_published == 'true'" in readonly_step
    assert "if: steps.draft.outputs.already_published != 'true'" in publish_step
    assert "gh api" not in readonly_step
    assert "release_guard.py live" in readonly_step
    assert "--expect-published" in readonly_step
    assert '--dist "${DIST_DIR}"' in readonly_step
    assert publish_step.count("--await-propagation") == 3

    body_patch = publish.index("gh api --method PATCH")
    body_response_check = publish.index(".tag_name == $tag and .draft == true", body_patch)
    draft_recheck = publish.index("release_guard.py live", body_response_check)
    publish_by_id = publish.index("gh api --method PATCH", draft_recheck)
    final_verify = publish.rindex("release_guard.py live")
    assert body_patch < body_response_check < draft_recheck < publish_by_id < final_verify
    assert '--release-id "${RELEASE_ID}" --expect-draft' in publish[draft_recheck:publish_by_id]
    assert "--await-propagation" in publish[draft_recheck:publish_by_id]
    assert '-f tag_name="${RELEASE_TAG}" -F draft=false' in publish[publish_by_id:final_verify]
    assert "--expect-published" in publish[final_verify:]
    assert "--await-propagation" in publish[final_verify:]
    assert "--token" not in publish
    assert "needs: [build, publish]" in publish_pypi
    assert "id-token: write" in publish_pypi
    assert workflow.count("id-token: write") == 1
    assert "contents: read" in publish_pypi
    for forbidden in ("contents: write", "pip install", "python -m build", "password:", "PYPI_API_TOKEN",
                      "-source.tar.gz"):
        assert forbidden not in publish_pypi
    assert "PYPI_DIR: pypi-dist" in publish_pypi
    assert "packages-dir: pypi-dist/" in publish_pypi
    assert "skip-existing:" not in publish_pypi
    source = publish_pypi.index("release_guard.py source")
    artifacts = publish_pypi.index("release_guard.py artifacts")
    stage = publish_pypi.index('cp "${DIST_DIR}/impacts_protocol-${version}-py3-none-any.whl" "${PYPI_DIR}/"')
    count = publish_pypi.index('test "$(ls -1 "${PYPI_DIR}" | wc -l)" -eq 1')
    staged_dir = publish_pypi.index('cd "${PYPI_DIR}"')
    checksum = publish_pypi.index('''awk -v wheel="impacts_protocol-${version}-py3-none-any.whl" '$2 == wheel' "../${DIST_DIR}/SHA256SUMS" | sha256sum --check --strict -''')
    upload = publish_pypi.index("pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086")
    assert source < artifacts < stage < count < staged_dir < checksum < upload


@pytest.mark.parametrize(
    ("response_tag", "published"),
    [("v0.3.19", True), ("untagged-48312c7106a2a0522ebc", False)],
)
def test_draft_tag_response_gates_publication(tmp_path, response_tag, published):
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("release workflow shell check requires bash")
    if shutil.which("jq") is None:
        pytest.skip("release workflow shell check requires jq")

    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    step = workflow[workflow.index("      - name: Verify draft, publish by ID, then verify public Release") :]
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])
    body_patch = script.index("gh api --method PATCH")
    final_verify = script.rindex("python3 .github/scripts/release_guard.py live")
    transaction = "set -euo pipefail\n" + script[body_patch:final_verify]

    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    gh = stub_bin / "gh"
    gh.write_text("""#!/bin/sh
input=""
while [ "$#" -gt 0 ]; do
  if [ "$1" = "--input" ]; then
    input="$2"
    shift 2
  else
    shift
  fi
done
if [ -n "$input" ]; then
  cp "$input" "$PATCH_CAPTURE"
  printf '{"tag_name":"%s","draft":true,"body":"workflow evidence"}\\n' "$PATCH_RESPONSE_TAG"
else
  touch "$PUBLISH_MARKER"
  printf '{"tag_name":"%s","draft":false}\\n' "$RELEASE_TAG"
fi
""")
    python3 = stub_bin / "python3"
    python3.write_text("#!/bin/sh\nexit 0\n")
    for executable in (gh, python3):
        executable.chmod(0o755)

    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    patch_capture = tmp_path / "observed-patch.json"
    (runner_temp / "release-notes-patch.json").write_text(
        '{"tag_name":"v0.3.19","body":"workflow evidence"}\n'
    )
    publish_marker = tmp_path / "published"
    env = os.environ.copy()
    env.update({
        "PATH": os.pathsep.join((str(stub_bin), env.get("PATH", ""))),
        "RELEASE_TAG": "v0.3.19",
        "RELEASE_ID": "397359181",
        "RUNNER_TEMP": str(runner_temp),
        "GITHUB_REPOSITORY": "example/protocol",
        "DIST_DIR": "release-dist",
        "PATCH_RESPONSE_TAG": response_tag,
        "PATCH_CAPTURE": str(patch_capture),
        "PUBLISH_MARKER": str(publish_marker),
    })
    result = subprocess.run(
        [bash, "-e", "-c", transaction],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )

    assert (result.returncode == 0) is published, result.stdout + result.stderr
    assert publish_marker.exists() is published
    assert '"tag_name":"v0.3.19"' in patch_capture.read_text()


@pytest.mark.parametrize(
    ("draft_state", "expected_already_published"),
    [("false", "true"), ("true", "false")],
)
def test_draft_step_emits_already_published_without_mutating_existing_release(
    tmp_path, draft_state, expected_already_published
):
    bash = shutil.which("bash")
    if bash is None or shutil.which("jq") is None:
        pytest.skip("release workflow shell check requires bash and jq")

    workflow = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    step = workflow[
        workflow.index("      - name: Create or reuse exactly one hidden draft") :
        workflow.index("      - name: Replace draft assets with the checked set")
    ]
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])

    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    mutated = tmp_path / "mutated"
    gh = stub_bin / "gh"
    gh.write_text(f"""#!/bin/sh
for arg in "$@"; do
  if [ "$arg" = "POST" ] || [ "$arg" = "PATCH" ] || [ "$arg" = "DELETE" ]; then
    touch "{mutated}"
    exit 99
  fi
done
printf '[[{{"id": 424242, "tag_name": "v0.13.1", "draft": {draft_state}}}]]\\n'
""")
    gh.chmod(0o755)

    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir()
    github_output = tmp_path / "github-output.txt"
    env = os.environ.copy()
    env.update({
        "PATH": os.pathsep.join((str(stub_bin), env.get("PATH", ""))),
        "RELEASE_TAG": "v0.13.1",
        "GITHUB_REPOSITORY": "example/protocol",
        "RUNNER_TEMP": str(runner_temp),
        "GITHUB_OUTPUT": str(github_output),
    })
    result = subprocess.run(
        [bash, "-e", "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not mutated.exists()
    outputs = dict(
        line.split("=", 1) for line in github_output.read_text(encoding="utf-8").splitlines()
    )
    assert outputs == {
        "release_id": "424242",
        "already_published": expected_already_published,
    }


def test_push_and_manual_runs_share_one_concurrency_key_per_tag():
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    group = next(line.strip() for line in workflow.splitlines() if line.strip().startswith("group:"))
    assert "github.ref_name" in group
    assert "inputs.version" in group
    assert "github.ref ||" not in group


def test_release_guard_verifies_exact_wheel_members_against_head(tmp_path):
    if not (ROOT / ".git").exists() or shutil.which("git") is None:
        pytest.skip("wheel-member check against HEAD requires a Git checkout")
    path = ROOT / ".github/scripts/release_guard.py"
    spec = importlib.util.spec_from_file_location("release_guard_wheel_check", path)
    assert spec and spec.loader
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)

    tag = f"v{VERSION}"
    wheel_name, source_name, checksum_name = guard.expected_assets(VERSION)
    dist = tmp_path / "dist"
    dist.mkdir()
    source_archive = dist / source_name
    subprocess.run(
        [
            "git",
            "archive",
            "--format=tar.gz",
            f"--prefix=impacts-protokoll-{VERSION}/",
            "HEAD",
            f"--output={source_archive}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )

    extract_root = tmp_path / "extract"
    extract_root.mkdir()
    with tarfile.open(source_archive, "r:gz") as archive:
        archive.extractall(extract_root, filter="data")
    checkout = extract_root / f"impacts-protokoll-{VERSION}"

    def git(*args):
        subprocess.run(["git", *args], cwd=checkout, check=True, capture_output=True)

    git("init", "--quiet")
    git("config", "user.name", "Release Guard Test")
    git("config", "user.email", "release-guard@example.invalid")
    git("add", "--all")
    git("commit", "--quiet", "-m", "head snapshot")

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--no-build-isolation",
            "--wheel-dir",
            str(dist),
            str(checkout),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    wheel_path = dist / wheel_name
    assert wheel_path.is_file()
    clean_wheel = wheel_path.read_bytes()

    def refresh_checksums():
        (dist / checksum_name).write_text(
            f"{guard.file_sha256(wheel_path)}  {wheel_name}\n"
            f"{guard.file_sha256(source_archive)}  {source_name}\n",
            encoding="utf-8",
        )

    def rewrite_wheel(*, drop=None, add=None, tamper=None):
        src_wheel = tmp_path / "clean.whl"
        src_wheel.write_bytes(clean_wheel)
        with zipfile.ZipFile(src_wheel, "r") as reader, zipfile.ZipFile(wheel_path, "w") as writer:
            for info in reader.infolist():
                if info.filename == drop:
                    continue
                data = reader.read(info.filename)
                if tamper and info.filename == tamper[0]:
                    data = tamper[1]
                writer.writestr(info, data)
            if add is not None:
                writer.writestr(add[0], add[1])
        refresh_checksums()

    refresh_checksums()
    assert guard.verify_artifacts(checkout, dist, tag) == VERSION

    rewrite_wheel(drop=f"impacts_protocol-{VERSION}.dist-info/entry_points.txt")
    with pytest.raises(guard.ReleaseGuardError, match="entry_points.txt"):
        guard.verify_artifacts(checkout, dist, tag)

    for zombie in (
        "impacts_protocol/schemas/delta.schema.json",
        "impacts_protocol/evidence.py",
    ):
        rewrite_wheel(add=(zombie, b"zombie\n"))
        with pytest.raises(guard.ReleaseGuardError, match="Unexpected wheel member"):
            guard.verify_artifacts(checkout, dist, tag)

    rewrite_wheel(drop="impacts_protocol/view/page.html")
    with pytest.raises(guard.ReleaseGuardError, match="omits expected members"):
        guard.verify_artifacts(checkout, dist, tag)

    rewrite_wheel(tamper=("impacts_protocol/version.py", b"VERSION = '0.0.0'\n"))
    with pytest.raises(guard.ReleaseGuardError, match="differs from tracked checkout"):
        guard.verify_artifacts(checkout, dist, tag)


def test_live_current_release_contains_required_assets():
    if os.environ.get("IMPACTS_LIVE_RELEASE_CHECK") != "1":
        pytest.skip("set IMPACTS_LIVE_RELEASE_CHECK=1 for the GitHub integration check")
    path = ROOT / ".github/scripts/release_guard.py"
    spec = importlib.util.spec_from_file_location("release_guard_live", path)
    assert spec and spec.loader
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    payload = guard.fetch_release(
        guard.REPOSITORY, f"v{VERSION}", os.environ.get("GITHUB_TOKEN")
    )
    guard.verify_release_payload(payload, VERSION)
