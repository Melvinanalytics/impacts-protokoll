"""The single writer: page models in, one new folder of self-contained HTML pages out.

The writer only creates and never deletes. It refuses an existing output and works through
a handle of the parent folder it checked, so swapping that path redirects nothing.
The output is complete only when the command exits successfully; after a failure, the
new folder is incomplete and is left for you to remove. To regenerate, choose a new folder.

Trust boundary: the output's parent and the source's ancestors must not be moved or
replaced by another process while the view is generated. A process with your rights can
still substitute the new folder or move its parent into the source; no path check can
exclude that.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
from pathlib import Path

from .project import PAGE_HEADINGS, EXECUTION, OWNER_LABELS

TEMPLATE = Path(__file__).with_name("page.html")
NAME = re.compile(r"(index|[aivs]-[a-z0-9-]+)\.html|model\.json")


def embed(model: dict) -> str:
    """JSON that cannot leave its script element."""
    text = json.dumps(model, ensure_ascii=False, separators=(",", ":"), default=str)
    for char, escape in (("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e"),
                         (" ", "\\u2028"), (" ", "\\u2029")):
        text = text.replace(char, escape)
    return text


def exactly_one(template: str, pattern: str, what: str) -> re.Match:
    found = list(re.finditer(pattern, template, re.S))
    if len(found) != 1:
        raise RuntimeError(f"template needs exactly one {what}")
    return found[0]


def _noscript_summary(model: dict) -> str:
    """Minimal static HTML summary for non-JS/offline readers; every value is HTML-escaped."""
    esc = lambda value: html.escape(str(value), quote=True)
    kind = str(model.get("kind") or "view")
    sel = model.get("selection") if isinstance(model.get("selection"), dict) else {}
    title = (
        sel.get("workspace")
        or sel.get("title")
        or sel.get("vorgang")
        or sel.get("hauptprozess")
        or sel.get("ist_prozess")
        or sel.get("view")
        or kind
    )
    parts = [f"<h1>{esc(title)}</h1>"]
    status_bits = [f"kind: {esc(kind)}"]
    if model.get("workspace_judged") is False:
        proto = model.get("protocol") if isinstance(model.get("protocol"), dict) else {}
        nj = model.get("not_judged") if isinstance(model.get("not_judged"), dict) else {}
        msg = nj.get("message") or (
            f"workspace not judged (pin: {proto.get('pin') or 'none'}, release: {proto.get('release') or 'unknown'})"
        )
        parts.append(f'<p class="warnline">{esc(msg)}</p>')
        status_bits.append("workspace_judged: false")
    elif model.get("not_judged"):
        nj = model["not_judged"]
        if isinstance(nj, dict) and nj.get("message"):
            parts.append(f'<p class="warnline">{esc(nj["message"])}</p>')
    issues = model.get("issues") if isinstance(model.get("issues"), list) else []
    status_bits.append(f"issues: {len(issues)}")
    parts.append(f"<p>{' · '.join(status_bits)}</p>")
    if issues:
        items = "".join(
            f"<li><code>{esc(i.get('code', ''))}</code> {esc(i.get('path', ''))}: {esc(i.get('message', ''))}</li>"
            for i in issues[:20]
        )
        parts.append(f"<ul>{items}</ul>")
    links: list[str] = []
    site = model.get("site") if isinstance(model.get("site"), dict) else {}
    if kind != "overview" and isinstance(site.get("index"), str):
        links.append(f'<li><a href="{esc(site["index"])}">Workspace overview</a></li>')
    for hp in model.get("hauptprozesse") or []:
        if isinstance(hp, dict) and isinstance(hp.get("page"), str):
            label = hp.get("title") or hp.get("id") or hp.get("folder") or hp["page"]
            links.append(f'<li><a href="{esc(hp["page"])}">{esc(label)}</a></li>')
            for vg in hp.get("vorgaenge") or []:
                if isinstance(vg, dict) and isinstance(vg.get("page"), str):
                    vlabel = vg.get("title") or vg.get("id") or vg["page"]
                    links.append(f'<li><a href="{esc(vg["page"])}">{esc(vlabel)}</a></li>')
    for vg in model.get("unassigned") or []:
        if isinstance(vg, dict) and isinstance(vg.get("page"), str):
            vlabel = vg.get("title") or vg.get("id") or vg["page"]
            links.append(f'<li><a href="{esc(vg["page"])}">{esc(vlabel)}</a></li>')
    ist = model.get("ist") if isinstance(model.get("ist"), dict) else {}
    for entry in ist.get("pages") or []:
        if isinstance(entry, dict) and isinstance(entry.get("page"), str):
            elabel = entry.get("title") or entry.get("file") or entry["page"]
            links.append(f'<li><a href="{esc(entry["page"])}">{esc(elabel)}</a></li>')
    for sv in model.get("system_views") or []:
        if isinstance(sv, dict) and isinstance(sv.get("page"), str):
            slabel = sv.get("title") or sv.get("file") or sv["page"]
            links.append(f'<li><a href="{esc(sv["page"])}">{esc(slabel)}</a></li>')
    for plan in model.get("plans") or []:
        if isinstance(plan, dict):
            plabel = plan.get("title") or plan.get("id") or plan.get("path") or "plan"
            ppath = plan.get("path") or ""
            links.append(f"<li>Plan: {esc(plabel)}" + (f" (<code>{esc(ppath)}</code>)" if ppath else "") + "</li>")
    if links:
        parts.append(f"<ul>{''.join(links)}</ul>")
    return "".join(parts)


def page_html(model: dict) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    exactly_one(template, "__VOCABULARY__", "__VOCABULARY__ marker")
    template = template.replace("__VOCABULARY__", embed({
        "headings": PAGE_HEADINGS, "execution": EXECUTION, "owners": OWNER_LABELS}))
    script = exactly_one(template, r"<script>(.*?)</script>", "plain <script> element").group(1)
    style = exactly_one(template, r"<style>(.*?)</style>", "<style> element").group(1)
    exactly_one(template, r'http-equiv="Content-Security-Policy" content="__POLICY__"', "CSP marker")
    exactly_one(template, "__POLICY__", "__POLICY__ marker")
    exactly_one(template, "__MODEL__", "__MODEL__ marker")
    exactly_one(template, "__NOSCRIPT__", "__NOSCRIPT__ marker")
    sha = lambda text: base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
    policy = f"default-src 'none'; script-src 'sha256-{sha(script)}'; style-src 'sha256-{sha(style)}'; img-src data:"
    rendered = template.replace("__POLICY__", policy)
    before_model, _, rest = rendered.partition("__MODEL__")
    between, _, after_noscript = rest.partition("__NOSCRIPT__")
    return before_model + embed(model) + between + _noscript_summary(model) + after_noscript


def outside(real: Path, source: Path) -> bool:
    # Existing ancestors are compared by filesystem identity, including case aliases.
    source_stat = os.stat(source)
    source_id = source_stat.st_dev, source_stat.st_ino
    for ancestor in (real, *real.parents):
        if ancestor.exists():
            st = os.stat(ancestor)
            if (st.st_dev, st.st_ino) == source_id:
                return False
    return real not in source.parents


def _render_file(source: Path, model: dict) -> bytes:
    if model.get("kind") == "system-view" and model.get("selection", {}).get("source_kind") == "html" and not model.get("issues"):
        rel = model["selection"]["view"]
        expected = model["selection"].get("sha256")
        target = (source / rel).resolve()
        if not target.is_relative_to(source) or not target.is_file():
            raise SystemExit(f"system view {rel} changed or disappeared during generation; nothing was written")
        raw = target.read_bytes()
        if expected and hashlib.sha256(raw).hexdigest() != expected:
            raise SystemExit(f"system view {rel} changed during generation; nothing was written")
        return raw
    return page_html(model).encode()


def write_site(out: Path, source: Path, pages: dict[str, dict], export: bool) -> None:
    source = Path(os.path.realpath(source))
    out = Path(os.path.abspath(out))
    files = {name: _render_file(source, model) for name, model in pages.items()}
    if export:
        files["model.json"] = (json.dumps(pages, ensure_ascii=False, indent=1, default=str) + "\n").encode()
    if not all(NAME.fullmatch(name) for name in files) or "index.html" not in files:
        raise RuntimeError(f"unexpected page names {sorted(files)}")
    try:
        parent = os.open(out.parent, os.O_RDONLY | os.O_DIRECTORY)
    except OSError as error:
        raise SystemExit(f"cannot open output parent {out.parent}: {error}") from error
    try:
        # Check the folder the handle actually holds; a later swap of the path no longer matters.
        real = Path(os.path.realpath(out.parent))
        held, seen = os.fstat(parent), os.stat(real)
        if (held.st_dev, held.st_ino) != (seen.st_dev, seen.st_ino) or not outside(real / out.name, source):
            raise SystemExit(f"refusing to write {out}: it overlaps the selected source {source} or moved")
        try:
            os.mkdir(out.name, 0o755, dir_fd=parent)
        except FileExistsError:
            raise SystemExit(f"refusing to write {out}: it exists; choose a new folder or remove it yourself")
        folder = os.open(out.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            for name in sorted(files, key=lambda n: n == "index.html"):
                handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=folder)
                with os.fdopen(handle, "wb") as stream:
                    stream.write(files[name])
        finally:
            os.close(folder)
    finally:
        os.close(parent)
