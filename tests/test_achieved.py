"""result.achieved: the ends that achieve the result, resolved by the validator and shown at a reached end."""
from pathlib import Path
import pytest

from impacts_protocol import init_workspace, validate
from impacts_protocol.view import selection, write
from tests import PIN
from tests.support import fixture_path, fixture_references, git, write_context, write_workstep
from tests.test_view import render_page, text_content


def _single_case(path):
    return selection.single_case(path)


def _hauptprozess(root: Path, erreicht: list | None = None) -> Path:
    metadata = {"type": "process", "id": f"process:{root.name}",
                "result": {"summary": "Veröffentlichtes Video", "metric": "Durchlaufzeit", "acceptance": ["Video veröffentlicht"]},
                "entry_ref": "step:start"}
    if erreicht is not None:
        metadata["result"]["achieved"] = erreicht
    write_context(root / "CONTEXT.md", metadata, "# Video-Produktion")
    write_workstep(root, "start", routes={"weiter": "step:pruefen", "abbruch": "end:abgebrochen"})
    write_workstep(root, "pruefen", routes={"approved": "end:video-veroeffentlicht", "rejected": "step:start"}, gate="human")
    return root


def _vorgang(tmp_path: Path, entries: list, erreicht: list | None = None) -> Path:
    """A workspace with one case whose attempts visit (step, status, chosen route) in order."""
    root = init_workspace(tmp_path / "kunde")
    _hauptprozess(root / "processes" / "video", erreicht)
    git(root, "init", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Test")
    git(root, "add", ".")
    git(root, "commit", "-m", "process")
    revision = git(root, "rev-parse", "HEAD:processes/video")
    folder, attempts = root / "cases" / "video-001", []
    for index, (step, status, route) in enumerate(entries, 1):
        attempt = folder / step / "001"
        (fixture_path(attempt, "input")).mkdir(parents=True)
        (attempt / "output").mkdir(parents=True, exist_ok=True)
        (fixture_path(attempt, "input") / "auftrag.md").write_text(step, encoding="utf-8")
        entry = {"step_ref": f"step:{step}", "number": 1, "status": status,
                 "status_since": f"2026-08-30T0{7 + index}:00:00+02:00",
                 "read": fixture_references(attempt, ["input/auftrag.md"])}
        if route is not None:
            (attempt / "output" / "ergebnis.md").write_text("fertig", encoding="utf-8")
            entry |= {"selected_route": route, "written": fixture_references(attempt, ["output/ergebnis.md"])}
        attempts.append(entry)
    write_context(folder / "CONTEXT.md", {"type": "case", "protocol": PIN, "id": "case:video-001",
                                          "process_revision": f"git-tree:{revision}", "attempts": attempts}, "# Video 001")
    return folder / "CONTEXT.md"


AT_PRUEFEN = [("start", "completed", "weiter"), ("pruefen", "active", None)]
ENDED = [("start", "completed", "abbruch")]


def test_listed_ends_that_routes_reach_are_valid(tmp_path):
    root = _hauptprozess(tmp_path / "video", ["end:video-veroeffentlicht"])
    assert validate(root).valid, validate(root).issues


def test_an_end_no_route_reaches_does_not_resolve(tmp_path):
    root = _hauptprozess(tmp_path / "video", ["end:video-veroeffentlicht", "end:gibt-es-nicht"])
    found = {(i.code, i.message) for i in validate(root).issues}
    assert found == {("reference.unresolved", "Achieving end does not resolve: end:gibt-es-nicht; name an end targeted by this process in result.achieved")}


@pytest.mark.parametrize("erreicht", [["end:gibt-es-nicht\n"], ["end:video-veroeffentlicht\n"]])
def test_a_trailing_newline_in_erreicht_is_rejected_by_schema(tmp_path, erreicht):
    root = _hauptprozess(tmp_path / "video", erreicht)
    assert {i.code for i in validate(root).issues} == {"schema.invalid"}


@pytest.mark.parametrize("erreicht", [[], ["step:start"], ["end:video-veroeffentlicht", "end:video-veroeffentlicht"], ["end:"]])
def test_malformed_lists_violate_the_schema_only(tmp_path, erreicht):
    root = _hauptprozess(tmp_path / "video", erreicht)
    assert {i.code for i in validate(root).issues} == {"schema.invalid"}


@pytest.mark.parametrize(("erreicht", "entries", "expected"), [
    (["end:video-veroeffentlicht"], ENDED, False),
    (["end:abgebrochen"], ENDED, True),
    (None, ENDED, "open"),
    (["end:video-veroeffentlicht"], AT_PRUEFEN, None),
])
def test_a_reached_end_says_whether_it_achieves_the_leistung(tmp_path, erreicht, entries, expected):
    model = _single_case(_vorgang(tmp_path, entries, erreicht))
    assert model["issues"] == []
    assert model["stand"]["achieves_result"] == expected
    if entries == ENDED:
        assert model["view"]["status"] == "ended"
        assert model["stand"]["kind"] == "ended"


def test_pages_show_leistung_achievement_only_at_a_reached_end(tmp_path):
    ended = _single_case(_vorgang(tmp_path / "a", ENDED, ["end:video-veroeffentlicht"]))
    ended["language"] = "de"
    assert "Leistung nicht erreicht" in text_content(render_page(tmp_path, write.page_html(ended))["head"])
    running = _single_case(_vorgang(tmp_path / "b", AT_PRUEFEN, ["end:video-veroeffentlicht"]))
    running["language"] = "en"
    assert "Process result" not in text_content(render_page(tmp_path, write.page_html(running))["head"])
    overview = selection.workspace_site(_vorgang(tmp_path / "c", ENDED, ["end:abgebrochen"]).parents[2])["index.html"]
    overview["language"] = "en"
    assert "Process result achieved" in text_content(render_page(tmp_path, write.page_html(overview))["sheet"])
