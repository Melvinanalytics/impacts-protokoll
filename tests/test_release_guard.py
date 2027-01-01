import hashlib
import http.client
import importlib.util
import io
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tarfile
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
GUARD_PATH = ROOT / ".github/scripts/release_guard.py"
SPEC = importlib.util.spec_from_file_location("release_guard", GUARD_PATH)
assert SPEC and SPEC.loader
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def test_current_source_claims_match_current_tag(tmp_path):
    paths = {
        "pyproject.toml",
        *guard.DOC_PATHS,
        *(relative for relative, _ in guard.PINNED_VERSION_FILES),
    }
    paths.update(path for pair in guard.PAIRS for path in pair)
    for relative in paths:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / relative).read_bytes())
    for source, target in guard.PAIRS:
        path = tmp_path / target
        path.write_text(guard.MARKER.sub(
            f"<!-- Translation source: {source}; sha256: {guard.file_sha256(tmp_path / source)} -->",
            path.read_text(encoding="utf-8"),
        ), encoding="utf-8")
    version = guard.project_version(tmp_path)
    # Synthetic final notes: the real section may still be a draft on a release branch.
    (tmp_path / "CONTRIBUTING.md").write_text(f"### v{version}\n\nSynthetic final notes.\n")
    assert guard.verify_source_claims(tmp_path, f"v{version}") == version
    source, _ = guard.PAIRS[0]
    with (tmp_path / source).open("a", encoding="utf-8") as handle:
        handle.write("\nChanged rule.\n")
    with pytest.raises(guard.ReleaseGuardError, match="Stale translations"):
        guard.verify_source_claims(tmp_path, f"v{version}")


def _release_source(tmp_path, notes):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0.9.1"\n')
    for relative in guard.DOC_PATHS:
        (tmp_path / relative).write_text(
            "Edition-v0.9.1_Open_Beta Edition v0.9.1 "
            "[v0.9.1 release](https://example.invalid/releases/tag/v0.9.1) "
            "impacts_protocol-0.9.1-py3-none-any.whl\n"
            "protocol: v0.9.1\n"
        )
    (tmp_path / "FIRST-WIN.md").write_text("protocol: v0.9.1\n")
    for svg in (".github/assets/architecture-light.svg", ".github/assets/architecture-dark.svg"):
        path = tmp_path / svg
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("<svg>pin: v0.9.1</svg>\n")
    for source, target in guard.PAIRS:
        (tmp_path / source).parent.mkdir(parents=True, exist_ok=True)
        pinned = source in ("02_protocol/templates/workspace.md", "02_protocol/templates/case.md")
        if pinned:
            (tmp_path / source).write_text("---\nprotocol: v0.9.1\n---\nSynthetic source\n")
        else:
            (tmp_path / source).write_text("Synthetic source\n")
        (tmp_path / target).parent.mkdir(parents=True, exist_ok=True)
        mirror_head = "---\nprotocol: v0.9.1\n---\n\n" if pinned else ""
        (tmp_path / target).write_text(
            f"{mirror_head}<!-- Translation source: {source}; sha256: {guard.file_sha256(tmp_path / source)} -->\n"
        )
    (tmp_path / "CONTRIBUTING.md").write_text(notes)


@pytest.mark.parametrize(
    ("relative", "old", "new"),
    [
        ("FIRST-WIN.md", "protocol: v0.9.1", "protocol: v0.9.0"),
        ("02_protocol/templates/workspace.md", "protocol: v0.9.1", "protocol: v0.9.0"),
        ("02_protocol/templates/de/workspace.md", "protocol: v0.9.1", "protocol: v0.9.0"),
        ("02_protocol/templates/case.md", "protocol: v0.9.1", "protocol: v0.9.0"),
        ("02_protocol/templates/de/case.md", "protocol: v0.9.1", "protocol: v0.9.0"),
        (".github/assets/architecture-light.svg", "pin: v0.9.1", "pin: v0.9.0"),
        (".github/assets/architecture-dark.svg", "pin: v0.9.1", "pin: v0.9.0"),
        ("README.md", "Edition-v0.9.1_", "Edition-v0.9.0_"),
        ("README.md", "protocol: v0.9.1", "protocol: v0.9.0"),
    ],
)
def test_source_claims_reject_drift_across_every_versioned_surface(tmp_path, relative, old, new):
    _release_source(tmp_path, "# Contributing\n\n### v0.9.1\n\nSynthetic final notes.\n")
    target_path = tmp_path / relative
    target_path.write_text(target_path.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
    # Refresh DE mirror digest if we mutated a translated template so the pin check itself must fire.
    for source, mirror in guard.PAIRS:
        if source == relative:
            mirror_text = (tmp_path / mirror).read_text(encoding="utf-8")
            (tmp_path / mirror).write_text(
                guard.MARKER.sub(
                    f"<!-- Translation source: {source}; sha256: {guard.file_sha256(tmp_path / source)} -->",
                    mirror_text,
                ),
                encoding="utf-8",
            )
    with pytest.raises(guard.ReleaseGuardError, match=relative):
        guard.verify_source_claims(tmp_path, "v0.9.1")


def test_verify_generated_roots_checks_both_languages():
    guard.verify_generated_roots(ROOT, guard.project_version(ROOT))


@pytest.mark.parametrize("section", [
    "### v0.9.1 (Draft)\n\nSynthetic change.",
    "### v0.9.1 (Entwurf)\n\nSynthetic change.",
    "### v0.9.1\n\nSynthetic change.\n__Draft__ until checked.",
    *[f"### v0.9.1\n\n{intro}" for intro in (
        "Draft, not released. Synthetic change.", "DRAFT. Synthetic change.",
        "draft, not released. Synthetic change.", "**Draft:** synthetic change.",
    )],
    *[f"### v0.9.1\n\nSynthetic change.\n\n{line}" for line in (
        "Status: draft", "**Status:** Draft",
        "*Draft*", "> Draft", "- Draft", "Status: Draft – do not publish",
        "Entwurf, nicht veröffentlicht.", "**Status:** Entwurf",
    )],
])
def test_unfinished_release_is_refused_in_heading_intro_or_later_status(tmp_path, section):
    _release_source(tmp_path, f"# Contributing\n\n{section}\n\n### v0.9.0\n\nOld.\n")
    with pytest.raises(guard.ReleaseGuardError, match="CONTRIBUTING.md section v0.9.1 is marked Draft"):
        guard.verify_source_claims(tmp_path, "v0.9.1")


def test_empty_release_section_is_refused(tmp_path):
    _release_source(tmp_path, "# Contributing\n\n### v0.9.1\n\n### v0.9.0\n\nOld.\n")
    with pytest.raises(guard.ReleaseGuardError, match="section v0.9.1 is empty"):
        guard.verify_source_claims(tmp_path, "v0.9.1")


def test_missing_release_section_is_refused(tmp_path):
    _release_source(tmp_path, "# Contributing\n\n### v0.9.0\n\nOld.\n")
    with pytest.raises(guard.ReleaseGuardError, match="has no section v0.9.1"):
        guard.verify_source_claims(tmp_path, "v0.9.1")


def test_ordinary_draft_prose_later_in_the_section_passes(tmp_path):
    _release_source(tmp_path, "# Contributing\n\n### v0.9.1\n\nSynthetic change.\n\n- Draft Releases stay hidden until checked.\n")
    assert guard.verify_source_claims(tmp_path, "v0.9.1") == "0.9.1"


def test_guard_and_release_body_read_the_same_section(tmp_path):
    spec = importlib.util.spec_from_file_location("test_evidence_for_guard", ROOT / ".github/scripts/test_evidence.py")
    evidence = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evidence)
    _release_source(tmp_path, "### v0.9.1 (synthetic)\n\nBody line.\n\n#### Detail\n\nFix.\n\n### v0.9.0\n\nDraft.\n")
    assert guard.verify_source_claims(tmp_path, "v0.9.1") == "0.9.1"
    assert evidence.release_scope(tmp_path, "v0.9.1") == "## Changes in v0.9.1\n\nBody line.\n\n#### Detail\n\nFix."


def test_final_release_notes_pass_even_when_an_older_section_says_draft(tmp_path):
    _release_source(tmp_path, "# Contributing\n\n### v0.9.1\n\nSynthetic change; the offer draft stays internal.\n\n### v0.9.0\n\nDraft, not released.\n")
    assert guard.verify_source_claims(tmp_path, "v0.9.1") == "0.9.1"


@pytest.mark.parametrize(
    "text",
    [
        "Edition v0.3.8 [v0.3.8 release](https://example.invalid/releases/tag/v0.3.8) impacts_protocol-0.3.8-py3-none-any.whl",
        "Ausgabe v0.3.8 [Releases v0.3.8](https://example.invalid/releases/tag/v0.3.8) impacts_protocol-0.3.8-py3-none-any.whl",
    ],
)
def test_visible_edition_and_release_link_versions_are_checked(text):
    text += " git clone --branch v0.3.8 example"
    assert guard.doc_versions(text) == {"0.3.8"}
    # A mismatch in any single displayed identity must be visible to the guard.
    for prefix in ("Edition v" if "Edition" in text else "Ausgabe v",
                   "[v" if "[v" in text else "[Releases v", "releases/tag/v",
                   "impacts_protocol-", "git clone --branch v"):
        changed = text.replace(prefix + "0.3.8", prefix + "9.9.9")
        assert guard.doc_versions(changed) == {"0.3.8", "9.9.9"}, prefix


@pytest.mark.parametrize("tag", ["0.3.8", "v0.3", "vnext", "v0.3.8-rc1"])
def test_release_tag_is_a_stable_semantic_version(tag):
    with pytest.raises(guard.ReleaseGuardError):
        guard.version_from_tag(tag)


def test_checksum_file_accepts_only_flat_sha256_entries(tmp_path):
    checksum = tmp_path / "SHA256SUMS"
    checksum.write_text(f"{'0' * 64}  source.tar.gz\n{'1' * 64}  wheel.whl\n")
    assert guard.checksum_entries(checksum) == [
        ("0" * 64, "source.tar.gz"),
        ("1" * 64, "wheel.whl"),
    ]
    checksum.write_text(f"{'0' * 64}  nested/source.tar.gz\n")
    with pytest.raises(guard.ReleaseGuardError):
        guard.checksum_entries(checksum)


def test_wheel_checks_headers_separately_from_description_and_contents(tmp_path):
    wheel = tmp_path / "example.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("impacts_protocol-0.3.8.dist-info/METADATA",
                         "Name: impacts-protocol\r\nVersion: 0.3.8\r\n\r\nVersion: 0.3.7\r\n")
        archive.writestr("impacts_protocol-0.3.8.dist-info/entry_points.txt",
                         "[console_scripts]\nimpacts = impacts_protocol.cli:main\n")
        archive.writestr("impacts_protocol/cli.py", "first")
    guard.verify_wheel_version(wheel, "0.3.8")
    with pytest.raises(guard.ReleaseGuardError):
        guard.verify_wheel_version(wheel, "0.3.7")
    with zipfile.ZipFile(wheel, "a") as archive, pytest.warns(UserWarning):
        archive.writestr("impacts_protocol/cli.py", "second")
    with pytest.raises(guard.ReleaseGuardError, match="Duplicate wheel member"):
        guard.verify_wheel_version(wheel, "0.3.8")


@pytest.mark.parametrize("entries", [
    None,
    "[console_scripts]\nimpacts = impacts_protocol.cli:other\n",
    "[gui_scripts]\nimpacts = impacts_protocol.cli:main\n",
    "[DEFAULT]\nimpacts = impacts_protocol.cli:main\n[console_scripts]\n",
])
def test_wheel_requires_impacts_console_script(tmp_path, entries):
    wheel = tmp_path / "example.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("impacts_protocol-0.3.8.dist-info/METADATA", "Name: impacts-protocol\nVersion: 0.3.8\n")
        if entries is not None:
            archive.writestr("impacts_protocol-0.3.8.dist-info/entry_points.txt", entries)
    with pytest.raises(guard.ReleaseGuardError, match="entry_points.txt"):
        guard.verify_wheel_version(wheel, "0.3.8")


@pytest.mark.parametrize("headers", [
    "Name: impacts-protocol\nVersion: 0.3.7\n",
    "Name: impacts-protocol\nVersion: 0.3.7\n\nVersion: 0.3.8\n",
    "Name: impacts-protocol\nVersion: 0.3.7\nVersion: 0.3.8\n",
    "Name: other-project\nVersion: 0.3.8\n",
])
def test_wheel_identity_requires_unique_matching_headers(tmp_path, headers):
    wheel = tmp_path / "example.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("impacts_protocol-0.3.8.dist-info/METADATA", headers)
    with pytest.raises(guard.ReleaseGuardError):
        guard.verify_wheel_version(wheel, "0.3.8")


def test_git_source_archive_preserves_non_ascii_and_control_character_paths(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    files = {
        "plain.txt": b"plain content\n",
        "input/ä.txt": "naïve content\n".encode("utf-8"),
        "input/tab\tname.txt": b"tab path\n",
        "input/line\nbreak.txt": b"newline path\n",
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    git("init", "--quiet")
    git("config", "user.name", "Release Guard Test")
    git("config", "user.email", "release-guard@example.invalid")
    git("add", "--all")
    git("commit", "--quiet", "-m", "source fixture")

    expected_files = set(files)
    assert guard.tracked_files(root) == expected_files

    prefix = "impacts-protokoll-9.8.7/"
    source_archive = tmp_path / "source.tar.gz"
    subprocess.run(
        [
            "git", "archive", "--format=tar.gz", f"--prefix={prefix}", "HEAD",
            f"--output={source_archive}",
        ],
        cwd=root,
        check=True,
        capture_output=True,
    )
    guard.verify_source_archive(root, source_archive, "9.8.7")

    def rewrite_archive(destination, transform, extra_member=None):
        with tarfile.open(source_archive, "r:gz") as source:
            members = []
            for member in source.getmembers():
                body = source.extractfile(member)
                content = body.read() if body is not None else None
                replacement = transform(member, content)
                if replacement is not None:
                    members.append(replacement)
        if extra_member is not None:
            members.append(extra_member)
        with tarfile.open(destination, "w:gz", encoding="utf-8") as output:
            for member, content in members:
                if content is not None:
                    member.size = len(content)
                output.addfile(member, io.BytesIO(content) if content is not None else None)

    missing_archive = tmp_path / "missing.tar.gz"
    rewrite_archive(
        missing_archive,
        lambda member, content: None
        if member.name == f"{prefix}input/ä.txt"
        else (member, content),
    )
    with pytest.raises(guard.ReleaseGuardError, match="omits tracked files"):
        guard.verify_source_archive(root, missing_archive, "9.8.7")

    extra_archive = tmp_path / "extra.tar.gz"
    extra_content = b"unexpected\n"
    extra_member = tarfile.TarInfo(f"{prefix}unexpected.txt")
    extra_member.size = len(extra_content)
    rewrite_archive(
        extra_archive,
        lambda member, content: (member, content),
        extra_member=(extra_member, extra_content),
    )
    with pytest.raises(guard.ReleaseGuardError, match="Unexpected source member"):
        guard.verify_source_archive(root, extra_archive, "9.8.7")

    tampered_archive = tmp_path / "tampered.tar.gz"
    rewrite_archive(
        tampered_archive,
        lambda member, content: (
            member,
            b"tampered\n" if member.name == f"{prefix}plain.txt" else content,
        ),
    )
    with pytest.raises(guard.ReleaseGuardError, match="differs from tagged checkout"):
        guard.verify_source_archive(root, tampered_archive, "9.8.7")


    duplicate = tmp_path / "duplicate.tar.gz"
    rewrite_archive(
        duplicate, lambda member, content: (member, content),
        extra_member=(tarfile.TarInfo(f"{prefix}plain.txt"), files["plain.txt"]),
    )
    with pytest.raises(guard.ReleaseGuardError, match="Duplicate source member"):
        guard.verify_source_archive(root, duplicate, "9.8.7")


ASSETS = ("impacts_protocol-0.3.8-py3-none-any.whl", "impacts-protokoll-0.3.8-source.tar.gz", "SHA256SUMS")


def release_payload(*, draft=False, tag="v0.3.8"):
    assets = [{"name": name, "digest": "sha256:" + hashlib.sha256(name.encode()).hexdigest()} for name in ASSETS]
    return {"tag_name": tag, "draft": draft, "assets": assets}


def test_remote_release_requires_exactly_the_reviewed_assets_in_any_order(tmp_path):
    for name in ASSETS:
        (tmp_path / name).write_bytes(name.encode())
    assets = release_payload()["assets"]
    wrong = dict(assets[0], digest="sha256:" + "0" * 64)

    def verify(rows):
        guard.verify_release_payload(
            {"tag_name": "v0.3.8", "draft": True, "assets": rows}, "0.3.8", tmp_path,
            require_exact=True, require_digests=True, expected_tag="v0.3.8", expected_draft=True,
        )

    verify(assets[::-1])
    for broken in (assets[:-1], [wrong, *assets[1:]], [*assets, {"name": "extra"}],
                   [wrong, *assets], [*assets, wrong], [*assets, assets[0]], [*assets, None], None):
        with pytest.raises(guard.ReleaseGuardError):
            verify(broken)


def test_draft_release_is_resolved_by_id_when_published_tag_endpoint_is_404(monkeypatch):
    payload = release_payload(draft=True)

    def fake_urlopen(request, timeout):
        assert timeout == 20
        if request.full_url.endswith("/releases/tags/v0.3.8"):
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)
        assert request.full_url.endswith("/releases/12345")
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(guard, "urlopen", fake_urlopen)
    with pytest.raises(guard.ReleaseGuardError, match="HTTP 404"):
        guard.fetch_release("owner/repo", "v0.3.8", "token")
    draft = guard.fetch_release_by_id("owner/repo", 12345, "token")
    guard.verify_release_payload(
        draft,
        "0.3.8",
        expected_tag="v0.3.8",
        expected_draft=True,
    )
    guard.verify_live_release(
        "owner/repo",
        "v0.3.8",
        "token",
        None,
        retries=1,
        release_id=12345,
        expected_draft=True,
    )


def lookups(monkeypatch, *responses):
    """Supply only the expected attempts. Any further request fails the test."""
    lookup = Mock(side_effect=[io.BytesIO(r) if isinstance(r, bytes) else r for r in responses])
    sleeps = []
    monkeypatch.setattr(guard, "urlopen", lookup)
    monkeypatch.setattr(guard.time, "sleep", sleeps.append)
    return lookup, sleeps


@pytest.mark.parametrize("first", [
    URLError("dns"), TimeoutError("timeout"), http.client.RemoteDisconnected("closed"),
    ConnectionResetError("reset"), ssl.SSLError("tls"), ssl.SSLEOFError("tls-eof"),
    http.client.IncompleteRead(b'{"tag_name":', 1), b'{"tag_name":', b"not-json", b"\xff",
    *[pytest.param(HTTPError("https://example.invalid", code, "", {}, None), id=f"http-{code}")
      for code in (408, 500, 502, 503, 504)],
])
def test_release_lookup_retries_transient_failures(monkeypatch, first):
    lookup, sleeps = lookups(monkeypatch, first, json.dumps(release_payload()).encode())
    guard.verify_live_release("owner/repo", "v0.3.8", None, None, retries=2)
    assert lookup.call_count == 2 and sleeps == [5]


@pytest.mark.parametrize(("response", "error"), [
    *[(body, "not an object") for body in (b"[]", b"null", b'"ok"')],
    *[(HTTPError("https://example.invalid", code, "", {}, None), f"HTTP {code}")
      for code in (401, 403, 404, 422, 429)],
    (HTTPError("https://example.invalid", 503, "", {"Retry-After": "60"}, None), "Retry-After"),
    (ssl.SSLCertVerificationError(1, "certificate verify failed"), "certificate"),
    (URLError(ssl.SSLCertVerificationError(1, "certificate verify failed")), "certificate"),
    (json.dumps(release_payload(tag="v0.3.9")).encode(), "Release tag"),
])
def test_release_lookup_stops_on_terminal_failures(monkeypatch, response, error):
    lookup, sleeps = lookups(monkeypatch, response)
    with pytest.raises(guard.ReleaseGuardError, match=error):
        guard.verify_live_release("owner/repo", "v0.3.8", None, None, retries=3)
    assert lookup.call_count == 1 and not sleeps


def test_live_release_fails_closed_after_transport_retries(monkeypatch):
    lookup, sleeps = lookups(monkeypatch, TimeoutError("timeout"), http.client.RemoteDisconnected("closed"))
    with pytest.raises(guard.ReleaseGuardError, match="RemoteDisconnected"):
        guard.verify_live_release("owner/repo", "v0.3.8", None, None, retries=2)
    assert lookup.call_count == 2 and sleeps == [5]


def test_live_release_requires_at_least_one_attempt():
    with pytest.raises(guard.ReleaseGuardError, match="at least 1"):
        guard.verify_live_release(
            "owner/repo", "v0.3.8", None, None, retries=0
        )


def test_release_identity_and_draft_state_must_match():
    payload = release_payload()
    with pytest.raises(guard.ReleaseGuardError, match="draft state"):
        guard.verify_release_payload(
            payload,
            "0.3.8",
            expected_tag="v0.3.8",
            expected_draft=True,
        )
    with pytest.raises(guard.ReleaseGuardError, match="Release tag"):
        guard.verify_release_payload(
            payload,
            "0.3.8",
            expected_tag="v0.3.9",
        )


def test_live_command_reads_token_from_environment(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "environment-token")
    args = guard.parser().parse_args(["live", "--tag", "v0.3.8"])
    assert args.token == "environment-token"
    assert args.expect_draft is False
    assert args.expect_published is False
    assert args.await_propagation is False

    pub_args = guard.parser().parse_args(
        ["live", "--tag", "v0.3.8", "--expect-published", "--await-propagation"]
    )
    assert pub_args.expect_published is True
    assert pub_args.await_propagation is True

    with pytest.raises(SystemExit) as error:
        guard.parser().parse_args(
            ["live", "--tag", "v0.3.8", "--expect-draft", "--expect-published"]
        )
    assert error.value.code == 2


def test_await_propagation_retries_only_eventual_consistency_states(tmp_path, monkeypatch):
    for name in ASSETS:
        (tmp_path / name).write_bytes(name.encode())

    published = release_payload(draft=False)
    missing_asset = {**published, "assets": published["assets"][:-1]}
    null_digest = {
        **published,
        "assets": [
            {**published["assets"][0], "digest": None},
            *published["assets"][1:],
        ],
    }

    # (a) 404 on tag endpoint, (b) stale draft: true, (c) missing asset, (d) digest: null -> succeeds
    lookup, sleeps = lookups(
        monkeypatch,
        HTTPError("https://api.github.com/repos/o/r/releases/tags/v0.3.8", 404, "", {}, None),
        json.dumps(release_payload(draft=True)).encode(),
        json.dumps(missing_asset).encode(),
        json.dumps(null_digest).encode(),
        json.dumps(published).encode(),
    )
    guard.verify_live_release(
        "owner/repo",
        "v0.3.8",
        "token",
        tmp_path,
        retries=5,
        expected_draft=False,
        await_propagation=True,
    )
    assert lookup.call_count == 5
    assert sleeps == [5, 5, 5, 5]


@pytest.mark.parametrize(
    ("case", "release_id", "expected_draft", "error_match"),
    [
        ("wrong-digest", None, False, "Remote digest"),
        ("wrong-digest-with-null-sibling", None, False, "Remote digest"),
        ("extra-asset", None, False, "unexpected assets"),
        ("extra-asset-while-missing", None, False, "unexpected assets"),
        ("wrong-tag", None, False, "Release tag"),
        ("http-403", None, False, "HTTP 403"),
        ("http-404-by-id", 12345, True, "HTTP 404"),
        ("retry-after", None, False, "Retry-After"),
        ("ssl-cert", None, False, "certificate"),
        ("published-when-expect-draft", 12345, True, "draft state"),
    ],
)
def test_await_propagation_fails_fast_on_terminal_mismatches(
    tmp_path, monkeypatch, case, release_id, expected_draft, error_match
):
    for name in ASSETS:
        (tmp_path / name).write_bytes(name.encode())
    good = release_payload(draft=False)["assets"]
    wrong = {**good[0], "digest": "sha256:" + "0" * 64}
    null_second = {**good[1], "digest": None}

    responses = {
        "wrong-digest": json.dumps({"tag_name": "v0.3.8", "draft": False, "assets": [wrong, *good[1:]]}).encode(),
        "wrong-digest-with-null-sibling": json.dumps({"tag_name": "v0.3.8", "draft": False, "assets": [wrong, null_second, good[2]]}).encode(),
        "extra-asset": json.dumps({"tag_name": "v0.3.8", "draft": False, "assets": [*good, {"name": "extra.bin"}]}).encode(),
        "extra-asset-while-missing": json.dumps({"tag_name": "v0.3.8", "draft": False, "assets": [{"name": "extra.bin"}]}).encode(),
        "wrong-tag": json.dumps(release_payload(draft=False, tag="v0.3.9")).encode(),
        "http-403": HTTPError("https://api.github.com", 403, "", {}, None),
        "http-404-by-id": HTTPError("https://api.github.com/repos/o/r/releases/12345", 404, "", {}, None),
        "retry-after": HTTPError("https://api.github.com", 404, "", {"Retry-After": "30"}, None),
        "ssl-cert": ssl.SSLCertVerificationError(1, "certificate verify failed"),
        "published-when-expect-draft": json.dumps(release_payload(draft=False)).encode(),
    }
    lookup, sleeps = lookups(monkeypatch, responses[case])
    with pytest.raises(guard.ReleaseGuardError, match=error_match):
        guard.verify_live_release(
            "owner/repo",
            "v0.3.8",
            "token",
            tmp_path,
            retries=4,
            release_id=release_id,
            expected_draft=expected_draft,
            await_propagation=True,
        )
    assert lookup.call_count == 1
    assert sleeps == []


def test_dirty_working_tree_cannot_fool_artifact_verification(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _release_source(root, "# Contributing\n\n### v0.9.1\n\nSynthetic final notes.\n")
    (root / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[project]\nname = "impacts-protocol"\nversion = "0.9.1"\n\n'
        '[project.scripts]\nimpacts = "impacts_protocol.cli:main"\n\n'
        '[tool.setuptools]\npackage-dir = {"" = "src"}\npackages = ["impacts_protocol"]\n',
        encoding="utf-8",
    )
    pkg = root / "src" / "impacts_protocol"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('VERSION = "0.9.1"\n', encoding="utf-8")
    (pkg / "cli.py").write_text("def main():\n    return 0\n", encoding="utf-8")

    def git(*args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    git("init", "--quiet")
    git("config", "user.name", "Release Guard Test")
    git("config", "user.email", "release-guard@example.invalid")
    git("add", "--all")
    git("commit", "--quiet", "-m", "clean head")

    wheel_name, source_name, checksum_name = guard.expected_assets("0.9.1")
    dist = tmp_path / "dist"
    dist.mkdir()

    def write_wheel(code_bytes: bytes) -> None:
        with zipfile.ZipFile(dist / wheel_name, "w") as archive:
            archive.writestr(
                "impacts_protocol-0.9.1.dist-info/METADATA",
                "Name: impacts-protocol\nVersion: 0.9.1\n",
            )
            archive.writestr(
                "impacts_protocol-0.9.1.dist-info/entry_points.txt",
                "[console_scripts]\nimpacts = impacts_protocol.cli:main\n",
            )
            archive.writestr("impacts_protocol/__init__.py", code_bytes)
            archive.writestr("impacts_protocol/cli.py", b"def main():\n    return 0\n")

    def write_source_archive() -> None:
        subprocess.run(
            [
                "git",
                "archive",
                "--format=tar.gz",
                "--prefix=impacts-protokoll-0.9.1/",
                "HEAD",
                f"--output={dist / source_name}",
            ],
            cwd=root,
            check=True,
            capture_output=True,
        )

    def write_checksums() -> None:
        (dist / checksum_name).write_text(
            f"{guard.file_sha256(dist / wheel_name)}  {wheel_name}\n"
            f"{guard.file_sha256(dist / source_name)}  {source_name}\n",
            encoding="utf-8",
        )

    clean_bytes = b'VERSION = "0.9.1"\n'
    dirty_bytes = b'VERSION = "0.9.1-dirty"\n'
    write_wheel(clean_bytes)
    write_source_archive()
    write_checksums()
    assert guard.verify_artifacts(root, dist, "v0.9.1") == "0.9.1"

    # Dirty uncommitted edit on disk: clean HEAD artifacts MUST still pass.
    (pkg / "__init__.py").write_bytes(dirty_bytes)
    assert guard.verify_artifacts(root, dist, "v0.9.1") == "0.9.1"

    # A wheel built from the dirty working tree MUST fail against committed HEAD.
    write_wheel(dirty_bytes)
    write_checksums()
    with pytest.raises(guard.ReleaseGuardError, match="Wheel member differs"):
        guard.verify_artifacts(root, dist, "v0.9.1")

    # Restore clean wheel, tamper source archive to match dirty working tree -> MUST fail.
    write_wheel(clean_bytes)
    with tarfile.open(dist / source_name, "r:gz") as reader:
        members = []
        for member in reader.getmembers():
            body = reader.extractfile(member)
            data = body.read() if body is not None else None
            if member.name == "impacts-protokoll-0.9.1/src/impacts_protocol/__init__.py":
                data = dirty_bytes
                member.size = len(data)
            members.append((member, data))
    with tarfile.open(dist / source_name, "w:gz") as writer:
        for member, data in members:
            writer.addfile(member, io.BytesIO(data) if data is not None else None)
    write_checksums()
    with pytest.raises(guard.ReleaseGuardError, match="Source member differs"):
        guard.verify_artifacts(root, dist, "v0.9.1")


def _init_git(path: Path) -> None:
    subprocess.run(["git", "init", "--quiet"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Export Test"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "export@example.invalid"], cwd=path, check=True)


def _populate_public_source(source: Path) -> None:
    source.mkdir(parents=True, exist_ok=True)
    _init_git(source)
    for entry in guard.PUBLIC_PATHS:
        if entry.endswith("/"):
            target = source / entry / "keep.txt"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"allowlisted {entry}\n", encoding="utf-8")
        else:
            (source / entry).write_text(f"file {entry}\n", encoding="utf-8")
    (source / ".gitattributes").write_text("* -text\n", encoding="utf-8")
    (source / "06_evaluations" / "über.bin").write_bytes(b"\x00\xff\xfe\n")
    script = source / "src" / "run.sh"
    script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    script.chmod(0o755)
    # Private files outside PUBLIC_PATHS
    (source / "docs").mkdir()
    (source / "docs" / "private.md").write_text("private\n", encoding="utf-8")
    (source / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "--all"], cwd=source, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "source commit"], cwd=source, check=True)


def test_export_tree_preserves_modes_bytes_non_ascii_excludes_private_and_drops_ghosts(tmp_path):
    source = tmp_path / "source"
    dest = tmp_path / "public"
    _populate_public_source(source)
    dest.mkdir()
    _init_git(dest)
    (dest / "stale").mkdir()
    (dest / "stale" / "ghost.txt").write_text("ghost\n", encoding="utf-8")
    subprocess.run(["git", "add", "--all"], cwd=dest, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "old public"], cwd=dest, check=True)
    old_dest_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip()
    source_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()

    summary = guard.export_tree(source, "HEAD", dest)
    assert summary["source_commit"] == source_head
    assert summary["excluded_paths"] == ["docs", "uv.lock"]
    assert summary["exported_files"] == len(guard._tree_entries(source, source_head, guard.PUBLIC_PATHS))
    assert not (dest / "stale" / "ghost.txt").exists()
    assert not (dest / "uv.lock").exists()
    assert not (dest / "docs").exists()
    assert (dest / "06_evaluations" / "über.bin").read_bytes() == b"\x00\xff\xfe\n"
    staged = subprocess.check_output(["git", "ls-files", "-s", "-z"], cwd=dest)
    assert b"100755 " in staged and b"\tsrc/run.sh\x00" in staged
    # Never commits in dest and never modifies source.
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip() == old_dest_head
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=source) == b""

    # CLI export subcommand prints file count, tree OID, and excluded private paths.
    dest_cli = tmp_path / "public-cli"
    dest_cli.mkdir()
    _init_git(dest_cli)
    result = subprocess.run(
        [
            sys.executable,
            str(GUARD_PATH),
            "export",
            "--source",
            str(source),
            "--rev",
            source_head,
            "--dest",
            str(dest_cli),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert f"exported_files={summary['exported_files']}" in result.stdout
    assert f"tree_oid={summary['tree_oid']}" in result.stdout
    assert "excluded=docs, uv.lock" in result.stdout


def test_export_tree_refuses_dirty_same_non_git_missing_and_symlink_inputs(tmp_path):
    source = tmp_path / "source"
    _populate_public_source(source)

    with pytest.raises(guard.ReleaseGuardError, match="does not exist"):
        guard.export_tree(source, "HEAD", tmp_path / "missing")

    non_git = tmp_path / "plain"
    non_git.mkdir()
    with pytest.raises(guard.ReleaseGuardError):
        guard.export_tree(source, "HEAD", non_git)

    with pytest.raises(guard.ReleaseGuardError, match="separate Git repository"):
        guard.export_tree(source, "HEAD", source)

    dest = tmp_path / "public"
    dest.mkdir()
    _init_git(dest)
    (dest / "tracked.txt").write_text("clean\n", encoding="utf-8")
    subprocess.run(["git", "add", "--all"], cwd=dest, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "clean"], cwd=dest, check=True)

    # Dirty untracked file
    (dest / "untracked.txt").write_text("dirty\n", encoding="utf-8")
    with pytest.raises(guard.ReleaseGuardError, match="dirty"):
        guard.export_tree(source, "HEAD", dest)
    (dest / "untracked.txt").unlink()

    # Dirty tracked modification
    (dest / "tracked.txt").write_text("modified\n", encoding="utf-8")
    with pytest.raises(guard.ReleaseGuardError, match="dirty"):
        guard.export_tree(source, "HEAD", dest)
    (dest / "tracked.txt").write_text("clean\n", encoding="utf-8")

    # Symlink inside allowlisted source directory must be refused without touching dest.
    (source / "06_evaluations" / "link").symlink_to("keep.txt")
    subprocess.run(["git", "add", "06_evaluations/link"], cwd=source, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "add symlink"], cwd=source, check=True)
    with pytest.raises(guard.ReleaseGuardError, match="Symlink"):
        guard.export_tree(source, "HEAD", dest)
    assert (dest / "tracked.txt").read_text(encoding="utf-8") == "clean\n"
