"""DOM, CSP, wheel-manifest, S3 guide-gating, bilingual-parity, and single-authority tests for `guide.html`."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

import pytest

from impacts_protocol import file_references, init_workspace
from impacts_protocol.cli import main as cli_main
from impacts_protocol.view import selection, write
from tests import PIN
from tests.support import git, read_context, write_context
from tests.test_necessity import retired_names
from tests.test_public_release import anchors

REPO_ROOT = Path(__file__).resolve().parents[1]
GUIDE_PATH = REPO_ROOT / "src/impacts_protocol/view/guide.html"
PAGE_PATH = REPO_ROOT / "src/impacts_protocol/view/page.html"
RETIRED_NAMES_PATH = REPO_ROOT / "tests/retired_names.md"
TEMPLATE_AS_IS_EN = REPO_ROOT / "02_protocol/impacts-architect/templates/as-is-process.md"

CITATION_RE = re.compile(r"\A(02_protocol/[A-Za-z0-9_./-]+\.md)#([\w-]+)\Z")
INFORMAL_DE_RE = re.compile(r"(?i)\b(?:du|dir|dich|dein(?:e|em|en|er|es)?)\b")
FORBIDDEN_GUIDE_TAGS = frozenset({"html", "head", "body", "script", "style", "iframe", "object", "embed", "link", "meta", "base", "form"})
SECOND_SOURCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\d|%|<\s*\w|>\s*\w"),
    re.compile(r"(?im)^\s*(?:MUST|SHALL|NEVER|ALWAYS|STOP|HOLD|BLOCK|REJECT)\b"),
    re.compile(r"(?i)\b(?:must\s+not|shall\s+not|darf\s+nicht|muss\s+gestoppt|sofort\s+stoppen|unless\s+approved|ohne\s+freigabe)\b"),
    re.compile(r"(?i)\b(?:stop|hold|block|reject|refuse|ablehnen|stoppen|blockieren|zurückhalten)\b.*\b(?:when|if|unless|case|quote|fall|angebot|wenn|falls|sofern|außer)\b"),
    re.compile(r"(?i)\b(?:case|quote|fall|angebot)\b.*\b(?:stoppen|ablehnen|blockieren|zurückhalten)\b"),
    re.compile(r"(?i)\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|hundred|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|elf|zwölf|fünfzehn|zwanzig|dreißig|vierzig|fünfzig|hundert)\b"),
    re.compile(r"(?i)\b(?:one|ein|eine)\s+(?:percent|prozent|day|hour|minute|tag|stunde)\b"),
)
ENGLISH_STOP_WORDS = frozenset({"the", "whether", "before", "across", "which", "where", "when", "without", "between"})
GERMAN_STOP_WORDS = frozenset({"oder", "während", "bevor", "sowie", "über", "gegenüber", "zuerst", "welche", "welcher"})


def _has_second_rule_source(text: str) -> bool:
    cleaned = text.replace("02_protocol/", "")
    return any(p.search(cleaned) is not None for p in SECOND_SOURCE_PATTERNS)


def _extract_theme_palettes(css_source: str) -> list[tuple[str, str, str]]:
    pats = (r":root\s*\{([^}]+)\}", r'@media\(prefers-color-scheme:dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{([^}]+)\}', r':root\[data-theme="dark"\]\s*\{([^}]+)\}')
    palettes: list[tuple[str, str, str]] = []
    for pat in pats:
        match = re.search(pat, css_source)
        assert match is not None
        tokens = dict(re.findall(r"--(bg|ink|muted)\s*:\s*(#[0-9a-fA-F]{6})\b", match.group(1)))
        assert set(tokens) == {"bg", "ink", "muted"}
        palettes.append((tokens["bg"], tokens["ink"], tokens["muted"]))
    return palettes


def _contrast(fg: str, bg: str) -> float:
    def lum(hex_rgb: str) -> float:
        lin = [((c + 0.055) / 1.055) ** 2.4 if (c := int(hex_rgb[i : i + 2], 16) / 255.0) > 0.03928 else c / 12.92 for i in (1, 3, 5)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    l1, l2 = sorted((lum(fg), lum(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str | None]
    children: list[_Node | str] = field(default_factory=list)

    def text(self, *, strip_code: bool = False) -> str:
        return "".join(c if isinstance(c, str) else ("" if strip_code and c.tag == "code" else c.text(strip_code=strip_code)) for c in self.children)

    def walk(self) -> list[_Node]:
        return [self, *(n for c in self.children if isinstance(c, _Node) for n in c.walk())]


class _TreeParser(HTMLParser):
    VOID_TAGS = frozenset({"meta", "link", "img", "br", "hr", "input", "source", "area", "base", "col", "embed", "param", "track", "wbr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("document", {})
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag.lower(), dict(attrs))
        self._stack[-1].children.append(node)
        if tag.lower() not in self.VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == tag.lower():
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def _parse_html(raw: str) -> _Node:
    parser = _TreeParser()
    parser.feed(raw)
    parser.close()
    return parser.root


def _build_full_workspace(tmp_path: Path, language: str) -> Path:
    ws = init_workspace(tmp_path / f"ws-{language}", language=language)
    load_h, over_h = ("Was laden", "Übersicht") if language == "de" else ("What to load", "Overview")
    (ws / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {PIN}\n---\n\nWorking language: {language}\n\n"
        "Form: analysis/ Context Map per capture\nForm: records/ Record Library per brief\nView: market.md | Market View\n\n"
        "- [Market View](market.md)\n- [Analysis](analysis/CONTEXT.md)\n- [Records](records/CONTEXT.md)\n- [Process](processes/video/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "market.md").write_text("# Market View\n\nSynthetic market topology.\n", encoding="utf-8")
    (ws / "analysis").mkdir()
    (ws / "analysis/CONTEXT.md").write_text(f"## {load_h}\n\n## {over_h}\n\n- [Capture](capture.md)\n", encoding="utf-8")
    (ws / "analysis/capture.md").write_text(TEMPLATE_AS_IS_EN.read_text(encoding="utf-8"), encoding="utf-8")
    (ws / "records").mkdir()
    (ws / "records/CONTEXT.md").write_text(f"## {load_h}\n\n## {over_h}\n\n- [Brief](brief.md)\n", encoding="utf-8")
    (ws / "records/brief.md").write_text("Synthetic brief.\n", encoding="utf-8")

    proc = ws / "processes/video"
    write_context(proc / "CONTEXT.md", {"type": "process", "id": "process:video", "result": {"summary": "Published video", "metric": "Lead time", "acceptance": ["Video published"]}, "entry_ref": "step:start"}, "# Video Production\n")
    write_context(proc / "start/CONTEXT.md", {"type": "step", "id": "step:start", "inputs": ["records/brief.md"], "outputs": ["output/result.md"], "check": "Complete", "routes": {"next": "step:review"}}, "## Processing\n\nDraft video.\n")
    write_context(proc / "review/CONTEXT.md", {"type": "step", "id": "step:review", "gate": "human", "inputs": ["records/brief.md"], "outputs": ["output/decision.md"], "check": "Decided", "routes": {"approved": "end:published", "rejected": "step:start"}}, "## Processing\n\nDecide publication.\n")

    for args in (("init", "-b", "main"), ("config", "user.email", "test@example.invalid"), ("config", "user.name", "Test"), ("add", "."), ("commit", "-qm", "process v1")):
        git(ws, *args)
    rev, commit_ref = git(ws, "rev-parse", "HEAD:processes/video"), "git-commit:" + git(ws, "rev-parse", "HEAD")

    (ws / "cases/video-001/start/001/output").mkdir(parents=True)
    write_context(ws / "cases/video-001/CONTEXT.md", {
        "type": "case", "protocol": PIN, "id": "case:video-001", "process_revision": f"git-tree:{rev}",
        "attempts": [{"step_ref": "step:start", "number": 1, "status": "active", "status_since": "2026-12-30T09:00:00+01:00", "read": [dict(file_references(ws, ["records/brief.md"])[0], input="records/brief.md", revision=commit_ref)]}],
    }, "# Video 001\n")
    git(ws, "add", ".")
    git(ws, "commit", "-qm", "open case")
    return ws


@pytest.mark.parametrize("language", ["en", "de"])
def test_guide_renders_only_on_judged_pinned_overview_and_preserves_strict_csp(tmp_path: Path, language: str) -> None:
    """Verify overview-only injection, S3 omission on unjudged/unpinned workspaces, and SHA-256 CSP."""
    ws = _build_full_workspace(tmp_path, language)
    out = tmp_path / f"site-{language}"
    assert cli_main(["view", str(ws), "--out", str(out)]) == 0

    emitted = sorted(p.name for p in out.iterdir())
    assert "guide.html" not in emitted
    assert {"index.html", "a-video.html", "v-video-001.html", "i-analysis-capture.html", "s-market.html"} <= set(emitted)

    for filename in emitted:
        html_text = (out / filename).read_text(encoding="utf-8")
        all_nodes = _parse_html(html_text).walk()
        styles = [n for n in all_nodes if n.tag == "style"]
        scripts = [n for n in all_nodes if n.tag == "script"]
        assert len(styles) == 1 and len(scripts) == 2
        assert sum(n.attrs.get("type") is None for n in scripts) == 1
        assert sum(n.attrs.get("type") == "application/json" and n.attrs.get("id") == "model" for n in scripts) == 1
        for node in all_nodes:
            for attr in node.attrs:
                assert attr.lower() != "style" and not attr.lower().startswith("on"), (filename, node.tag, attr)

        csp = str(next(n for n in all_nodes if n.tag == "meta" and n.attrs.get("http-equiv") == "Content-Security-Policy").attrs["content"])
        raw_script, raw_style = re.search(r"<script>(.*?)</script>", html_text, re.S), re.search(r"<style>(.*?)</style>", html_text, re.S)
        assert raw_script is not None and raw_style is not None
        exp_s = base64.b64encode(hashlib.sha256(raw_script.group(1).encode("utf-8")).digest()).decode("ascii")
        exp_c = base64.b64encode(hashlib.sha256(raw_style.group(1).encode("utf-8")).digest()).decode("ascii")
        assert csp == f"default-src 'none'; script-src 'sha256-{exp_s}'; style-src 'sha256-{exp_c}'; img-src data:"
        assert next(n for n in all_nodes if n.tag == "html").attrs.get("lang") == language

        guide_nodes = [n for n in all_nodes if n.attrs.get("id") == "protocol-guide"]
        if filename == "index.html":
            assert len(guide_nodes) == 1 and guide_nodes[0].tag == "details" and "open" not in guide_nodes[0].attrs
            stages = [n for n in guide_nodes[0].walk() if n.tag == "details" and n.attrs.get("class") == "guide-stage"]
            assert len(stages) >= 3 and all("open" not in s.attrs for s in stages)
        else:
            assert guide_nodes == [] and 'id="protocol-guide"' not in html_text

    # S3 gating: omit `#protocol-guide` when `workspace_judged` is False OR root `protocol` pin is missing!
    pages = selection.workspace_site(ws)
    for unpinned_or_unjudged in (
        {**pages["index.html"], "language": language, "workspace_judged": False},
        {**pages["index.html"], "language": language, "protocol": None},
        {**pages["index.html"], "language": language, "protocol": {"pin": None, "release": PIN}},
        {**pages["a-video.html"], "language": language, "selection": {**pages["a-video.html"]["selection"], "title": "__GUIDE__"}},
    ):
        assert 'id="protocol-guide"' not in write.page_html(unpinned_or_unjudged)
    assert next(n for n in _parse_html(write.page_html({**pages["index.html"], "language": 'de" onload="alert(1)'})).walk() if n.tag == "html").attrs == {}

    meta = read_context(ws / "CONTEXT.md")
    meta.pop("protocol", None)
    write_context(ws / "CONTEXT.md", meta, f"Working language: {language}\n")
    out_missing_pin = tmp_path / f"missing-pin-{language}"
    assert cli_main(["view", str(ws), "--out", str(out_missing_pin)]) == 1
    assert 'id="protocol-guide"' not in (out_missing_pin / "index.html").read_text(encoding="utf-8")


def test_guide_fragment_purity_bilingual_parity_live_anchors_and_single_authority() -> None:
    """Verify wheel manifest, fragment purity, 1:1 EN/DE siblings, retired names, contrast, and live anchors."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as fh:
        pkg_data = tomllib.load(fh)["tool"]["setuptools"]["package-data"]["impacts_protocol.view"]
    assert "page.html" in pkg_data and "guide.html" in pkg_data

    page_raw = PAGE_PATH.read_text(encoding="utf-8")
    for forbidden_api in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", 'setAttribute("style"'):
        assert forbidden_api not in page_raw
    assert ':root[lang="de"] #protocol-guide [lang="en"]' in page_raw and ':root:not([lang="de"]) #protocol-guide [lang="de"]' in page_raw

    guide_css = [ln for ln in page_raw.splitlines() if ".guide-" in ln or "#protocol-guide" in ln]
    assert "#protocol-guide code{font-size:13px}" in page_raw
    assert guide_css and not any("transition:all" in ln.replace(" ", "") or "uppercase" in ln for ln in guide_css)
    font_sizes = [float(m) for ln in guide_css for m in re.findall(r"font(?:-size)?:\s*(\d+(?:\.\d+)?)px", ln)]
    assert font_sizes and all(px >= 13.0 for px in font_sizes), font_sizes
    for bg, ink, muted in _extract_theme_palettes(page_raw):
        assert _contrast(ink, bg) >= 4.5 and _contrast(muted, bg) >= 4.5

    raw = GUIDE_PATH.read_text(encoding="utf-8")
    assert "—" not in raw and " – " not in raw
    for marker in ("__GUIDE__", "__VOCABULARY__", "__POLICY__", "__MODEL__", "__NOSCRIPT__"):
        assert marker not in raw

    doc = _parse_html(raw)
    all_nodes = doc.walk()
    assert any(n.tag == "details" and n.attrs.get("id") == "protocol-guide" for n in all_nodes)
    for node in all_nodes:
        assert node.tag not in FORBIDDEN_GUIDE_TAGS
        for attr, val in node.attrs.items():
            a = attr.lower()
            assert a != "style" and a != "srcdoc" and not a.startswith("on")
            if a in {"href", "src", "action"} and val:
                assert not re.match(r"\s*(?:javascript|data|vbscript|https?:|//)", val, re.I)

    assert "teilprozess" not in doc.text().lower()
    retired = retired_names(RETIRED_NAMES_PATH.read_text(encoding="utf-8"))
    localized_parents = [n for n in all_nodes if any(isinstance(c, _Node) and c.attrs.get("lang") in {"en", "de"} for c in n.children)]
    assert len(localized_parents) >= 10
    for parent in localized_parents:
        lang_kids = [c for c in parent.children if isinstance(c, _Node) and "lang" in c.attrs]
        assert [c.attrs["lang"] for c in lang_kids] == ["en", "de"]
        en_full, en_prose, de_prose = lang_kids[0].text().strip(), lang_kids[0].text(strip_code=True).strip(), lang_kids[1].text(strip_code=True).strip()
        assert en_prose and de_prose and en_prose != de_prose
        assert not re.search(r"[äöüÄÖÜß]", en_prose), en_prose
        assert INFORMAL_DE_RE.search(de_prose) is None, f"informal German pronoun in guide.html: {de_prose!r}"
        assert not ({w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", en_prose)} & GERMAN_STOP_WORDS), en_prose
        assert not ({w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", de_prose)} & ENGLISH_STOP_WORDS), de_prose
        for r_name, replacement in retired:
            if clean_name := r_name.strip("`"):
                variants = f"{re.escape(clean_name)}|{re.escape(clean_name[0].upper() + clean_name[1:])}" if clean_name[0].islower() else re.escape(clean_name)
                assert re.search(rf"(?<![\w/])(?:{variants})(?![\w/])", en_full) is None, f"retired token {r_name!r} (-> {replacement}) in EN guide: {en_full!r}"

    for sample_violation in ("Reject this case unless approved.", "Angebote unter zwölf Prozent zurückhalten.", "stop if margin < 12%"):
        assert _has_second_rule_source(sample_violation)

    items = [n for n in all_nodes if n.tag == "li" and n.attrs.get("class") == "guide-item"]
    assert len(items) >= 6
    anchor_cache: dict[str, set[str]] = {}
    cited_targets: set[str] = set()
    for item in items:
        q_nodes = [c for c in item.children if isinstance(c, _Node) and c.attrs.get("class") == "guide-q"]
        r_nodes = [c for c in item.children if isinstance(c, _Node) and c.attrs.get("class") == "guide-route"]
        c_nodes = [n for n in item.walk() if n.tag == "code" and n.attrs.get("class") == "guide-cite"]
        assert len(q_nodes) == 1 and len(r_nodes) == 1 and c_nodes
        q_en, q_de = [n for n in q_nodes[0].children if isinstance(n, _Node)]
        assert q_en.text().strip().endswith("?") and q_de.text().strip().endswith("?")
        assert not _has_second_rule_source(q_nodes[0].text()) and not _has_second_rule_source(r_nodes[0].text())
        for cite_node in c_nodes:
            cite_text = cite_node.text().strip()
            match = CITATION_RE.fullmatch(cite_text)
            assert match is not None, cite_text
            rel_file, frag = match.group(1), match.group(2)
            target_path = REPO_ROOT / rel_file
            assert target_path.is_file(), rel_file
            anchor_cache.setdefault(rel_file, anchors(target_path.read_text(encoding="utf-8")))
            assert frag in anchor_cache[rel_file], f"missing anchor #{frag} in {rel_file}"
            cited_targets.add(cite_text)
    assert {"02_protocol/ontology.md#authority", "02_protocol/binding.md#signals-and-human-gates"} <= cited_targets


def test_overview_js_adopts_protocol_guide_into_sheet_stack(tmp_path: Path) -> None:
    """Execute `page.html`'s JS on `index.html` to confirm `#sheet` adopts `#protocol-guide` once before `FOOTER`."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node not installed")
    ws = _build_full_workspace(tmp_path, "de")
    overview = selection.workspace_site(ws)["index.html"]
    code = re.search(r"<script>(.*?)</script>", write.page_html({**overview, "language": "de"}), re.S)
    assert code is not None

    for idx, model in enumerate((
        {**overview, "language": "de"},
        {**overview, "language": "en", "processes": [], "plans": [{"id": "pipeline:demo", "title": "Demo Plan", "path": "delivery", "steps": []}]},
    )):
        probe_js = tmp_path / f"probe_{idx}.js"
        probe_js.write_text(
            "const INPUT = " + json.dumps(model) + ";\n"
            + r"""
class Element {
  constructor(tag, id = null) {
    this.tagName = tag.toUpperCase(); this.attrs = id ? {id} : {}; this.children = []; this.parentNode = null; this.hidden = false;
    this.classList = {add() {}, remove() {}, toggle() {}, contains() { return false; }};
  }
  _adopt(c) { if (c instanceof Element) { if (c.parentNode) c.parentNode.children = c.parentNode.children.filter(x => x !== c); c.parentNode = this; } return c; }
  set textContent(v) { this.children = [String(v)]; }
  get textContent() { return this.children.map(c => c instanceof Element ? c.textContent : String(c)).join(""); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  append(...kids) { for (const k of kids) this.children.push(this._adopt(k)); }
  replaceChildren(...kids) { this.children = []; this.append(...kids); }
  addEventListener() {} querySelectorAll() { return []; }
  getContext() { return {measureText: t => ({width: t.length * 7})}; }
}
class SVGElement extends Element {}
const findById = (n, id) => !(n instanceof Element) ? null : (n.attrs.id === id ? n : n.children.reduce((a, c) => a || findById(c, id), null));
const body = new Element("body"), modelEl = new Element("script", "model");
modelEl.textContent = JSON.stringify(INPUT);
const mapView = new Element("div", "map-view"), sheetView = new Element("div", "sheet-view");
mapView.append(new Element("header", "map-head"), new Element("svg", "map"), new Element("aside", "panel"));
sheetView.append(new Element("div", "sheet"), new Element("details", "protocol-guide"));
body.append(modelEl, mapView, sheetView);
const document = {documentElement: new Element("html"), body, title: "", getElementById: id => findById(body, id),
  createElement: t => new Element(t), createElementNS: (_, t) => new SVGElement(t), querySelector: () => null, querySelectorAll: () => [], addEventListener() {}};
const location = {hash: "", pathname: "index.html"}, history = {pushState() {}, replaceState() {}};
const window = {innerWidth: 1280, innerHeight: 900, addEventListener() {}, scrollTo() {}}, matchMedia = () => ({matches: false}), CSS = {escape: v => String(v)};
"""
            + code.group(1).replace('if (MODEL.kind === "overview") overviewPage();', 'if (MODEL.kind === "overview") { overviewPage(); overviewPage(); }', 1)
            + r"""
const ids = (n, out = []) => { if (n instanceof Element) { if (n.attrs.id) out.push(n.attrs.id); if (n.tagName === "FOOTER") out.push("FOOTER"); for (const c of n.children) ids(c, out); } return out; };
console.log(JSON.stringify({direct: sheetView.children.filter(c => c instanceof Element).map(c => c.attrs.id), order: ids(document.getElementById("sheet"))}));
""",
            encoding="utf-8",
        )
        res = json.loads(subprocess.check_output([node_bin, str(probe_js)], text=True))
        assert res["direct"] == ["sheet"] and res["order"].count("protocol-guide") == 1
        assert res["order"].index("protocol-guide") < res["order"].index("FOOTER")
