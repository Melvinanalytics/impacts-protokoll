"""Local fixed-output offer demonstration; no production engine or human authority."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Context, Decimal, DecimalException, Inexact, InvalidOperation, Overflow, localcontext
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from impacts_protocol import file_references, init_workspace, validate

sys.path.insert(0, str(ROOT / "06_evaluations"))
from impacts_protocol.version import protocol_release
from reference_files import HandoffMapping, can_continue, content_digest as digest, git, parse_handoff_mappings, valid_for
from impacts_protocol.io import load_frontmatter_and_body, parse_frontmatter

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SOURCE_BLOCKS = {
    "Concrete Vorgang inputs": ("json", "data.json"),
    "Document blank": ("text", "template.de.md"),
    "English document blank": ("text", "template.en.md"),
}
CASE = "cases/angebot-001"
VORGANG = CASE
APP = "processes/angebot-erstellen"
OUTPUT = f"{CASE}/entwerfen/001/output"
PACKET = ("angebot.md", "pruefbericht.json", "herkunft.json")
MAPPINGS = [f"On route `bestanden`: `output/{name} -> step:freigeben:material/{name}`." for name in PACKET]
EXPECTED_MAPPINGS = [HandoffMapping("bestanden", f"output/{name}", "freigeben", f"material/{name}") for name in PACKET]
OPEN_BODIES = (
    "Entwurf in Bearbeitung. Versand ist ausgeschlossen.",
    "Draft in progress. Sending is outside this case.",
    "Entwurf in Bearbeitung; Freigabe und Versand stehen aus.",
    "Draft in progress; approval and sending remain pending.",
)
UNITS = {"P-10": {"de": "Stück", "en": "piece"}, "S-20": {"de": "Stunde", "en": "hour"}}
# Supported fixed blanks are pinned with the renderer, not resolved from live docs.
TEMPLATE_SHA256 = {
    "de": "98e6c57987208b7082727a1171aba2069336ff1484c5daeed74d9f9d20d12b4b",
    "en": "c614c716410c939939bc29bc8e389d0cd93a23c351daf38c29a200deeb0a1363",
}


def block(heading: str, kind: str) -> str:
    expected_kind, filename = SOURCE_BLOCKS[heading]
    if kind != expected_kind:
        raise ValueError("unsupported fixture block kind")
    return (FIXTURES / filename).read_text(encoding="utf-8").removesuffix("\n")


def fixture() -> dict:
    return read_json(block("Concrete Vorgang inputs", "json"))


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def read_json(payload):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key!r}")
            result[key] = value
        return result

    def reject(token):
        raise ValueError(f"invalid JSON number: {token}")

    return json.loads(payload, parse_float=str, parse_constant=reject, object_pairs_hook=unique)


def write_context(path: Path, data: dict, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n" + yaml.safe_dump(data, allow_unicode=True, sort_keys=False) + "---\n\n" + body + "\n",
        encoding="utf-8",
    )


def fill_offer(template: str, values: dict, *, language: str = "de") -> str:
    """Pure local calculation/rendering; source facts and approval remain unverified."""
    if language not in {"en", "de"}:
        raise ValueError("unsupported working language")
    if not isinstance(values, dict):
        raise ValueError("missing offer input")
    for key, pattern in (("offer_id", r"O-\d+"), ("customer_id", r"C-\d+"), ("request_ref", r"AN-\d+")):
        if not isinstance(values.get(key), str) or not re.fullmatch(pattern, values[key]):
            raise ValueError("invalid offer identity")
    if type(values.get("version")) is not int or values["version"] < 1:
        raise ValueError("invalid offer version")
    if not isinstance(values.get("items"), list) or not values["items"]:
        raise ValueError("missing offer input")
    declared_currency = values.get("currency") if "currency" in values else None
    if "currency" in values and (
        not isinstance(declared_currency, str) or not re.fullmatch(r"[A-Z]{2,5}", declared_currency)
    ):
        raise ValueError("incompatible unit or currency")
    positions, ids, total, currency = [], set(), Decimal(0), declared_currency
    with localcontext(Context(prec=50, traps=[Inexact, InvalidOperation, Overflow])):
        for item in values["items"]:
            if not isinstance(item, dict):
                raise ValueError("invalid offer position")
            item_id = item.get("item_id")
            if (
                not isinstance(item_id, str)
                or not re.fullmatch(r"OI-\d+", item_id)
                or item_id in ids
                or not re.fullmatch(r"PREIS-\d+", str(item.get("price_source", "")))
            ):
                raise ValueError("missing or duplicate position identity/source")
            ids.add(item_id)
            references = [(key, item[key]) for key in ("product_id", "service_id") if item.get(key)]
            if len(references) != 1 or references[0] not in (("product_id", "P-10"), ("service_id", "S-20")):
                raise ValueError("unknown or ambiguous catalog reference")
            kind = references[0][1]
            item_currency = item.get("currency")
            if (
                item.get("unit") != UNITS[kind]["de"]
                or not isinstance(item_currency, str)
                or not re.fullmatch(r"[A-Z]{2,5}", item_currency)
                or (currency is not None and item_currency != currency)
            ):
                raise ValueError("incompatible unit or currency")
            currency = item_currency
            if item.get("quantity") in (None, "") or item.get("unit_price") in (None, ""):
                raise ValueError("missing quantity or price")
            if any(
                type(item[key]) not in (str, int) or (isinstance(item[key], str) and "_" in item[key])
                for key in ("quantity", "unit_price")
            ):
                raise ValueError("invalid quantity or price")
            try:
                quantity = Decimal(item["quantity"]) or Decimal(0)
                price = Decimal(item["unit_price"]) or Decimal(0)
                if any(not number.is_finite() or number < 0 for number in (quantity, price)):
                    raise ValueError("invalid quantity or price")
                price = price.quantize(Decimal(".01"))
                amount = (quantity * price).quantize(Decimal(".01"))
                total = (total + amount).quantize(Decimal(".01"))
                if not all(n.is_finite() for n in (price, amount, total)):
                    raise ValueError("invalid quantity or price")
            except Inexact as exc:
                raise ValueError("rounding rule required") from exc
            except DecimalException as exc:
                raise ValueError("invalid quantity or price") from exc
            unit = UNITS[kind][language]
            quantity_unit = unit if quantity == 1 or unit == "Stück" else unit + ("n" if language == "de" else "s")
            positions.append(
                f"{item_id}: {kind}: {quantity} {quantity_unit} × {price:.2f} {currency}/{unit} = {amount:.2f} {currency}"
            )
    replacements = {key: str(values[key]) for key in ("offer_id", "version", "customer_id", "request_ref")}
    replacements.update(positions="\n".join(positions), total=f"{total:.2f}", currency=currency)
    result = template
    for key, value in replacements.items():
        result = result.replace("{{" + key + "}}", value)
    if "{{" in result or "}}" in result:
        raise ValueError("unfilled placeholder")
    return result


def commit_files(root, message, *paths):
    git(root, "add", "--", *paths)
    git(
        root,
        "-c",
        "user.name=IMPACTS synthetic fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        message,
        "--only",
        "--",
        *paths,
    )
    return git(root, "rev-parse", "HEAD")


def _reject_floats(value: object) -> None:
    if isinstance(value, float):
        raise ValueError("binary float input is not allowed; supply exact decimal text or integer")
    if isinstance(value, dict):
        for item in value.values():
            _reject_floats(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _reject_floats(item)


def open_offer(target: Path, values: dict, language: str) -> Path:
    _reject_floats(values)
    de = language == "de"
    template = block("Document blank" if de else "English document blank", "text")
    sources = {
        "data.json": encode(values),
        "template.md": template,
        "language.md": f"Working language: {language}\n",
        "renderer.py": Path(__file__).read_text(encoding="utf-8"),
        "language-contract.md": (ROOT / "02_protocol/language.md").read_text(encoding="utf-8"),
    }
    root = init_workspace(target, language=language)
    for name, text in sources.items():
        path = root / "foundations" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    write_context(
        root / "CONTEXT.md",
        {"type": "workspace", "protocol": protocol_release()},
        f"Working language: {language}\n\nForm: foundations/ Knowledge Bundle per topic\n"
        + ("[Grundlagen](foundations/CONTEXT.md)" if de else "[Sources](foundations/CONTEXT.md)"),
    )
    (root / "foundations/CONTEXT.md").write_text(
        (
            "# Synthetische Angebotsquellen\n\n## Was laden\n\nZum Nachrechnen die fünf Quellen und ihre Herkunft lesen.\n\n## Übersicht\n\n"
            if de
            else "# Synthetic offer sources\n\n## What to load\n\nRead the five sources and their provenance to reproduce the draft.\n\n## Overview\n\n"
        )
        + "\n".join(f"[{name}]({name})" for name in sources)
        + "\n",
        encoding="utf-8",
    )
    summary = "Menschlich freigegebener interner Angebotsentwurf" if de else "Human-approved internal offer draft"
    scope = f"Ziel: {summary}. Versand ist nicht erlaubt." if de else f"Target: {summary}. Sending is not permitted."
    acceptance = (
        [
            "Die geprüften Fassungen von material/angebot.md, material/pruefbericht.json und material/herkunft.json liegen als gebundene Eingaben bei step:freigeben vor.",
            "Die verantwortliche Person hat ihre Freigabe für diese Eingaben in output/entscheidung.md von step:freigeben begründet. Die gewählte Route approved nach end:entwurf-freigegeben ist aufgezeichnet.",
        ]
        if de
        else [
            "The checked revisions of material/angebot.md, material/pruefbericht.json and material/herkunft.json are bound inputs at step:freigeben.",
            "The responsible person records approval of those inputs with reasons in output/entscheidung.md at step:freigeben. The selected approved route to end:entwurf-freigegeben is recorded.",
        ]
    )
    write_context(
        root / APP / "CONTEXT.md",
        {
            "type": "process",
            "id": "process:angebot-erstellen",
            "result": {
                "summary": summary,
                "metric": "Durchlaufzeit" if de else "Lead time",
                "acceptance": acceptance,
                "achieved": ["end:entwurf-freigegeben"],
            },
            "entry_ref": "step:entwerfen",
        },
        scope,
    )
    inputs = [f"material/{name}" for name in sources] + ["material/herkunft.json"]
    write_context(
        root / APP / "entwerfen/CONTEXT.md",
        {
            "type": "step",
            "id": "step:entwerfen",
            "inputs": inputs,
            "outputs": [f"output/{name}" for name in PACKET],
            "check": "checked_offer bestätigt Eingabebindung, Identität, Einheiten, Rechnung und exakte deutsche Ausgabe."
            if de
            else "checked_offer confirms input binding, identity, units, calculation and exact English output.",
            "routes": {"bestanden": "step:freigeben", "fehlerhaft": "end:ungeklaert"},
        },
        (
            "MUST: Vor Übergabe an die menschliche Prüfung müssen gebundene Eingaben, Rechnung und deutsche Ausgabe geprüft sein.\n"
            "Basis: Dieser gebundene Beispielvertrag, material/language-contract.md und material/renderer.py gelten ausschließlich für den synthetischen internen Entwurf.\n"
            "Prüfung: Das lokale Harness führt checked_offer aus und bindet den tatsächlichen Bericht output/pruefbericht.json an Eingaben, Regeln und Ausgabe.\n"
            "Fehlerfolge: Keine Übergabe; der aktuelle Schritt bleibt aktiv. Eine spätere Schließung über fehlerhaft führt nach end:ungeklaert.\n"
            if de
            else "MUST: Before human review, verify bound inputs, calculation and English output.\n"
            "Basis: This bound example contract, material/language-contract.md and material/renderer.py apply only to the synthetic internal draft.\n"
            "Check: The local harness executes checked_offer and binds the actual output/pruefbericht.json report to inputs, rules and output.\n"
            "Failure: No handoff; the current step stays active. A later closure through fehlerhaft leads to end:ungeklaert.\n"
        )
        + "Working language: "
        + language
        + "\n"
        + "\n".join(MAPPINGS),
    )
    write_context(
        root / APP / "freigeben/CONTEXT.md",
        {
            "type": "step",
            "id": "step:freigeben",
            "inputs": [f"material/{name}" for name in PACKET],
            "outputs": ["output/entscheidung.md"],
            "gate": "human",
            "check": "Die benannte Person entscheidet über den geprüften internen Entwurf und begründet approved oder rejected in output/entscheidung.md."
            if de
            else "The named reviewer decides on the checked internal draft and records approved or rejected with reasons in output/entscheidung.md.",
            "routes": {"approved": "end:entwurf-freigegeben", "rejected": "end:abgelehnt"},
        },
        "Die für den Angebotsprozess verantwortliche Person benennen und ihre Befugnis prüfen. Angebot, Prüfbericht und Herkunft lesen. Die Entscheidung steht aus. Versand ist ausgeschlossen."
        if de
        else "Identify the offer-process owner and verify their authority. Read the offer, check report and provenance. The decision remains pending. Sending is outside this case.",
    )
    git(root, "init", "-q")
    commit = commit_files(root, "Synthetic offer inputs and process", ".")
    directory = root / "foundations"
    provenance = {
        name: {"revision": commit, "path": f"foundations/{name}", "sha256": digest(text.encode())}
        for name, text in sources.items()
    }
    (directory / "herkunft.json").write_text(encode(provenance), encoding="utf-8")
    with (directory / "CONTEXT.md").open("a", encoding="utf-8") as router:
        router.write("[Herkunft](herkunft.json)\n" if de else "[Provenance](herkunft.json)\n")
    recorded = commit_files(root, "Record origins of the five synthetic sources", "foundations")
    protocol = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--show-toplevel", "HEAD"], capture_output=True, text=True
    )
    reference = protocol.stdout.splitlines()
    protocol_ref = (
        reference[1]
        if protocol.returncode == 0 and len(reference) == 2 and Path(reference[0]).resolve() == ROOT.resolve()
        else ("nicht versioniert" if de else "unversioned")
    )
    protocol_link = quote(Path(os.path.relpath(ROOT / "CONTEXT.md", root.resolve())).as_posix(), safe="/")
    architect_link = quote(
        Path(os.path.relpath(ROOT / "02_protocol/impacts-architect/SKILL.md", root.resolve())).as_posix(), safe="/"
    )
    with (root / "CONTEXT.md").open("a", encoding="utf-8") as router:
        router.write(
            ("\n## Synthetisches Angebotsbeispiel\n\n" if de else "\n## Synthetic offer example\n\n")
            + f"[Process]({APP}/CONTEXT.md) · ["
            + ("Aktueller Fall" if de else "Current case")
            + f"]({CASE}/CONTEXT.md)\n\n"
            + ("Gebundene Quelldateien: " if de else "Bound source files: ")
            + "[data.json](foundations/data.json) · [renderer.py](foundations/renderer.py)\n\n"
            + ("Quellrevision: " if de else "Source revision: ")
            + f"`{commit}`.\n\n"
            + ("Protokoll-Navigation: " if de else "Protocol navigation: ")
            + f"[CONTEXT.md]({protocol_link}) · [Architect]({architect_link}). "
            + ("Checkout-Referenz: " if de else "Checkout reference: ")
            + f"`{protocol_ref}`. "
            + (
                "Diese Links zeigen lebende Referenzseiten; sie binden keine zusätzlichen Eingaben des Falls. Die Renderer-Kopie ist gebundene Evidenz, kein eigenständiges Programm. Das Beispiel wird im vollständigen Protokoll-Checkout ausgeführt.\n"
                if de
                else "These links open live reference pages; they bind no additional case inputs. The renderer copy is bound evidence, not a standalone program. Execute the example from the complete protocol checkout.\n"
            )
        )
    reads = file_references(root, [f"foundations/{name}" for name in (*sources, "herkunft.json")])
    for ref in reads:
        name = Path(ref["path"]).name
        ref.update(input="material/" + name, revision="git-commit:" + (recorded if name == "herkunft.json" else commit))
    (root / CASE / "entwerfen/001/output").mkdir(parents=True)
    entry = {
        "step_ref": "step:entwerfen",
        "number": 1,
        "status": "active",
        "status_since": datetime.now(timezone.utc).isoformat(),
        "read": reads,
    }
    write_context(
        root / CASE / "CONTEXT.md",
        {
            "type": "case",
            "protocol": protocol_release(),
            "id": "case:angebot-001",
            "process_revision": "git-tree:" + git(root, "rev-parse", f"HEAD:{APP}"),
            "attempts": [entry],
        },
        "Entwurf in Bearbeitung. Versand ist ausgeschlossen." if de else "Draft in progress. Sending is outside this case.",
    )
    commit_files(root, "Open the draft with its bound sources", "CONTEXT.md", f"{CASE}/CONTEXT.md")
    return root


def bound_inputs(root: Path) -> tuple[dict, dict[str, bytes], str, dict]:
    """Bind this fixture's six actual reads to the declared slots before interpreting them."""
    report = validate(root)
    if not valid_for(report, CASE, allow_superseded=True):
        raise ValueError("invalid bound case")
    if not can_continue(report, CASE):
        raise ValueError("superseded case cannot accept new work")
    meta, existing_body = load_frontmatter_and_body(root / CASE / "CONTEXT.md")
    if len(meta["attempts"]) != 1 or meta["attempts"][0]["status"] != "active":
        raise ValueError("draft step is not active")
    directory = root / "foundations"
    names = ("data.json", "template.md", "language.md", "renderer.py", "language-contract.md")
    actual = {name: (directory / name).read_bytes() for name in (*names, "herkunft.json")}
    refs = meta["attempts"][0]["read"]
    expected = {(f"material/{name}", f"foundations/{name}", "sha256:" + digest(data)) for name, data in actual.items()}
    if len(refs) != len(expected) or {
        (r.get("input"), r.get("path"), r["sha256"]) for r in refs if "revision" in r
    } != expected:
        raise ValueError("source binding mismatch for the declared material inputs")
    provenance = read_json(actual["herkunft.json"])
    commits = {r["revision"].removeprefix("git-commit:") for r in refs if r["input"] != "material/herkunft.json"}
    if len(commits) != 1:
        raise ValueError("source binding mismatch")
    (commit,) = commits
    app_tree = meta["process_revision"].removeprefix("git-tree:")
    if git(root, "rev-parse", f"{commit}:{APP}") != app_tree:
        raise ValueError("Process differs from bound source revision")
    if provenance != {
        name: {"revision": commit, "path": f"foundations/{name}", "sha256": digest(actual[name])} for name in names
    }:
        raise ValueError("source binding mismatch")
    if actual["renderer.py"] != Path(__file__).read_bytes():
        raise ValueError("bound renderer differs from executing implementation")
    language = actual["language.md"].decode("utf-8").removeprefix("Working language: ").strip()
    if language not in {"de", "en"}:
        raise ValueError("unsupported working language")
    definition = git(root, "show", f"{app_tree}:entwerfen/CONTEXT.md")
    _, definition_body = parse_frontmatter(definition)
    if f"Working language: {language}\n" not in definition_body:
        raise ValueError("working language differs from bound process")
    try:
        mappings = parse_handoff_mappings(definition_body)
    except ValueError as error:
        raise ValueError("unsupported bound handoff mappings") from error
    if mappings != EXPECTED_MAPPINGS:
        raise ValueError("unsupported bound handoff mappings")
    if digest(actual["template.md"]) != TEMPLATE_SHA256[language]:
        raise ValueError("unrecognized localized template")
    return meta, actual, language, read_json(actual["data.json"])


def checked_offer(root: Path) -> tuple[str, dict]:
    """Preflight only. Does not write a report or mutate the case."""
    meta, actual, language, values = bound_inputs(root)
    result = fill_offer(actual["template.md"].decode("utf-8"), values, language=language)
    report = {
        "working_language": language,
        "input_references": meta["attempts"][0]["read"],
        "renderer_sha256": digest(actual["renderer.py"]),
        "process_revision": meta["process_revision"],
        "language_contract_sha256": digest(actual["language-contract.md"]),
        "output_sha256": digest(result.encode()),
        "checks": ["source-binding", "identity", "units", "calculation", "fixed-language-output"],
        "result": "passed",
        "use": "Interner Entwurf; menschliche Entscheidung offen."
        if language == "de"
        else "Internal draft; human decision pending.",
    }
    return result, report


def prepare_gap(root: Path) -> str:
    """Produce only an internal missing-price note for this fixture's scoped gap."""
    _, _, language, values = bound_inputs(root)
    if not any(item.get("unit_price") in (None, "") for item in values["items"]):
        raise ValueError("no missing price to clarify")
    result = (
        "Interner Klärungsvermerk: In den gebundenen Eingaben fehlt mindestens eine Preisangabe. Identität, Mengen, Einheiten und weitere Voraussetzungen sind ungeprüft. Eingaben und Preisquelle klären. Kein geprüftes Angebot, keine Preiszusage oder Versandfreigabe."
        if language == "de"
        else "Internal clarification note: the bound inputs lack at least one price. Identity, quantities, units and other prerequisites are unchecked. Clarify the inputs and price source. No checked offer, price commitment or sending approval."
    )
    write_packet(root, {"angebot.md": result})
    return result


def write_packet(root: Path, outputs: dict[str, str]) -> None:
    """Check all current bytes before creating missing files, including on a retry."""
    if git(root, "status", "--porcelain", "--untracked-files=no", "--", CASE):
        raise ValueError("review the changed case or staged files before handoff")
    ignored = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--", *(f"{OUTPUT}/{name}" for name in outputs)],
        capture_output=True,
    )
    if ignored.returncode != 1:
        raise ValueError("cannot retain all output files in the case history")
    directory = root / OUTPUT
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("unsafe output directory")
    for path in directory.iterdir() if directory.exists() else ():
        if (
            path.name not in outputs
            or path.is_symlink()
            or not path.is_file()
            or path.read_bytes() != outputs[path.name].encode("utf-8")
        ):
            raise ValueError(f"unreviewed or conflicting output: {path.name}")
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        path = directory / name
        if not path.exists():
            with path.open("xb") as target:
                target.write(content.encode("utf-8"))


def handoff(root: Path, candidate: str) -> None:
    """Bind the checked packet for human review. No request has been sent."""
    expected, report = checked_offer(root)
    if candidate != expected:
        raise ValueError("output differs from checked localized rendering")
    meta, existing_body = load_frontmatter_and_body(root / CASE / "CONTEXT.md")
    tree = meta["process_revision"].removeprefix("git-tree:")
    producer, _ = parse_frontmatter(git(root, "show", f"{tree}:entwerfen/CONTEXT.md"))
    recipient, _ = parse_frontmatter(git(root, "show", f"{tree}:freigeben/CONTEXT.md"))
    if (
        producer["routes"].get("bestanden") != recipient["id"]
        or producer.get("gate")
        or set(producer["outputs"]) != {"output/" + name for name in PACKET}
        or recipient["id"] != "step:freigeben"
        or recipient.get("gate") != "human"
        or set(recipient["inputs"]) != {"material/" + name for name in PACKET}
        or recipient["outputs"] != ["output/entscheidung.md"]
        or recipient["routes"] != {"approved": "end:entwurf-freigegeben", "rejected": "end:abgelehnt"}
    ):
        raise ValueError("unsupported bound offer transfer")
    outputs = {"angebot.md": expected, "pruefbericht.json": encode(report)}
    outputs["herkunft.json"] = encode(
        {
            name: {"origin": f"entwerfen/001/output/{name}", "sha256": digest(content.encode())}
            for name, content in outputs.items()
        }
    )
    write_packet(root, outputs)
    written = file_references(root, [OUTPUT])
    received = [dict(ref, input="material/" + Path(ref["path"]).name) for ref in written]
    now = datetime.now(timezone.utc).isoformat()
    meta["attempts"][0].update(status="completed", status_since=now, selected_route="bestanden", written=written)
    meta["attempts"].append(
        {
            "step_ref": recipient["id"],
            "number": 1,
            "status": "active",
            "status_since": now,
            "read": received,
        }
    )
    preserved = existing_body.strip()
    for prefix in OPEN_BODIES:
        if preserved == prefix:
            preserved = ""
            break
        if preserved.startswith(prefix) and preserved[len(prefix) : len(prefix) + 1].isspace():
            preserved = preserved[len(prefix) :].strip()
            break
    handoff_body = (
        (
            "Geprüfter Entwurf bereit. Die menschliche Entscheidung in `freigeben/001/output/entscheidung.md` steht aus. Versand ist ausgeschlossen.\n\n[Angebot](entwerfen/001/output/angebot.md) · [Prüfbericht](entwerfen/001/output/pruefbericht.json) · [Herkunft](entwerfen/001/output/herkunft.json)\n\n"
            if report["working_language"] == "de"
            else "Checked draft ready. Human decision pending in `freigeben/001/output/entscheidung.md`. Sending is outside this case.\n\n[Offer](entwerfen/001/output/angebot.md) · [Check report](entwerfen/001/output/pruefbericht.json) · [Provenance](entwerfen/001/output/herkunft.json)\n\n"
        )
        + (
            "Definition nur bearbeiten, ohne damit die gebundene Fassung dieses Falls zu ändern; maßgeblich ist `process_revision` oben."
            if report["working_language"] == "de"
            else "Editing the definition does not change this case’s bound version; `process_revision` above is authoritative."
        )
    )
    if preserved:
        handoff_body = handoff_body + "\n\n" + preserved
    write_context(root / CASE / "CONTEXT.md", meta, handoff_body)
    commit_files(root, "Prepare the checked offer for review", f"{CASE}/CONTEXT.md", OUTPUT)


def daily_capacity(preparation: int, review: int, demand: int) -> dict:
    """Synthetic steady daily rates; every prepared case requires one review."""
    if any(type(v) is not int or v < 0 for v in (preparation, review, demand)):
        raise ValueError("capacities require nonnegative whole cases per day")
    prepared = min(preparation, demand)
    reviewed = min(prepared, review)
    return {
        "prepared_per_day": prepared,
        "reviewed_per_day": reviewed,
        "accepted_upper_bound_per_day": reviewed,
        "review_backlog_growth_per_day": prepared - reviewed,
    }


def discovery_case(language: str) -> tuple[str, dict]:
    scenarios = {
        name: {"inputs": dict(preparation=p, review=r, demand=d), "result": daily_capacity(p, r, d)}
        for name, p, r, d in (
            ("baseline", 6, 6, 18),
            ("preparation_only", 18, 6, 18),
            ("review_sensitivity", 18, 9, 18),
            ("low_demand", 18, 6, 4),
        )
    }
    if language == "de":
        text = (
            "# Synthetische Entscheidung zur Angebotsvorbereitung\n\n"
            "Anfrage: Vorbereitung von 6 auf 18 Angebote pro Arbeitstag erhöhen. Entscheidende Rückfrage: Muss jedes Angebot weiterhin durch dieselbe Prüfung, und wie viele Fälle schafft sie bei unveränderten Qualitätsanforderungen?\n\n"
            "Synthetische Antwort: Ja; die Prüfung schafft 6 Fälle täglich. Bei ausreichender Nachfrage begrenzt sie die geprüften Ergebnisse auf 6, während der Prüfbestand durch schnellere Vorbereitung um 12 Fälle pro Tag wächst. Kundenannahme bleibt unbelegt.\n\n"
            "Bedingte Intervention: Freigabe neuer Vorarbeit an die Prüfkapazität koppeln und die Ursache der Prüfbelastung untersuchen. Erst eine geprüfte Änderung dieser Grenze oder ihrer Voraussetzungen rechtfertigt mehr Vorarbeit. Menschliche Prüfung und Qualitätsanforderungen bleiben erhalten. Dies ist eine simulierte Entscheidung, keine echte Freigabe. Zuständig im realen Fall wäre die benannte verantwortliche Person für den Angebotsprozess; sie ist hier nicht identifiziert.\n\n"
            "Annahmen: einheitliche Fälle pro Arbeitstag, jede Vorbereitung benötigt eine Prüfung, unveränderte Qualität, kein Nacharbeitsumlauf; alle Fälle bleiben im Nenner. Der Bestandszuwachs ist eine Tagesrate, keine gemessene Durchlaufzeit. Anfangsbestand und Wartezeit wurden nicht erhoben. Bei Prüfungskapazität 9 wächst der Bestand um 9; bei Nachfrage 4 entsteht kein Prüfbestand. Reale Verbesserung braucht gemessene Annahmequote, Wartezeit, Nacharbeit und menschlichen Aufwand gegenüber derselben Grundgesamtheit.\n"
        )
    else:
        text = (
            "# Synthetic offer-preparation decision\n\n"
            "Request: increase preparation from 6 to 18 offers per working day. Consequential clarification: must every offer still pass the same review, and how many cases can it review under unchanged quality requirements?\n\n"
            "Synthetic answer: yes; review handles 6 cases daily. With sufficient demand, reviewed output remains bounded by 6 while faster preparation adds 12 cases to the review backlog each day. Customer acceptance remains unevidenced.\n\n"
            "Conditional intervention: release new preparation against review capacity and investigate what consumes review effort. Increase preparation only after an evidenced change to that constraint or its premises. Preserve human review and quality requirements. This decision is simulated, not a real approval. A real decision belongs to the named offer-process owner, who has not been identified here.\n\n"
            "Assumptions: comparable cases per working day, one review per prepared case, unchanged quality, no rework loop; every case remains in the denominator. Backlog growth is a daily rate, not measured lead time. Initial backlog and waiting time were not measured. Review capacity 9 leaves growth of 9; demand 4 creates no review backlog. Real improvement requires acceptance, waiting, rework and human-attention measures against the same population.\n"
        )
    return text, scenarios


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=("de", "en"), default="en")
    parser.add_argument("--keep", type=Path, help="Retain a new synthetic workspace at this path")
    parser.add_argument("--discovery", action="store_true", help="Include the synthetic downstream-capacity decision")
    args = parser.parse_args()

    def execute(target: Path) -> None:
        root = open_offer(target, fixture(), args.language)
        result, _ = checked_offer(root)
        handoff(root, result)
        if args.discovery:
            note, scenarios = discovery_case(args.language)
            (root / "foundations/discovery.md").write_text(note, encoding="utf-8")
            (root / "foundations/capacity.json").write_text(encode(scenarios), encoding="utf-8")
            with (root / "foundations/CONTEXT.md").open("a", encoding="utf-8") as router:
                router.write(
                    "\n[Ermittlung](discovery.md) · [Kapazität](capacity.json)\n"
                    if args.language == "de"
                    else "\n[Discovery](discovery.md) · [Capacity](capacity.json)\n"
                )
            with (root / "CONTEXT.md").open("a", encoding="utf-8") as router:
                router.write(
                    "\n["
                    + ("Synthetische Kapazitätsentscheidung" if args.language == "de" else "Synthetic capacity decision")
                    + "](foundations/discovery.md) · ["
                    + ("Berechnete Szenarien" if args.language == "de" else "Calculated scenarios")
                    + "](foundations/capacity.json)\n"
                )
            commit_files(root, "Record synthetic capacity scenarios", "CONTEXT.md", "foundations")
            print(note)
        if not valid_for(validate(root), CASE):
            raise ValueError("invalid resulting case")
        print(result)
        print(
            "\nPASS: Übergabe geprüft; menschliche Entscheidung offen."
            if args.language == "de"
            else "\nPASS: handoff checked; human decision pending."
        )
        if args.keep:
            print(("Artefakte: " if args.language == "de" else "Artifacts: ") + str(root.resolve()))

    if args.keep:
        try:
            execute(args.keep)
        except FileExistsError:
            parser.error(f"workspace target exists: {args.keep}")
    else:
        with TemporaryDirectory(prefix="impacts-offer-") as temporary:
            execute(Path(temporary) / "workspace")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
