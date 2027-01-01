"""A read-only view of IMPACTS files: `impacts view <source> --out <folder> [--json]`.

<source> is a process folder, a workspace folder or cases/<slug>/CONTEXT.md.
The folder receives index.html; for a workspace also one page per process, per case
and per as-is process file (a-, v- and i- pages, plus s- system views).
The folder must not exist. Completed generation returns 0, or 1 when some selections were
refused or had incomplete metadata inventory and were shown as such.
Operational failure can also return 1, leaving no output or an incomplete folder.
The view shows; it decides, schedules and changes nothing. Generate it
again into a new folder after the files change.
"""
from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

from ..io import load_frontmatter, load_frontmatter_and_body
from ..generator import LANGUAGES
from ..topology import body_lines
from . import selection
from .write import write_site

SETTING = re.compile(r"^Working language: (\S+)\s*$", re.M)
__all__ = ["site_model", "case_model"]


def working_language(source: Path) -> str | None:
    """The setting recorded in the nearest workspace CONTEXT.md, as the language contract binds it."""
    for folder in (source if source.is_dir() else source.parent, *source.parents):
        context = folder / "CONTEXT.md"
        try:
            if not context.is_file():
                continue
            meta, body = load_frontmatter_and_body(context)
            if meta.get("type") != "workspace":
                continue
            found = next((m for line in body_lines(body) if (m := SETTING.fullmatch(line))), None)
        except (OSError, ValueError):
            continue
        return found.group(1) if found else None
    return None


def choose_language(source: Path, requested: str | None) -> str:
    recorded = working_language(source)
    if recorded is not None and recorded not in LANGUAGES:
        raise SystemExit(f"unsupported working language in the workspace: {recorded}")
    if recorded and requested and recorded != requested:
        raise SystemExit(f"the workspace records working language {recorded}; --language {requested} cannot override it")
    return recorded or requested or "de"


def site_model(
    workspace: Path,
    cases: Iterable[str] | None = None,
) -> dict[str, dict]:
    """The pages `impacts view <workspace> --json` writes as model.json, without the display language.

    Stable like that export: each page's `format` names the version. Core validates the workspace once
    and reads bound trees through Git, as `impacts validate` does; a refused selection is a page with
    its issues and stops no other. With `cases`, a collection of slugs, only those case pages are
    built, each equal to its page in the full model. A path that is not a Git-root workspace or a
    slug with no entry in cases/ raises ValueError."""
    if isinstance(cases, str):
        raise TypeError("cases takes a collection of slugs, not one string")
    only = None if cases is None else set(cases)
    try:
        # The same conversion as model.json, so YAML dates arrive as the export's strings.
        return json.loads(json.dumps(selection.workspace_site(Path(workspace), only), default=str))
    except SystemExit as error:
        raise ValueError(str(error)) from None


def case_model(path: Path) -> dict:
    """The read-only page model for one case (`cases/<slug>/CONTEXT.md`), without the display language.

    Stable like `site_model`: Core validates the owning Git workspace once, reads the bound tree
    through Git, and returns a refused or not_judged model without writing files.
    Raises ValueError if the path is not a case inside a Git workspace."""
    try:
        return json.loads(json.dumps(selection.single_case(Path(path)), default=str))
    except SystemExit as error:
        raise ValueError(str(error)) from None


def _build_pages(source: Path, chosen: str) -> tuple[dict[str, dict], Path, bool]:
    kind = selection.kind_of(source)
    if kind == "workspace":
        return selection.workspace_site(source), source, True
    if kind == "process":
        pages = {"index.html": selection.process_page(source)}
        protected = source
        for parent in source.parents:
            context = parent / "CONTEXT.md"
            try:
                if context.is_file() and load_frontmatter(context).get("type") == "workspace":
                    protected = parent
                    break
            except (OSError, ValueError):
                continue
        return pages, protected, False
    pages = {"index.html": selection.single_case(source)}
    protected = selection.workspace_of(source.parent) or source.parent
    return pages, protected, False


def _emit_diagnostics(pages: dict[str, dict]) -> int:
    overview = pages.get("index.html")
    if isinstance(overview, dict) and overview.get("workspace_judged") is False:
        info = overview.get("not_judged") or {}
        message = info.get("message") or "workspace not judged under this protocol release"
        print(f"index.html: {message}", file=sys.stderr)
    problems = [(name, issue) for name, model in pages.items() for issue in model["issues"]]
    for name, issue in problems:
        print(f"{name}: {issue['path']}: {issue['code']}: {issue['message']}", file=sys.stderr)
    incomplete = [
        (name, model["incomplete_inventory"])
        for name, model in pages.items()
        if model.get("kind") != "overview" and isinstance(model.get("incomplete_inventory"), dict)
    ]
    for name, inc in incomplete:
        print(
            f"{name}: {inc['path']}: view.incomplete_inventory: "
            f"Inventory incomplete — inspect this case with its pinned reader ({inc['reason']})",
            file=sys.stderr,
        )
    return 1 if (problems or incomplete) else 0


def run_json_stdout(source: Path, *, language: str | None = None) -> int:
    source = source.resolve()
    chosen = choose_language(source, language)
    pages, _, is_workspace = _build_pages(source, chosen)
    pages = {name: {**model, "language": chosen} for name, model in pages.items()}
    payload = pages if is_workspace else pages["index.html"]
    print(json.dumps(payload, ensure_ascii=False, default=str))
    return _emit_diagnostics(pages)


def run(source: Path, out: Path, *, write_json: bool = False, language: str | None = None) -> int:
    source = source.resolve()
    chosen = choose_language(source, language)
    pages, protected, _ = _build_pages(source, chosen)
    pages = {name: {**model, "language": chosen} for name, model in pages.items()}
    write_site(out, protected, pages, write_json)
    return _emit_diagnostics(pages)
