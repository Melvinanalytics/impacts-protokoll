"""Pure projections from read nodes to what the page draws: case state, map tree, overview,
and the Necessity table of an as-is process.

These are derived views. They show the recorded execution state, never a business state,
and they decide or change nothing. Every value comes from the files; a missing value stays
missing, and the page says so.
"""
from __future__ import annotations

from collections import deque
from datetime import date, datetime
import re

from impacts_protocol.model import ATTEMPT_PHASE, derive_progress
from impacts_protocol.reference_files import parse_handoff_mappings_with_lines as _parse_handoff_lines
from impacts_protocol.topology import segments

# One phase vocabulary; page.html holds the words (PHASE). Position is not progress: a waiting
# step keeps its own quiet phase, never the green of the current position.
PHASE_BY_STATUS = dict(ATTEMPT_PHASE)

# Accepted headings have one home; each reader derives its original subset.
# Tuple fields: source heading, sheet area, template subtitle, page word key.
STEP_HEADINGS = [
    ('ein job', 'job', 'Ein Satz: Ergebnis dieses Jobs, Empfänger und erlaubte Nutzung.', 'one_job'),
    ('one job', 'job', 'One sentence: the result this job produces, its recipient and permitted use.', 'one_job'),
    ('eingaben', 'inputs', None, 'eingaben'),
    ('inputs', 'inputs', None, 'eingaben'),
    ('nicht laden', 'excluded', 'Material außerhalb des benötigten Kontexts dieses Jobs benennen.', None),
    ('excluded context', 'excluded', "Name material outside this job's required context.", 'nicht_laden'),
    ('verarbeitung', 'processing', None, 'verarbeitung'),
    ('processing', 'processing', None, 'verarbeitung'),
    ('handgriffe', 'handgrips', None, None),
    ('handgrips', 'handgrips', None, 'handgriffe'),
    ('ausgaben und wirkungen', 'outputs', None, None),
    ('ausgaben und eingriffe', 'outputs', None, None),
    ('outputs and effects', 'outputs', None, 'ausgaben_und_wirkungen'),
    ('ausgaben', 'outputs', None, 'ausgaben'),
    ('outputs', 'outputs', None, 'ausgaben'),
    ('prüfung', 'check', None, 'prufung'),
    ('check', 'check', None, 'prufung'),
    ('befugnis', 'authority', 'Wer darf in diesem Job was entscheiden, einsehen oder bewirken, und wer muss selbst handeln?', 'befugnis'),
    ('authority', 'authority', 'Who may decide, access or cause what in this job, and who must act in person?', 'befugnis'),
    ('human check', 'authority', None, 'human_check'),
    ('menschliche prüfung', 'authority', None, 'human_check'),
    ('ablauf', 'flow', 'Womit beginnt dieser Job, wohin führt jede Route, und was geschieht beim Warten?', 'flow_title'),
    ('flow', 'flow', 'What starts this job, where each route leads and what happens while it waits.', 'flow_title'),
    ('tools', None, None, 'tools_title'),
    ('werkzeuge', None, None, 'tools_title'),
    ('capability call', None, None, 'capability_call'),
]
SUBJECT_HEADINGS = {"Gegenstand": "Wofür sein Ergebnis geschuldet ist",
                    "Subject": "What its result is owed for"}
_STEP_SUBTITLES = {name: subtitle for name, _, subtitle, _ in STEP_HEADINGS if subtitle}
_CASE_SUBTITLES = {name.lower(): subtitle for name, subtitle in SUBJECT_HEADINGS.items()}
SUBTITLE = {"step": _STEP_SUBTITLES, "case": _CASE_SUBTITLES}
SHEET = {name: area for name, area, _, _ in STEP_HEADINGS if area}
JOB, AUTHORITY, FLOW, PROCESSING = ({name for name, area in SHEET.items() if area == key}
                                   for key in ("job", "authority", "flow", "processing"))
PAGE_HEADINGS = {name: word for name, _, _, word in STEP_HEADINGS if word}
EXECUTION = {"deterministisches system": "deterministic", "deterministic system": "deterministic",
             "klassifikator": "classifier", "classifier": "classifier", "agent": "agent", "mensch": "human", "human": "human"}
OWNER_LABELS = ("owner", "role", "verantwortlich", "rolle", "responsible")

ISO_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$",
    re.I,
)


def _is_step_kind(kind: object) -> bool:
    return kind == "step"


def _is_process_kind(kind: object) -> bool:
    return kind == "process"


def _is_case_kind(kind: object) -> bool:
    return kind == "case"


def _entries_of(case_node: dict | None) -> list[dict]:
    if not case_node:
        return []
    meta = case_node.get("meta") or {}
    raw = meta.get("attempts")
    return raw if isinstance(raw, list) else []


def _step_ref(entry: dict) -> str | None:
    val = entry.get("step_ref")
    return val if isinstance(val, str) else None


def _attempt_num(entry: dict):
    return entry.get("number")


def _selected_route(entry: dict):
    return entry.get("selected_route")


def _status_since(entry: dict):
    return entry.get("status_since")


def _result_of(proc_meta: dict) -> dict:
    return proc_meta["result"] if isinstance(proc_meta.get("result"), dict) else {}


def parse_iso_due(raw_due: object) -> tuple[str | None, bool, float]:
    """Validate an ISO-8601 timestamp with offset; return (preserved_due, unknown_due, sort_ts)."""
    if raw_due is None:
        return None, False, 0.0
    if isinstance(raw_due, datetime):
        text = raw_due.isoformat()
        if raw_due.tzinfo is not None:
            return text, False, raw_due.timestamp()
        return text, True, 0.0
    if isinstance(raw_due, date):
        return raw_due.isoformat(), True, 0.0
    if isinstance(raw_due, str):
        text = raw_due.strip()
        if not text:
            return None, False, 0.0
        if ISO_TIMESTAMP_RE.fullmatch(text):
            try:
                dt = datetime.fromisoformat(text)
                if dt.tzinfo is not None:
                    return text, False, dt.timestamp()
            except ValueError:
                pass
        return text, True, 0.0
    return str(raw_due), True, 0.0


def _resume_of(entry: dict) -> dict:
    raw = entry.get("resume") if isinstance(entry.get("resume"), dict) else {}
    due, unknown_due, ts = parse_iso_due(raw.get("due"))
    return {
        "trigger": raw.get("trigger"),
        "continuation_ref": raw.get("continuation_ref"),
        "due": due,
        "unknown_due": unknown_due,
        "_ts": ts,
    }


def sheet_parts(node: dict) -> list[dict]:
    """Split only explicitly named Handgrips/Handgriffe subsections; retain all source blocks and lines."""
    parts = []
    for part in node["sections"]:
        current = {**part, "area": SHEET.get(heading_key(part)), "blocks": []}
        parts.append(current)
        for block in part["blocks"]:
            if current["area"] in ("processing", "handgrips") and block["type"] == "heading":
                heading = plain(block["spans"])
                area = SHEET.get(heading.casefold())
                if area == "handgrips" or current["area"] == "handgrips":
                    current = {**part, "area": "handgrips" if area == "handgrips" else "processing",
                               "heading": part["heading"] + " › " + heading, "line": block["line"], "blocks": []}
                    parts.append(current)
                    if area == "handgrips":
                        continue
            current["blocks"].append(block)
    return parts


def first_sentence(spans: list | None) -> list | None:
    """Quote through the first sentence boundary, preserving inline markup and source labels."""
    if not spans:
        return None
    text = plain(spans)
    boundary = re.search(r"[.!?](?:\s|$)", text)
    remaining, found = boundary.end() if boundary else len(text), []
    for kind, value, target in spans:
        if remaining <= 0:
            break
        found.append([kind, value[:remaining], target])
        remaining -= len(value)
    return found


def step_owners(node: dict) -> list[dict]:
    """Only explicit owner/role labels, never a performer inferred from processing prose."""
    found = []
    names = OWNER_LABELS
    for part in node["sections"]:
        for block in part["blocks"]:
            entries = ([{"spans": block["spans"], "depth": 0}] if block["type"] == "para" else
                       block["items"] if block["type"] == "list" else [])
            line = block["line"]
            for entry in entries:
                text = plain(entry["spans"])
                label, colon, value = text.partition(":")
                if entry["depth"] == 0 and colon and label.strip().casefold() in names and value.strip():
                    offset, value_spans = text.index(":") + 1, []
                    for kind, content, target in entry["spans"]:
                        if offset >= len(content):
                            offset -= len(content)
                            continue
                        value_spans.append([kind, content[offset:].lstrip() if not value_spans else content[offset:], target])
                        offset = 0
                    found.append({"spans": value_spans, "line": line, "heading": part["heading"]})
                line += 1 + text.count("\n")
    return found


DATA_KINDS = {"Work", "Foundations", "Population", "Received source", "Commitment record",
              "Subject record", "Decision record", "Run record"}
ATTEMPT_OUTPUT_PATH = re.compile(
    r"^cases/([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)/([0-9]{3})/output/(.+)$"
)


def _visible_item_text(spans_list: list[list[str]]) -> str:
    rebuilt: list[str] = []
    for kind, text, _ in spans_list:
        if kind == "code":
            pad = "`" * (max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)
            rebuilt.append(f"{pad}{text}{pad}")
        else:
            rebuilt.append(text)
    out: list[str] = []
    for kind, seg in segments("".join(rebuilt)):
        if kind == "text":
            out.append(seg)
        elif kind == "code":
            n = len(seg) - len(seg.lstrip("`"))
            out.append(seg[n:-n])
    return "".join(out)


def parse_declared_handoffs(
    step_id: str,
    body: str,
    *,
    first_line: int = 1,
    source_path: str | None = None,
    source_revision: str | None = None,
) -> list[dict]:
    """Parse active `On route` output-to-input mappings with exact 1-based line numbers."""
    rows = _parse_handoff_lines(body, strict=False)
    found = []
    for line_no, route, out_path, target_id, in_slot in rows:
        item = {
            "from_step": step_id,
            "route": route,
            "output": out_path,
            "to_step": target_id,
            "input": in_slot,
            "source_line": first_line + line_no - 1,
        }
        if source_path is not None:
            item["source_path"] = source_path
        if source_revision is not None:
            item["source_revision"] = source_revision
        found.append(item)
    return found


def declared_handoffs(node: dict) -> list[dict]:
    """Read declared `On route` producer-output -> consumer-input mappings without inferring handoffs."""
    found = []
    src_path = node.get("path")
    for part in node.get("sections", []):
        text = part.get("text", "")
        if not text:
            continue
        blocks_list = part.get("blocks") or []
        start_line = blocks_list[0].get("line") if blocks_list else (part.get("line", 1) + (1 if part.get("heading") else 0))
        found.extend(parse_declared_handoffs(node["id"], text, first_line=start_line or 1, source_path=src_path))
    return found


def source_kinds(node: dict) -> list[dict]:
    """Read source-requirement kinds as declared material, pairing `Source input`
    and `Data kind` strictly inside the same contiguous list block."""
    found = []
    for part in node["sections"]:
        for block in part["blocks"]:
            if block.get("type") != "list":
                continue
            source = None
            for item in block.get("items", []):
                if item["depth"] != 0:
                    continue
                cleaned = _visible_item_text(item["spans"])
                label, colon, value = cleaned.partition(":")
                if not colon:
                    continue
                key = label.strip()
                if key == "Source input":
                    source = value.strip()
                elif key == "Data kind":
                    raw = value.strip()
                    found.append({"input": source, "kind": raw if raw in DATA_KINDS else None})
                    source = None
    return found


def short(ref: str) -> str:
    return str(ref).split(":", 1)[-1]


def title_of(node: dict) -> str:
    return node.get("title") or short(node["id"])


def heading_key(part: dict) -> str:
    return (part["heading"] or "").strip().lower()


def step_refs(node: dict) -> dict:
    """Where a step says what it does, who decides and where its routes are explained; the first
    paragraph of the job and authority sections is quoted, never paraphrased."""
    def first(names) -> dict | None:
        return next((p for p in node["sections"] if heading_key(p) in names), None)

    def para(part: dict | None) -> list | None:
        return next((b["spans"] for b in part["blocks"] if b["type"] == "para"), None) if part else None

    authority = first(AUTHORITY)
    place = lambda part: {"heading": part["heading"], "line": part["line"]} if part else None
    return {"job": para(first(JOB)), "authority": authority and {**place(authority), "spans": para(authority)},
            "flow": place(first(FLOW)),
            "execution": [entry for part in node["sections"] if heading_key(part) in PROCESSING
                          for entry in execution(part)]}


def execution(part: dict | None) -> list[dict]:
    """Each top-level list item of the processing section that starts with one of the four execution
    kinds of the Automation boundary. Other wording remains source text; this projection does not classify it."""
    found = []
    for block in part["blocks"] if part else []:
        if block["type"] != "list":
            continue
        line = block["line"]
        for item in block["items"]:
            text = plain(item["spans"])
            head, colon, _ = text.partition(":")
            kind = EXECUTION.get(head.strip().casefold()) if colon and item["depth"] == 0 else None
            if kind:
                found.append({"kind": kind, "spans": item["spans"], "line": line,
                              "heading": part.get("heading"), "heading_line": part.get("line")})
            line += 1 + text.count("\n")
    return found


def annotate(nodes: list[dict], *, revision: str | None = None) -> None:
    """Add template subtitles and, for each step, its own references and its routes as
    [route, target, target title, direction]. Idempotent."""
    by_id = {n["id"]: n for n in nodes}
    order = [n["id"] for n in nodes if _is_step_kind(n["kind"])]
    incoming_map: dict[str, list[dict]] = {sid: [] for sid in order}
    for node in nodes:
        sub_key = "step" if _is_step_kind(node["kind"]) else ("case" if _is_case_kind(node["kind"]) else "")
        known = SUBTITLE.get(sub_key, {})
        for part in node["sections"]:
            part["subtitle"] = known.get(heading_key(part))
        if _is_step_kind(node["kind"]):
            node.update(step_refs(node), routes=route_rows(by_id, order, node["id"]))
            raw_handoffs = node["handoffs"] if "handoffs" in node else declared_handoffs(node)
            handoffs = []
            for ho in raw_handoffs:
                enriched = dict(ho)
                if "source_path" not in enriched and node.get("path"):
                    enriched["source_path"] = node["path"]
                if revision is not None:
                    enriched["source_revision"] = revision
                handoffs.append(enriched)
            node.update(sheet_parts=sheet_parts(node), job_summary=first_sentence(node["job"]), owners=step_owners(node),
                        source_kinds=source_kinds(node), handoffs=handoffs)
            for ho in handoffs:
                if ho["to_step"] in incoming_map:
                    incoming_map[ho["to_step"]].append(ho)
    for sid in order:
        by_id[sid]["incoming_handoffs"] = incoming_map[sid]


def phases(nodes: list[dict], entries: list[dict], *, superseded: bool = False) -> dict:
    """Project Core's single progress derivation."""
    proc_meta = nodes[0].get("meta", {}) if nodes else {}
    res_meta = _result_of(proc_meta)
    steps = {n["id"]: n["meta"] for n in nodes if _is_step_kind(n["kind"])}
    return derive_progress(entries, steps, res_meta, superseded=superseded)


def _step_adj(by_id: dict, order: list[str]) -> dict[str, list[str]]:
    order_set = set(order)
    adj: dict[str, list[str]] = {}
    for sid in order:
        node = by_id.get(sid) or {}
        raw_routes = node.get("routes")
        if isinstance(raw_routes, list):
            targets = [r[1] for r in raw_routes if len(r) >= 2]
        else:
            meta = node.get("meta") or {}
            rmap = meta.get("routes")
            targets = list(rmap.values()) if isinstance(rmap, dict) else []
        adj[sid] = list(dict.fromkeys(t for t in targets if t in order_set and t != sid))
    return adj


def _reach_without(adj: dict[str, list[str]], start: str, blocked: set[str]) -> set[str]:
    if start in blocked:
        return set()
    seen, queue = {start}, deque([start])
    while queue:
        for nxt in adj.get(queue.popleft(), ()):
            if nxt not in blocked and nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def _dominators(adj: dict[str, list[str]], order: list[str], entry: str) -> dict[str, set[str]]:
    reachable = _reach_without(adj, entry, set())
    if entry not in reachable:
        return {}
    preds: dict[str, list[str]] = {u: [] for u in reachable}
    for u in reachable:
        for v in adj.get(u, ()):
            if v in reachable:
                preds[v].append(u)
    dom: dict[str, set[str]] = {u: ({entry} if u == entry else set(reachable)) for u in reachable}
    changed = True
    while changed:
        changed = False
        for u in order:
            if u == entry or u not in reachable or not preds[u]:
                continue
            new_dom = {u} | set.intersection(*(dom[p] for p in preds[u]))
            if new_dom != dom[u]:
                dom[u] = new_dom
                changed = True
    return dom


def _entry_step_id(by_id: dict, order: list[str]) -> str | None:
    if not order:
        return None
    for node in by_id.values():
        if _is_process_kind(node.get("kind")):
            meta = node.get("meta") or {}
            ref = meta.get("entry_ref")
            if isinstance(ref, str) and ref in order:
                return ref
    return min(order, key=lambda sid: by_id.get(sid, {}).get("graph_rank", order.index(sid)))


def _graph_ranks(by_id: dict, adj: dict[str, list[str]], order: list[str], entry: str | None) -> dict[str, int]:
    """Pure graph BFS visit rank from `entry`, independent of `NN-` display prefixes."""
    if all(isinstance((by_id.get(u) or {}).get("graph_rank"), int) for u in order):
        return {u: by_id[u]["graph_rank"] for u in order}
    visited: list[str] = []
    seen: set[str] = set()
    queue = deque([entry] if entry and entry in order else [])
    while queue:
        cur = queue.popleft()
        if cur in seen:
            continue
        seen.add(cur)
        visited.append(cur)
        for nxt in adj.get(cur, ()):
            if nxt not in seen:
                queue.append(nxt)
    for u in order:
        if u not in seen:
            visited.append(u)
    return {u: idx for idx, u in enumerate(visited)}


def direction(by_id: dict, order: list[str], source: str, target: str) -> str:
    """Classify a definition route edge without letting display or tie-break ranks redefine loops.

    - `"end"` for terminal `end:*` targets.
    - `"back"` strictly for self-loops and edges returning to a strict dominator from entry.
    - `"neutral"` whenever `NN-` display prefix ranks tie/reverse or a non-dominated split cycle reverses rank.
    - `"forward"` for acyclic forward edges and forward cycle edges.
    """
    if target not in order:
        return "end"
    if target == source:
        return "back"
    adj = _step_adj(by_id, order)
    entry = _entry_step_id(by_id, order)
    dom = _dominators(adj, order, entry) if entry else {}
    if source in dom and target in dom[source]:
        return "back"
    src_pref = (by_id.get(source) or {}).get("prefix_rank")
    tgt_pref = (by_id.get(target) or {}).get("prefix_rank")
    if src_pref is not None and tgt_pref is not None and src_pref >= tgt_pref:
        return "neutral"
    target_reaches_source = source in _reach_without(adj, target, set())
    if target_reaches_source:
        g_ranks = _graph_ranks(by_id, adj, order, entry)
        if g_ranks[target] < g_ranks[source]:
            return "neutral"
    return "forward"


def route_rows(by_id: dict, order: list[str], step_id: str) -> list[list[str]]:
    return [[route, target, title_of(by_id[target]) if target in by_id else short(target), direction(by_id, order, step_id, target)]
            for route, target, *_ in by_id[step_id]["routes"]]


def map_tree(nodes: list[dict], case: dict | None, view: dict | None) -> dict:
    """Process -> Step -> attempts and routes, each box with its phase key."""
    by_id = {n["id"]: n for n in nodes}
    order = [n["id"] for n in nodes if _is_step_kind(n["kind"])]
    entries = _entries_of(case)
    box = lambda label, kind, phase="", **extra: {"label": label, "kind": kind, "phase": phase, "children": [], **extra}

    def container(kids: list[dict]) -> str:
        found = {k["phase"] for k in kids}
        return "current" if found & {"current", "next"} else "waiting" if "waiting" in found else ""

    ended_target = view.get("end") if view else None
    phase_map = view["phase"] if view and isinstance(view.get("phase"), dict) else {}

    def step(step_id: str) -> dict:
        meta = by_id[step_id]["meta"]
        phase = "" if not case else phase_map.get(step_id, "future")
        flags = [f for f, on in (("gate", meta.get("gate") == "human"), ("sacred", meta.get("customer_touchpoint") == "sacred")) if on]
        node = box(title_of(by_id[step_id]), "as", phase, ref=step_id, flags=flags)
        mine = [(i, e) for i, e in enumerate(entries, 1) if _step_ref(e) == step_id]
        last = mine[-1][1] if mine else None
        last_done = last is not None and last.get("status") == "completed"
        if len(mine) > 1 or (last and not last_done):
            node["children"] += [
                box(f"Attempt {_attempt_num(e)}", "attempt", PHASE_BY_STATUS[e["status"]], attempt=_attempt_num(e), entry=i)
                for i, e in mine
            ]
        chosen_in = {_selected_route(e): _attempt_num(e) for _, e in mine if _selected_route(e)}
        for route, target, target_title, way in route_rows(by_id, order, step_id):
            chosen = bool(last_done and _selected_route(last) == route)
            if phase in ("", "current", "waiting"):
                rphase = {"": "", "current": "option", "waiting": "possible"}[phase]
            elif chosen and phase in ("done", "next", "looped"):
                # A reached end is a fact, not a success: it is marked, never coloured as done.
                rphase = "reached" if way == "end" and ended_target == target else "done"
            else:
                rphase = "past" if phase in ("done", "looped") else "future"
            extra = {"attempt": chosen_in[route]} if route in chosen_in else {}
            node["children"].append(box(route, "route", rphase, route=route, target=target, target_title=target_title,
                                        dir=way, **extra))
        return node

    root = nodes[0]
    step_boxes = [step(s) for s in root["children"]]
    return box(title_of(root), "hp", "reached" if ended_target else container(step_boxes),
               ref=root["id"], children=step_boxes)


def _clean_optional_text(value) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _bound_input_summary(reference: dict) -> dict | None:
    if not isinstance(reference, dict):
        return None
    if "store" in reference:
        return {
            "kind": "external_store",
            "input": reference.get("input"),
            "store": reference.get("store"),
            "key": reference.get("key"),
            "sha256": reference.get("sha256"),
        }
    path = reference.get("path")
    if not isinstance(path, str):
        return None
    revision = reference.get("revision")
    if revision is None and (match := ATTEMPT_OUTPUT_PATH.match(path)):
        return {
            "kind": "attempt_output",
            "input": reference.get("input"),
            "path": path,
            "sha256": reference.get("sha256"),
            "producer_case": match.group(1),
            "producer_step": f"step:{match.group(2)}",
            "producer_number": int(match.group(3)),
            "producer_output": f"output/{match.group(4)}",
        }
    if isinstance(revision, str) and revision:
        return {
            "kind": "versioned_source",
            "input": reference.get("input"),
            "path": path,
            "revision": revision,
            "sha256": reference.get("sha256"),
        }
    return None


def matrix_view(nodes: list[dict], case: dict | None, view: dict | None) -> dict | None:
    """Project an Owner (rows) × Phase (columns) matrix in stable definition order when declared.

    Places `None` (`unassigned` / `unphased`) in the trailing row and trailing column.
    Returns None when neither phase nor owner distinguishes anything, falling back cleanly to the
    route view. Never infers a handoff from owner/phase changes.
    """
    steps = [n for n in nodes if _is_step_kind(n["kind"])]
    if not steps:
        return None
    step_phase = {s["id"]: _clean_optional_text(s["meta"].get("phase")) for s in steps}
    step_owner = {s["id"]: _clean_optional_text(s["meta"].get("owner")) for s in steps}
    has_phase = any(v is not None for v in step_phase.values())
    has_owner = any(v is not None for v in step_owner.values())
    if not has_phase and not has_owner:
        return None
    raw_phases = list(dict.fromkeys(step_phase[s["id"]] for s in steps))
    phase_cols = [p for p in raw_phases if p is not None] + ([None] if None in raw_phases else [])
    raw_owners = list(dict.fromkeys(step_owner[s["id"]] for s in steps))
    owner_rows = [o for o in raw_owners if o is not None] + ([None] if None in raw_owners else [])
    if len(phase_cols) <= 1 and len(owner_rows) <= 1 and not (has_phase and has_owner):
        return None

    entries = _entries_of(case)
    phase_map = view["phase"] if view and isinstance(view.get("phase"), dict) else {}
    all_handoffs = []
    incoming: dict[str, list[dict]] = {s["id"]: [] for s in steps}
    for s in steps:
        for raw in (s.get("handoffs") if "handoffs" in s else declared_handoffs(s)):
            target = raw["to_step"]
            item = {
                **raw,
                "from_title": title_of(s),
            }
            all_handoffs.append(item)
            if target in incoming:
                incoming[target].append(item)

    def project_step(s: dict) -> dict:
        sid = s["id"]
        mine = [(idx, e) for idx, e in enumerate(entries, 1) if _step_ref(e) == sid]
        attempts = []
        for idx, e in mine:
            raw_reads = e.get("read")
            attempts.append({
                "entry": idx,
                "number": _attempt_num(e),
                "status": e["status"],
                "phase": PHASE_BY_STATUS[e["status"]],
                "route": _selected_route(e),
                "bound_inputs": [
                    summary
                    for ref in (raw_reads if isinstance(raw_reads, list) else [])
                    if (summary := _bound_input_summary(ref)) is not None
                ],
            })
        return {
            "id": sid,
            "title": title_of(s),
            "owner": step_owner[sid],
            "phase": step_phase[sid],
            "execution_phase": "" if not case else phase_map.get(sid, "future"),
            "gate": s["meta"].get("gate"),
            "customer_touchpoint": s["meta"].get("customer_touchpoint"),
            "incoming_handoffs": incoming[sid],
            "attempts": attempts,
        }

    rows = []
    for owner in owner_rows:
        cells = []
        for phase_col in phase_cols:
            cell_steps = [
                project_step(s)
                for s in steps
                if step_owner[s["id"]] == owner and step_phase[s["id"]] == phase_col
            ]
            cells.append({"owner": owner, "phase": phase_col, "steps": cell_steps})
        rows.append({"owner": owner, "cells": cells})

    return {
        "phases": phase_cols,
        "owners": owner_rows,
        "rows": rows,
        "handoffs": all_handoffs,
    }


def stand(nodes: list[dict], case: dict | None, view: dict | None) -> dict:
    """Where the case stands, as plain fields for the page's fixed sentences."""
    if case is None:
        return {"kind": "definition"}
    by_id = {n["id"]: n for n in nodes}
    order = [n["id"] for n in nodes if _is_step_kind(n["kind"])]
    entries = _entries_of(case)
    last = entries[-1]
    found = dict.fromkeys((
        "kind", "entry", "entries", "step", "step_title", "number", "gate", "routes",
        "trigger", "continuation_ref", "due", "unknown_due", "status_since",
        "from_step", "from_title", "route", "end", "stage", "achieves_result",
    ))
    found.update(
        entry=len(entries),
        entries=len(entries),
        status_since=_status_since(last),
        stage=view.get("subject_stage", "open"),
        unknown_due=False,
    )
    source = _step_ref(last)
    vstatus = view["status"]
    ended_target = view.get("end")
    achieved = view.get("achieves_result")
    if vstatus in ("between", "ended"):
        found.update(from_step=source, from_title=title_of(by_id[source]), route=_selected_route(last))
    if ended_target:
        found.update(kind="ended", end=short(ended_target), achieves_result=achieved)
        return found
    if vstatus in ("aborted", "superseded"):
        found.update(kind="stopped" if vstatus == "aborted" else "superseded", achieves_result=achieved)
        return found
    step = view.get("step")
    found.update(step=step, step_title=title_of(by_id[step]),
                 gate=by_id[step]["meta"].get("gate"), routes=route_rows(by_id, order, step))
    if vstatus == "between":
        found["kind"] = "next"
    else:
        found.update(kind={"active": "current", "waiting": "waiting"}[vstatus], number=view.get("number"))
        resume = _resume_of(last)
        found.update(
            trigger=resume["trigger"],
            continuation_ref=resume["continuation_ref"],
            due=resume["due"],
            unknown_due=resume["unknown_due"],
        )
    return found


def case_summary(name: str, model: dict, head: str | None) -> dict:
    sel = model["selection"]
    case_sel = sel.get("case")
    summary = {"page": name, "id": case_sel, "issues": model["issues"]}
    if model.get("incomplete_inventory"):
        summary["incomplete_inventory"] = model["incomplete_inventory"]
    if model.get("not_judged"):
        summary["not_judged"] = model["not_judged"]
        return summary
    if model["issues"]:
        return summary
    case = model["case"]
    entries = _entries_of(case)
    summary.update(
        id=case["id"], title=case["title"], revision=sel["revision"], path=case["path"],
        stand=model["stand"], statuses=[e["status"] for e in entries],
        attempt_phases=model["attempt_phases"],
        matches_head=None if head is None else sel["revision"] == f"git-tree:{head}")
    return summary


def due_list(pages: dict[str, dict]) -> list[dict]:
    """Current waits, ordered by their recorded check instant; non-ISO and missing timing stay visible.

    No wall-clock judgement, route selection or record-deadline interpretation.
    """
    rows = []
    for page, model in pages.items():
        if not _is_case_kind(model["kind"]) or model["issues"] or model.get("not_judged"):
            continue
        view = model["view"]
        if view["status"] != "waiting":
            continue
        case = model["case"]
        entry = _entries_of(case)[-1]
        resume = _resume_of(entry)
        rows.append({
            "page": page,
            "id": case["id"],
            "step": view.get("step"),
            "due": resume["due"],
            "unknown_due": resume["unknown_due"],
            "trigger": resume["trigger"],
            "missing_due": resume["due"] is None,
            "_ts": resume["_ts"],
        })
    ordered = sorted(rows, key=lambda r: (r["missing_due"], r["unknown_due"], r["_ts"], r["page"]))
    for row in ordered:
        row.pop("_ts", None)
    return ordered


def incomplete_inventory_list(
    pages: dict[str, dict],
    extra_incomplete: list[dict] | None = None,
) -> list[dict]:
    """Cases and retired/unjudged records whose inventory could not be completely verified."""
    rows = []
    seen_paths: set[str] = set()
    for page, model in pages.items():
        if not _is_case_kind(model.get("kind")):
            continue
        inc = model.get("incomplete_inventory")
        if isinstance(inc, dict):
            row = {"page": page, **inc}
            rows.append(row)
            if isinstance(inc.get("path"), str):
                seen_paths.add(inc["path"])
    for inc in extra_incomplete or ():
        if isinstance(inc, dict) and inc.get("path") not in seen_paths:
            rows.append({"page": None, **inc})
            if isinstance(inc.get("path"), str):
                seen_paths.add(inc["path"])
    return sorted(rows, key=lambda r: (bool(r.get("superseded")), str(r.get("path") or r["page"] or "")))


def funnel(pages: dict[str, dict], records: list[dict] | None = None) -> list[dict]:
    """Count Stage records once by resolved address, with no universal stage order.

    Missing links are not identities. Conflicting reads of one address stay open.
    """
    subjects = {}
    for record in records or []:
        subjects.setdefault(record["record"], set()).add(record["stage"])
    for model in pages.values():
        if not _is_case_kind(model["kind"]) or model["issues"] or model.get("not_judged"):
            continue
        subject = model.get("subject")
        if subject:
            subjects.setdefault(subject["record"], set()).add(subject["stage"])
    groups = {}
    for record, stages in subjects.items():
        stage = next(iter(stages)) if len(stages) == 1 else "open"
        groups.setdefault(stage, []).append(record)
    return [{"stage": stage, "count": len(recs), "records": sorted(recs)}
            for stage, recs in sorted(groups.items())]


def step_queues(pages: dict[str, dict]) -> list[dict]:
    """One queue per step and bound process revision, including empty queues.

    `between` names the unopened successor (number=None); it invents no attempt.
    """
    queues = {}
    for page, model in pages.items():
        if not (_is_process_kind(model["kind"]) or _is_case_kind(model["kind"])) or model["issues"] or model.get("not_judged"):
            continue
        proc_id = model["nodes"][0]["id"]
        tree = model["selection"].get("tree")
        revision = f"git-tree:{tree}" if tree else model["selection"]["revision"]
        view = model.get("view")
        vstatus = view["status"] if view else None
        cur_step = view.get("step") if view else None
        case = model.get("case")
        for node in model["nodes"]:
            if not _is_step_kind(node["kind"]):
                continue
            key = proc_id, revision, node["id"]
            queue = queues.setdefault(key, {"process": proc_id, "revision": revision,
                                            "step": node["id"], "title": title_of(node), "cases": []})
            if view and vstatus in ("active", "waiting", "between") and cur_step == node["id"]:
                queue["cases"].append({"page": page, "id": case["id"],
                                       "status": vstatus, "number": view.get("number")})
    return [queues[key] for key in sorted(queues)]


def as_is_title(model: dict) -> str:
    sel = model["selection"]
    rel = sel["as_is_process"]
    stem = rel.rsplit("/", 1)[-1].removesuffix(".md")
    if model["issues"]:
        return stem
    node = model["nodes"][0]
    name = node["meta"].get("name")
    return name if isinstance(name, str) and name.strip() else node["title"] or stem


def overview(workspace: str, pages: dict[str, dict], heads: dict[str, str | None],
             workspace_issues: list[dict], has_head: bool, as_is_skipped: list[dict] | None,
             schemas: dict[str, dict], *, records: list[dict] | None = None,
             system_views: list[dict] | None = None, workspace_judged: bool = True,
             pin: str | None = None, release: str | None = None,
             not_judged: dict | None = None,
             extra_incomplete: list[dict] | None = None) -> dict:
    """Results, each with its cases, and the as-is process files. No edges between processes:
    Core declares none, and the view does not invent them. Duplicate process IDs match cases
    uniquely by bound `git-tree:<oid>` or fall back to `unassigned` (`unresolved: True`) so a
    case is never misattributed to a sibling definition."""
    processes: list[dict] = []
    by_id: dict[str, list[tuple[dict, str | None]]] = {}
    refused_by_id: set[str] = set()
    refused_heads: set[str] = set()
    historic_by_rev: dict[tuple[str, str], dict] = {}
    for name, model in pages.items():
        if not _is_process_kind(model["kind"]):
            continue
        folder = model["selection"]["folder"]
        col = model["selection"].get("collection") or "processes"
        head = heads.get(f"{col}/{folder}") if f"{col}/{folder}" in heads else heads.get(folder)
        tree = model["selection"].get("tree")
        entry = {"page": name, "folder": folder, "collection": col, "current": True,
                 "issues": model["issues"], "head": head,
                 "same_as_head": None if head is None or tree is None else tree == head, "cases": []}
        if not model["issues"]:
            proc = model["nodes"][0]
            entry.update(id=proc["id"], title=proc["title"], result=_result_of(proc["meta"]),
                         steps=sum(1 for n in model["nodes"] if _is_step_kind(n["kind"])))
            by_id.setdefault(proc["id"], []).append((entry, tree))
        else:
            inferred_slug = re.sub(r"^[0-9]{2}-", "", str(folder))
            if inferred_slug:
                refused_by_id.add(f"process:{inferred_slug}")
            if head:
                refused_heads.add(f"git-tree:{head}")
        processes.append(entry)

    unassigned = []
    for name, model in pages.items():
        if not _is_case_kind(model["kind"]):
            continue
        if model["issues"] or model.get("not_judged"):
            unassigned.append(case_summary(name, model, None))
            continue
        proc, revision = model["nodes"][0], model["selection"]["revision"]
        pid = proc["id"]
        candidates = by_id.get(pid, [])
        has_refused_conflict = pid in refused_by_id or revision in refused_heads
        tree_matches = [
            entry for entry, tree in candidates
            if (tree and f"git-tree:{tree}" == revision) or (entry["head"] and f"git-tree:{entry['head']}" == revision)
        ]
        if len(tree_matches) == 1:
            owner = tree_matches[0]
            owner["cases"].append(case_summary(name, model, owner["head"]))
        elif len(tree_matches) == 0 and len(candidates) == 1 and not has_refused_conflict:
            owner = candidates[0][0]
            owner["cases"].append(case_summary(name, model, owner["head"]))
        elif len(candidates) == 0 and not has_refused_conflict:
            key = (pid, revision)
            if key not in historic_by_rev:
                historic_by_rev[key] = {
                    "page": None, "folder": None, "current": False, "issues": [], "head": None,
                    "same_as_head": None, "cases": [], "id": pid, "revision": revision,
                    "title": proc["title"], "result": _result_of(proc["meta"]),
                    "steps": sum(1 for n in model["nodes"] if _is_step_kind(n["kind"])),
                }
                processes.append(historic_by_rev[key])
            owner = historic_by_rev[key]
            owner["cases"].append(case_summary(name, model, owner["head"]))
        else:
            ambiguous = case_summary(name, model, None)
            ambiguous["unresolved"] = True
            unassigned.append(ambiguous)

    as_is = None
    if as_is_skipped is not None:
        as_is = {
            "pages": [
                {
                    "page": name,
                    "file": m["selection"]["as_is_process"],
                    "title": as_is_title(m),
                    "issues": m["issues"],
                    "evidence_status": None if m["issues"] else m["nodes"][0]["meta"].get("evidence_status"),
                    "analysis": None if m["issues"] else ("bridge" if m.get("bridge") else m["necessity"]["status"]),
                    "rows": 0 if m["issues"] else len(m["necessity"]["rows"]),
                }
                for name, m in pages.items() if m["kind"] == "as-is-process"
            ],
            "skipped": as_is_skipped,
        }
    cases = [m for m in pages.values() if _is_case_kind(m["kind"])]
    current = [a for a in processes if a["current"]]
    population = {
        "processes": len(current),
        "processes_refused": sum(bool(a["issues"]) for a in current),
        "historic": len(processes) - len(current),
        "cases": len(cases),
        "cases_refused": sum(bool(m["issues"]) and not m.get("not_judged") for m in cases),
        "cases_not_judged": sum(bool(m.get("not_judged")) for m in cases),
        "as_is": len(as_is["pages"]) if as_is else 0,
    }
    shown = [m for m in pages.values() if _is_process_kind(m["kind"]) and not m["issues"]]
    proc_count = sum(_is_process_kind(n["kind"]) for m in shown for n in m["nodes"])
    step_count = sum(_is_step_kind(n["kind"]) for m in shown for n in m["nodes"])
    case_count = sum(not m["issues"] and not m.get("not_judged") for m in cases)
    attempt_count = sum(len(_entries_of(m["case"])) for m in cases if not m["issues"] and not m.get("not_judged"))
    counts = {
        "process": proc_count, "result": proc_count, "step": step_count, "case": case_count, "attempt": attempt_count,
    }
    result = {
        "format": "impacts-view/6",
        "kind": "overview",
        "selection": {"workspace": workspace, "head": has_head},
        "workspace_judged": workspace_judged,
        "protocol": {"pin": pin, "release": release},
        "issues": workspace_issues,
        "population": population,
        "processes": processes,
        "unassigned": unassigned,
        "as_is": as_is,
        "due_list": due_list(pages),
        "incomplete_inventory": incomplete_inventory_list(pages, extra_incomplete),
        "funnel": funnel(pages, records),
        "step_queues": step_queues(pages),
        "data_model": data_model(schemas, counts),
    }
    if not_judged is not None:
        result["not_judged"] = not_judged
    if system_views:
        result["system_views"] = system_views
    return result


# ---------- Data model: the packaged schemas, read and never restated ----------

ENTITIES = ("process", "result", "step", "case")
HOMES = {
    "process": "processes/<slug>/CONTEXT.md",
    "result": "processes/<slug>/CONTEXT.md · result",
    "step": "processes/<slug>/<NN-><step>/CONTEXT.md",
    "case": "cases/<slug>/CONTEXT.md",
    "attempt": "cases/<slug>/CONTEXT.md · attempts",
}
PREFIX = re.compile(r"^\^(?:\((?:\?:)?([a-z-]+(?:\|[a-z-]+)*)\)|([a-z-]+)):")
POINTS = {*ENTITIES, "attempt", "end", "stage", "stand", "git-tree"}


def targets(schema: dict, defs: dict) -> list[str]:
    """What a field's values or keys point to, read from its $ref and prefix patterns."""
    found = []
    ref = schema.get("$ref", "")
    if ref.startswith("urn:impacts:schema:") and "#" not in ref:
        found.append(ref.split(":")[3])
    elif ref.startswith("#/$defs/"):
        name = ref.removeprefix("#/$defs/")
        found += [name] if "properties" in defs[name] else targets(defs[name], defs)
    for key in ("items", "additionalProperties", "propertyNames"):
        if isinstance(schema.get(key), dict):
            found += targets(schema[key], defs)
    if match := PREFIX.match(schema.get("pattern", "")):
        found += (match.group(1) or match.group(2)).split("|")
    return [kind for kind in dict.fromkeys(found) if kind in POINTS]


def entity(name: str, schema: dict, defs: dict, count: int) -> dict:
    required, fields = schema.get("required", []), schema["properties"]
    return {"name": name, "home": HOMES[name], "count": count, "required": required,
            "optional": [f for f in fields if f not in required],
            "refers": [[f, kind] for f, s in fields.items() if f != "id" for kind in targets(s, defs)]}


def data_model(schemas: dict[str, dict], counts: dict[str, int]) -> list[dict]:
    """One row per Core file kind and per list item kind inside it, in definition order."""
    rows = []
    for name in ENTITIES:
        schema = schemas[name]
        defs = schema.get("$defs", {})
        rows.append(entity(name, schema, defs, counts.get(name, 0)))
        for field in schema["properties"].values():
            item = field.get("items", {}).get("$ref", "")
            if item.startswith("#/$defs/"):
                child = item.removeprefix("#/$defs/")
                rows.append(entity(child, defs[child], defs, counts.get(child, 0)))
    return rows


# ---------- Necessity: the analysis table of an as-is process, read, never judged ----------

LABELS = ("open", "hypothesis", "reported", "verified")  # weakest first
NAMES = {"analysis": {"analyse", "analysis"}, "conditions": {"geforderte bedingungen", "required conditions"},
         "activities": {"tätigkeiten in ablaufreihenfolge", "activities in flow order"}}
NUMBER_COLUMNS = ("nr.", "no.")
HEADS = {"analysis": ([NUMBER_COLUMNS[0], "dient", "ergebnisarbeit", "koordination", "fehlerfolge", "doppelung", "überschuss",
                       "vorgeschlagene maßnahme"],
                      [NUMBER_COLUMNS[1], "serves", "result work", "coordination", "failure demand", "duplicate", "excess", "proposed move"]),
         "conditions": (["id", "bedingung", "urheber und grundlage", "evidenz"], ["id", "condition", "imposed by and basis", "evidence"]),
         "activities": ([NUMBER_COLUMNS[0], "tätigkeit"], [NUMBER_COLUMNS[1], "activity"])}
MARK = {"ja": "yes", "yes": "yes", "nein": "no", "no": "no", "offen": "open", "open": "open"}
LEADING = re.compile(r"^\W*([A-Za-zÄÖÜäöüß]+)")
CODE_LIKE = re.compile(r"[A-Z]{1,3}\d+")
# A proposed move names its target steps as `step:<slug>` or proposes removal with `removed`.
TARGET = re.compile(r"(?<![\w:-])step:([a-z0-9]+(?:-[a-z0-9]+)*)(?![\w:/-]|\.[\w])")
REMOVED = ("removed",)
REMOVED_TOKENS = frozenset(REMOVED)


def plain(spans: list[list[str]]) -> str:
    return "".join(text for _, text, _ in spans)


def normal(spans: list[list[str]]) -> str:
    return plain(spans).strip().lower().removesuffix("?").strip()


def labels(cells: list[list[list[str]]]) -> list[str]:
    found = []
    for spans in cells:
        for kind, text, _ in spans:
            if kind == "code" and text in LABELS and text not in found:
                found.append(text)
    return found


def answer(spans: list[list[str]]) -> dict:
    """The leading word decides the marker; every other word stays in `spans`. `more`: the cell
    says more than its leading word and its evidence labels."""
    match = LEADING.match(plain(spans))
    word = match.group(1) if match else ""
    mark, found = MARK.get(word.casefold(), "other"), labels([spans])
    solid = mark == "yes" and bool(found) and min(found, key=LABELS.index) == "verified"
    rest = "".join(text for kind, text, _ in spans if not (kind == "code" and text in LABELS))
    lead = LEADING.match(rest)
    tail = rest[lead.end():] if lead and lead.group(1) == word else rest
    return {"mark": mark, "word": word, "labels": found, "spans": spans, "solid": solid, "more": bool(re.search(r"\w", tail))}


# Leading phrases are the capture interface, not classifications inferred from prose.
SEPARATION = {"yes, required": "required", "ja, erforderlich": "required",
              "yes, today only": "today", "ja, nur heute": "today"}
BASIS = {"recipient acceptance": "recipient", "third-party obligation": "third-party",
         "own rule, confirmed": "confirmed", "own rule, open": "open",
         "abnahme durch den empfänger": "recipient", "die abnahme durch den empfänger": "recipient",
         "pflicht eines dritten": "third-party",
         "eigene regel, bestätigt": "confirmed", "eigene regel, offen": "open"}
MINIMIZE_ROWS = (
    "Failure demand",
    "Duplicate",
    "Neither result work nor coordination",
    "Coordination separated only by today's roles, systems, access or schedule",
    "Work that only an own rule requires, not yet confirmed by its owner for this scope",
    "Excess",
    "Coordination across a required separation",
    "Result work for a recipient condition, a third-party obligation or an own rule its owner has confirmed",
)
# Maintained EN + DE proposal verbs without template sample sentences (`P5 A-10`).
MOVE_NAMES = {
    "correct": (1,),
    "fix": (1,),
    "keep": (2, 7, 8),
    "remove": (3,),
    "remove the separation": (4,),
    "combine": (4,),
    "ask": (5,),
    "trim": (6,),
    "korrigieren": (1,),
    "behalten": (2, 7, 8),
    "entfernen": (3,),
    "trennung aufheben": (4,),
    "zusammenlegen": (4,),
    "fragen": (5,),
    "kürzen": (6,),
}
def _prefix(text: str, vocabulary: dict) -> str | None:
    text = text.strip().casefold()
    return next((value for key, value in vocabulary.items()
                 if text.startswith(key) and (len(text) == len(key) or not text[len(key)].isalnum())), None)


def _match_move(proposal: str) -> str | None:
    """Match only affirmative leading EN/DE proposal verbs (`P5`)."""
    ordered = {name: name for name in sorted(MOVE_NAMES, key=len, reverse=True)}
    return _prefix(proposal, ordered)


def minimize(row: dict, conditions: dict) -> dict:
    """First applicable prose-table row; an unknown earlier premise blocks later rows.
    Returns explicit `unrecognized` when a proposal starts with no recognized EN/DE move verb."""
    answers = row["answers"]
    work, coordination, failure, duplicate, excess = ("open" if "open" in a["labels"] else a["mark"] for a in answers)

    def result(number=None, missing=None):
        proposal = plain(row["move"]["spans"])
        move = _match_move(proposal)
        alternatives = MOVE_NAMES.get(move, ())
        mismatch = bool(alternatives and number not in alternatives)
        return {
            "row": number,
            "reason": missing,
            "mismatch": bool(number and mismatch),
            "unrecognized": move is None,
        }

    for number, mark in ((1, failure), (2, duplicate)):
        if mark not in {"yes", "no"}:
            return result(missing=MINIMIZE_ROWS[number - 1])
        if mark == "yes":
            return result(number)
    if work == coordination == "no":
        return result(3)
    if "yes" not in {work, coordination}:
        return result(missing=MINIMIZE_ROWS[2])
    if coordination not in {"yes", "no"}:
        return result(missing=MINIMIZE_ROWS[3])
    separation = _prefix(plain(answers[1]["spans"]), SEPARATION) if coordination == "yes" else None
    if coordination == "yes" and separation is None:
        return result(missing=MINIMIZE_ROWS[3])
    if separation == "today":
        return result(4)
    bases = []
    for cid in row["serves"]["ids"]:
        condition = conditions[cid]
        if condition["status"] != "found":
            return result(missing=MINIMIZE_ROWS[4])
        bases.append(_prefix(plain(condition["cells"][1]), BASIS))
    if not bases or row["serves"]["unknown"] or None in bases:
        return result(missing=MINIMIZE_ROWS[4])
    if all(b in {"confirmed", "open"} for b in bases) and "open" in bases:
        return result(5)
    if excess not in {"yes", "no"}:
        return result(missing=MINIMIZE_ROWS[5])
    if excess == "yes":
        return result(6)
    if separation == "required":
        return result(7)
    return result(8)


def _scopes(node: dict, kind: str) -> list[list[tuple[int, int, dict]]]:
    """For each heading block named like `kind`, the blocks after it up to the next heading."""
    found, current = [], None
    for s, part in enumerate(node["sections"]):
        current = None
        for b, block in enumerate(part["blocks"]):
            if block["type"] == "heading":
                current = None
                if normal(block["spans"]) in NAMES[kind]:
                    current = [(s, b, block)]
                    found.append(current)
            elif current is not None:
                current.append((s, b, block))
    return found


def _shaped(block: dict, kind: str) -> bool:
    head = [normal(c) for c in block["head"] or []]
    return any(head[:len(shape)] == shape if kind == "activities" else head == shape for shape in HEADS[kind])


def _named_tables(node: dict, kind: str) -> list[tuple[int, int, dict]]:
    return [item for scope in _scopes(node, kind) for item in scope[1:]
            if item[2]["type"] == "table" and _shaped(item[2], kind)]


def _unique(items) -> list:
    return list(dict.fromkeys(items))


def _move_prose(spans: list[list[str]], ranges: list[tuple[int, int]]) -> list[list[str]]:
    """Remove exactly the whole-text target ranges, retaining original spans separately."""
    result, offset, index = [], 0, 0
    for kind, text, ref in spans:
        finish, cursor, kept = offset + len(text), offset, []
        while index < len(ranges) and ranges[index][0] < finish:
            start, end = ranges[index]
            if start > cursor:
                kept.append(text[cursor - offset:start - offset])
            cursor = max(cursor, min(end, finish))
            if end <= finish:
                index += 1
            else:
                break
        if cursor < finish:
            kept.append(text[cursor - offset:])
        visible = "" if kind == "code" and text.strip() in REMOVED_TOKENS else "".join(kept)
        result.append([kind, visible, ref])
        offset = finish
    return result


def necessity(node: dict) -> dict:
    """The stored analysis as rows of markers, each answer kept whole. Unsupported shapes stay verbatim."""
    result = {"status": "none", "reason": None, "at": None, "heading_line": None, "conditions": None,
              "conditions_at": None, "conditions_tables": [], "activities": {}, "activities_at": None,
              "activities_tables": [], "duplicate_nrs": [], "rows": [],
              "mapping": [], "open_count": 0}
    if found := _named_tables(node, "conditions"):
        result["conditions_tables"] = [list(item[:2]) for item in found]
        result["conditions_at"] = result["conditions_tables"][0]
        result["conditions"] = {}
        for _, _, table in found:
            for k, cells in enumerate(table["rows"]):
                condition = result["conditions"].setdefault(plain(cells[0]).strip(), {"declarations": []})
                condition["declarations"].append({"cells": cells[1:], "labels": labels(cells[1:]), "line": table["line"] + 2 + k})
        for condition in result["conditions"].values():
            declarations = condition["declarations"]
            condition.update(status="found" if len(declarations) == 1 else "ambiguous",
                             **(declarations[0] if len(declarations) == 1 else
                                {"cells": [], "labels": [], "line": declarations[0]["line"]}))
    if found := _named_tables(node, "activities"):
        result["activities_tables"] = [list(item[:2]) for item in found]
        result["activities_at"] = result["activities_tables"][0]
        records = [(plain(cells[0]).strip(), {"name": plain(cells[1]).strip(), "line": table["line"] + 2 + k})
                   for _, _, table in found for k, cells in enumerate(table["rows"])]
        numbers = [nr for nr, _ in records]
        result["duplicate_nrs"] = _unique(n for n in numbers if numbers.count(n) > 1)
        for nr, activity in records:
            result["mapping"].append({"nr": nr, "activity": activity, "analysis_rows": [],
                                      "status": "ambiguous-activity" if nr in result["duplicate_nrs"] else "missing-analysis"})
            if nr not in result["duplicate_nrs"]:
                result["activities"][nr] = activity
    scopes = _scopes(node, "analysis")
    if not scopes:
        return result
    result["heading_line"] = scopes[0][0][2]["line"]
    tables = [item for scope in scopes for item in scope[1:] if item[2]["type"] == "table"
              or (item[2]["type"] == "text" and item[2]["text"].lstrip().startswith("|"))]
    if not tables:
        result["reason"] = "no-table"
        return result
    s, b, table = tables[0]
    result["at"] = [s, b]
    reason = "several" if len(tables) > 1 else "unreadable" if table["type"] != "table" else None if _shaped(table, "analysis") else "shape"
    if reason:
        result.update(status="unsupported", reason=reason)
        return result
    known = set(result["conditions"] or {})
    for k, cells in enumerate(table["rows"]):
        nr, ids, unknown = plain(cells[0]).strip(), *condition_refs(plain(cells[1]), known)
        targets = list(TARGET.finditer(plain(cells[7])))
        result["rows"].append({
            "nr": nr, "line": table["line"] + 2 + k, "activity": result["activities"].get(nr),
            "serves": {"spans": cells[1], "ids": ids, "unknown": unknown},
            "answers": [answer(c) for c in cells[2:7]],
            "move": {"spans": cells[7], "labels": labels([cells[7]]), "targets": _unique(match.group(1) for match in targets),
                     "prose": _move_prose(cells[7], [match.span() for match in targets]),
                     "removed": any(kind == "code" and text.strip() in REMOVED_TOKENS for kind, text, _ in cells[7]), "resolved": None}})
    for row in result["rows"]:
        row["minimize"] = minimize(row, result["conditions"] or {})
    reconcile_ist(result)
    result["status"] = "table"
    result["open_count"] = sum(a["mark"] == "open" for row in result["rows"] for a in row["answers"])
    return result


def condition_refs(text: str, known: set[str]) -> tuple[list[str], list[str]]:
    """Declared IDs named whole, in reading order; `C1` never stands in for `C1-extra`.
    Joined punctuation can be an identity: unknown composites remain gaps, not inferred delimiters."""
    bound = lambda cid: re.compile(rf"(?<![\w-]){re.escape(cid)}(?![\w-])")
    candidates = [(m.start(), m.end(), cid) for cid in known for m in bound(cid).finditer(text)]
    qualified = list(re.finditer(r"[\w-]+(?:[.:/]+[\w-]+)+", text))
    hits = []
    # IDs have no additional punctuation grammar. Prefer the complete declared name
    # when another declared name matches inside it, then restore source reading order.
    for start, end, cid in sorted(candidates, key=lambda hit: (-(hit[1] - hit[0]), hit[0], hit[2])):
        if any(start < m.end() and m.start() < end and not (start <= m.start() and m.end() <= end)
               for m in qualified):
            continue
        if not any(start < other_end and other_start < end for other_start, other_end, _ in hits):
            hits.append((start, end, cid))
    hits.sort()
    inside = lambda m: any(start <= m.start() and m.end() <= end for start, end, _ in hits)
    gaps = [m for m in qualified if not inside(m) and
            (any(CODE_LIKE.fullmatch(part) for part in re.split(r"[.:/]+", m.group(0))) or
             any(start < m.end() and m.start() < end for start, end, _ in candidates))]
    unknown = gaps + [m for m in re.finditer(r"[\w-]+", text) if not inside(m) and CODE_LIKE.fullmatch(m.group(0))
                      and not any(gap.start() <= m.start() and m.end() <= gap.end() for gap in gaps)]
    return _unique(cid for _, _, cid in hits), _unique(m.group(0) for m in sorted(unknown, key=lambda m: m.start()))


def reconcile_ist(result: dict) -> None:
    """Bind analysis rows to the captured inventory only when both numbers are unique.
    Missing, duplicate and orphan rows stay visible, without a target assignment."""
    analyses = {}
    for k, row in enumerate(result["rows"]):
        analyses.setdefault(row["nr"], []).append(k)
    captured = {item["nr"] for item in result["mapping"]}
    for nr, indices in analyses.items():
        if nr not in captured:
            result["mapping"].append({"nr": nr, "activity": None, "analysis_rows": indices, "status": "orphan-analysis"})
    for item in result["mapping"]:
        indices = item["analysis_rows"] = analyses.get(item["nr"], [])
        if item["activity"] is not None:
            item["status"] = ("ambiguous-activity" if item["nr"] in result["duplicate_nrs"] else
                              "missing-analysis" if not indices else "ambiguous-analysis" if len(indices) != 1 else "found")
        for k in indices:
            result["rows"][k]["mapping"] = item["status"]


def link_ist(pages: dict[str, dict]) -> None:
    """Resolve each target step of every as-is analysis against the processes of the same view, all read
    from the working files. A step found in no or in several processes stays a gap; each found step
    lists the as-is rows that name it. Nothing is matched by title."""
    steps_by_slug: dict[str, list] = {}
    for name, model in pages.items():
        if _is_process_kind(model["kind"]) and not model["issues"]:
            for node in model["nodes"]:
                if _is_step_kind(node["kind"]):
                    steps_by_slug.setdefault(short(node["id"]), []).append((name, model, node))
    for name, model in pages.items():
        if model["kind"] != "as-is-process" or model["issues"]:
            continue
        file_rel = model["selection"]["as_is_process"]
        for index, row in enumerate(model["necessity"]["rows"]):
            resolved = []
            for slug in row["move"]["targets"] if row["mapping"] == "found" else []:
                hits = steps_by_slug.get(slug, [])
                if len(hits) != 1:
                    ref = hits[0][2]["id"] if hits else f"step:{slug}"
                    resolved.append({"ref": ref, "status": "missing" if not hits else "ambiguous"})
                    continue
                page, proc, node = hits[0]
                resolved.append({"ref": node["id"], "status": "found", "page": page, "title": title_of(node),
                                 "process": title_of(proc["nodes"][0]), "gate": node["meta"].get("gate") == "human",
                                 "touchpoint": node["meta"].get("customer_touchpoint"),
                                 "execution": _unique(e["kind"] for e in node["execution"])})
                node.setdefault("ist", []).append({"page": name, "nr": row["nr"], "file": file_rel,
                                                   "activity": row["activity"]["name"] if row["activity"] else None,
                                                   "row": row, "index": index, "heading_line": model["necessity"]["heading_line"],
                                                   "heading": plain(next(b["spans"] for p in model["nodes"][0]["sections"]
                                                                         for b in p["blocks"] if b["line"] == model["necessity"]["heading_line"]))})
            row["move"]["resolved"] = resolved
