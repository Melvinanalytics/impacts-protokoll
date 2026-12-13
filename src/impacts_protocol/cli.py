"""Command-line interface for IMPACTS workspaces."""

import argparse
import json
from pathlib import Path
import sys
import shlex

from .generator import CLI_TEMPLATE_KINDS, LANGUAGES, init_workspace, template_text
from .hashing import HashSurfaceError, file_references
from .model import issue_rule
from .version import package_metadata


def _package_metadata() -> dict[str, str | None]:
    return package_metadata(__file__)

def _package_metadata_identity() -> str:
    metadata = _package_metadata()
    name = metadata["name"] or "impacts-protocol"
    version = metadata["version"]
    version_source = metadata["version_source"] or "metadata unavailable"
    if version is None:
        return f"{name} version unknown ({version_source})"
    return f"{name} {version} ({version_source})"


def _print_json_report(report: dict) -> None:
    print(json.dumps(report, ensure_ascii=True, allow_nan=False))


def _issue_json(code: str, path: str, message: str, rule: str = "") -> dict[str, str]:
    return {"code": code, "path": path, "message": message, "rule": rule or issue_rule(code)}


class _PrintPackageMetadataAction(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        kwargs.setdefault("help", "show package metadata identity and exit")
        super().__init__(option_strings, dest, nargs=0, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        print(_package_metadata_identity())
        parser.exit()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="impacts")
    parser.add_argument("--version", action=_PrintPackageMetadataAction)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create a workspace")
    init_parser.add_argument("path")
    init_parser.add_argument("--language", choices=LANGUAGES, default="en", help="Customer working language (default: en)")

    validate_parser = subparsers.add_parser("validate", help="Validate a workspace")
    validate_parser.add_argument("path")
    validate_parser.add_argument("--json", action="store_true", help="Print a JSON report")
    validate_parser.add_argument("--require-judged", action="store_true",
                                 help="Exit 1 when the workspace pin names another release line, so nothing was judged")
    validate_parser.add_argument("--preview-pin", action="store_true",
                                 help="Judge the workspace as if its root protocol pin matched this release, without writing files")
    validate_parser.add_argument("--protocol-source", default=None,
                                 help="Path to a protocol checkout containing 02_protocol/ to check `02_protocol/...` code-span citations")

    hash_parser = subparsers.add_parser("hash", help="List per-file SHA-256 references")
    hash_parser.add_argument("attempt", help="Reference root")
    hash_parser.add_argument("surface", nargs="+", help="File or directory relative to the root")
    hash_parser.add_argument("--json", action="store_true", help="Print a JSON report")

    template_parser = subparsers.add_parser("template", help="Print a working template")
    template_parser.add_argument("kind", choices=CLI_TEMPLATE_KINDS)
    template_parser.add_argument("--language", choices=LANGUAGES, default="en", help="Customer working language (default: en)")

    view_parser = subparsers.add_parser("view", help="Write a read-only HTML view of a workspace, Hauptprozess or Vorgang")
    view_parser.add_argument("source", help="Workspace folder, Hauptprozess folder or vorgaenge/<slug>/CONTEXT.md")
    view_parser.add_argument("--out", default=None, help="New folder for the pages; must not exist")
    view_parser.add_argument("--json", action="store_true", help="Also write model.json, an export, never a source")
    view_parser.add_argument("--json-stdout", action="store_true",
                             help="Print the view JSON model to stdout without writing any files")
    view_parser.add_argument("--language", choices=LANGUAGES, help="Page language when the workspace records none")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "init":
        try:
            init_workspace(Path(args.path), language=args.language)
        except FileExistsError:
            print(f"Workspace target exists: {args.path}", file=sys.stderr)
            return 1
        target = Path(args.path)
        if args.language == "de":
            print(f"Arbeitsbereich angelegt. Nächster Schritt: {target / 'CONTEXT.md'} lesen und prüfen:")
        else:
            print(f"Workspace created. Next: read {target / 'CONTEXT.md'} and validate:")
        print(f"impacts validate {shlex.quote(str(target))} --require-judged")
        return 0
    if args.command == "view":
        if args.json_stdout and args.out is not None:
            parser.error("use either --out or --json-stdout, not both")
        if not args.json_stdout and args.out is None:
            parser.error("one of --out or --json-stdout is required")
        if args.json_stdout and args.json:
            parser.error("--json applies only with --out")
        from .view import run, run_json_stdout

        if args.json_stdout:
            return run_json_stdout(Path(args.source), language=args.language)
        return run(Path(args.source), Path(args.out), write_json=args.json, language=args.language)
    if args.command == "template":
        print(template_text(args.kind, language=args.language), end="")
        return 0
    if args.command == "hash":
        if args.json:
            tool = _package_metadata()
            try:
                references = file_references(Path(args.attempt), args.surface)
            except HashSurfaceError as error:
                _print_json_report(
                    {
                        "report_version": 3,
                        "command": "hash",
                        "tool": tool,
                        "issues": [_issue_json(error.code, str(error.path), error.message)],
                        "references": None,
                        "attempt": args.attempt,
                        "surfaces": args.surface,
                    }
                )
                return 1
            _print_json_report(
                {
                    "report_version": 3,
                    "command": "hash",
                    "tool": tool,
                    "issues": [],
                    "references": references,
                    "attempt": args.attempt,
                    "surfaces": args.surface,
                }
            )
            return 0
        try:
            print(json.dumps(file_references(Path(args.attempt), args.surface), ensure_ascii=True))
        except HashSurfaceError as error:
            print(error, file=sys.stderr)
            return 1
        return 0
    if args.command == "validate" and args.preview_pin and args.require_judged:
        parser.error("--preview-pin cannot be combined with --require-judged")
    tool = _package_metadata() if args.json else None
    from .validator import validate

    report = validate(
        Path(args.path),
        preview_pin=args.preview_pin,
        protocol_source=Path(args.protocol_source) if args.protocol_source is not None else None,
    )
    if args.json:
        _print_json_report(
            {
                "report_version": 3,
                "command": "validate",
                "tool": tool,
                "issues": [
                    _issue_json(issue.code, issue.path, issue.message, issue.rule)
                    for issue in report.issues
                ],
                "not_judged": [{"path": item.path, "protocol": item.protocol,
                                **({"reason": item.reason} if item.reason else {})} for item in report.not_judged],
                "not_judged_counts": report.not_judged_counts,
                "release": report.release,
                "pin": report.pin,
                "preview_pin": report.preview_pin,
                "judged": report.judged,
                "held": list(report.held),
                "top_level_forms": report.top_level_forms,
                "superseded": list(report.superseded),
                "external_references": list(report.external_references),
                "external_references_not_verified": report.external_references_not_verified,
                "valid": report.valid,
                "workspace_judged": report.workspace_judged,
                "protocol_citations_checked": report.protocol_citations_checked,
                "plans": list(report.plans),
                "root": args.path,
            }
        )
        return _validate_exit(report, args.require_judged)
    counts = report.judged
    preview_note = " (preview)" if report.preview_pin else ""
    print(f"impacts validate {report.release} against pin {report.pin or 'none'}{preview_note}: "
          f"{counts['hauptprozess']} Hauptprozesse, {counts['teilprozess']} Teilprozesse, "
          f"{counts['arbeitsschritt']} Arbeitsschritte, {counts['vorgang']} Vorgänge, "
          f"{counts['versuch']} Versuche judged; {report.not_judged_counts['vorgang']} Vorgänge not judged; "
          f"{report.not_judged_counts['definition_tree']} definition trees outside hauptprozesse/"
          + ("" if report.workspace_judged else "; workspace not judged"))
    if args.protocol_source:
        checked = report.protocol_citations_checked
        print(f"Protocol citations checked: {checked if checked is not None else 'not checked'}")
    for item in report.not_judged:
        print(item.message)
    if report.external_references_not_verified:
        print(f"{report.external_references_not_verified} references in external stores not verified by Core")
    if report.held:
        print(f"{len(report.held)} folders held without form")
        for row in report.held:
            print(f"held: {row['path']} ({row['reason']}; decided by {row['decided_by']})")
    for issue in report.issues:
        print(f"{issue.code}: {issue.path}: {issue.message} ({issue.rule})")
    return _validate_exit(report, args.require_judged)


def _validate_exit(report, require_judged: bool) -> int:
    return 0 if report.valid and (report.workspace_judged or not require_judged) else 1


if __name__ == "__main__":
    sys.exit(main())
