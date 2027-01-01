"""The public in-process site model equals the export the CLI writes."""
import json

import pytest

from impacts_protocol.cli import main
from impacts_protocol.view import selection, site_model
from tests.test_view import _workspace


def test_equals_the_exported_model_without_language(tmp_path):
    workspace = _workspace(tmp_path)
    analysis = workspace / "analysis"
    analysis.mkdir(parents=True)
    with (workspace / "CONTEXT.md").open("a", encoding="utf-8") as router:
        router.write("\nForm: analysis/ Context Map per capture\n[Analysis](analysis/CONTEXT.md)\n")
    (analysis / "offer.md").write_text(
        "---\ntype: as-is-process\nname: Offer\ndate: 2026-10-23\n---\n\n# Offer\n",
        encoding="utf-8",
    )
    (analysis / "CONTEXT.md").write_text(
        "## What to load\n\n## Overview\n\n[Capture](offer.md)\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    assert main(["view", str(workspace), "--out", str(out), "--json"]) == 0
    exported = json.loads((out / "model.json").read_text(encoding="utf-8"))
    assert {page.pop("language") for page in exported.values()} == {"en"}
    pages = site_model(workspace)
    assert pages == exported
    assert {page["format"] for page in pages.values()} == {"impacts-view/6"}
    assert pages["index.html"]["population"]["cases"] == 1
    assert "2026-10-23" in json.dumps(pages["i-analysis-offer.html"])


def test_s3_retired_ist_prozess_not_promoted_and_dual_context_maps_do_not_collide(tmp_path):
    workspace = _workspace(tmp_path)
    for folder in ("analysis", "analyse"):
        with (workspace / "CONTEXT.md").open("a", encoding="utf-8") as router:
            router.write(f"\nForm: {folder}/ Context Map per capture\n[Map]({folder}/CONTEXT.md)\n")
        target = workspace / folder
        target.mkdir(parents=True)
        (target / "CONTEXT.md").write_text("## What to load\n\n[Request](request.md)\n\n## Overview\n", encoding="utf-8")

    (workspace / "analysis" / "request.md").write_text(
        "---\ntype: ist-prozess\n---\n\n# Retired type\n", encoding="utf-8"
    )
    (workspace / "analyse" / "request.md").write_text(
        "---\ntype: other\n---\n\n# Ordinary note\n", encoding="utf-8"
    )
    pages_retired = site_model(workspace)
    assert pages_retired["index.html"]["as_is"]["pages"] == []
    skipped_by_file = {item["file"]: item for item in pages_retired["index.html"]["as_is"]["skipped"]}
    assert skipped_by_file["analysis/request.md"] == {
        "file": "analysis/request.md", "reason": "wrong-type", "type": "ist-prozess",
    }

    for folder in ("analysis", "analyse"):
        (workspace / folder / "request.md").write_text(
            f"---\ntype: as-is-process\n---\n\n# Capture in {folder}\n", encoding="utf-8"
        )
    out = tmp_path / "dual-out"
    assert main(["view", str(workspace), "--out", str(out), "--json"]) == 0
    pages = site_model(workspace)
    assert pages["i-analysis-request.html"]["selection"]["as_is_process"] == "analysis/request.md"
    assert pages["i-analyse-request.html"]["selection"]["as_is_process"] == "analyse/request.md"


def test_a_refused_case_is_a_page_and_stops_no_other(tmp_path):
    workspace = _workspace(tmp_path)
    broken = workspace / "cases" / "video-002"
    broken.mkdir()
    (broken / "CONTEXT.md").write_text("---\ntype: case\n---\n", encoding="utf-8")
    pages = site_model(workspace)
    cases = {name: page for name, page in pages.items() if page["kind"] == "case"}
    assert sorted(bool(page["issues"]) for page in cases.values()) == [False, True]
    assert pages["index.html"]["population"]["cases_refused"] == 1


def test_a_folder_that_is_no_git_workspace_raises_value_error(tmp_path):
    with pytest.raises(ValueError, match="Git"):
        site_model(tmp_path)


def test_selected_cases_equal_their_pages_in_the_full_model(tmp_path):
    workspace = _workspace(tmp_path)
    second = workspace / "cases" / "video-002"
    second.mkdir()
    (second / "CONTEXT.md").write_text("---\ntype: case\n---\n", encoding="utf-8")
    (workspace / "cases" / "video-003").write_text("a file, not a folder", encoding="utf-8")
    full = site_model(workspace)
    for selected in [{"video-001"}, {"video-002"}, {"video-003"}, {"video-001", "video-002", "video-003"}, set()]:
        pages = site_model(workspace, cases=selected)
        assert {page["selection"]["case"] for page in pages.values()} == {f"cases/{slug}" for slug in selected}
        assert pages == {name: full[name] for name in pages}
        with pytest.raises(TypeError):
            site_model(workspace, vorgaenge=selected)


def test_one_validation_and_only_selected_case_folders_are_read(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path)
    (workspace / "cases" / "video-002").mkdir()
    calls = {"read_case": [], "capture": [], "validate": []}
    for name, key in (("read_case", "read_case"), ("capture", "capture"), ("validate", "validate")):
        original = getattr(selection, name)
        monkeypatch.setattr(selection, name, lambda path, *rest, _o=original, _k=key: calls[_k].append(path) or _o(path, *rest))
    site_model(workspace, cases=["video-001"])
    assert [p.parent.name for p in calls["read_case"]] == ["video-001"]
    assert {p.name for p in calls["capture"]} == {"video-001"}  # captured before and after reading
    assert len(calls["validate"]) == 1


@pytest.mark.parametrize(("cases", "error"), [(["video-01"], ValueError), (["Video-001"], ValueError), ("video-001", TypeError)])
def test_a_slug_must_name_an_entry_exactly(tmp_path, cases, error):
    workspace = _workspace(tmp_path)
    with pytest.raises(error):
        site_model(workspace, cases=cases)
