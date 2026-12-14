---
title: Complexity budget
evidence_status: reported
---

# Complexity budget

A deterministic gate against structural growth. `budget.yaml` holds limits and attribution; `check.py` measures the working tree. The human-confirmed V0.2 boundary `5/5/15` is the initial bootstrap. Afterward, the checker reads its comparison boundary from the latest reachable public release tag. It skips a tag at the current `HEAD`, so a post-tag check still compares against the preceding release.

An increase requires `approved_by: human:<id>` and a reason in the budget. This records attribution; it does not authenticate it. Protected `main` and release tags provide the baseline's protection against self-modification. See the simplicity contract in [AGENTS.md](../../AGENTS.md) for the rules and sources.

## Inspect a route

Run [navigation.py](navigation.py) with the package installed, for example `python 06_evaluations/complexity-budget/navigation.py WORKSPACE HEAD~1 HEAD --entry AGENTS.md`. Compare the same question and paths across revisions. The default entry is `CONTEXT.md`. Add `--consumer` to audit consumer-repository throughput risks (cold-walk hops, linked whole-file monolith bytes, active-step leaks into `Context Map` folders, `Knowledge Bundle` fan-in and oversized files) with configurable flags (`--max-hops`, `--max-linked-bytes`, `--min-bundle-fan-in`, `--max-file-bytes`; defaults to `AGENTS.md` when present).

The report counts committed UTF-8 Markdown files and distinct directed inline links in the visible Markdown body. It uses the [same link rules](../../02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form) as validation. It checks `#fragment` anchors against the target file's headings and explicit HTML anchors (reporting unresolved fragments in `broken_anchors`, including same-file fragments), reports unreadable or invalid YAML frontmatter in `malformed_frontmatter`, and ignores self links without broken fragments and destinations outside the measured set. Folder links enter their `CONTEXT.md`. Hidden paths, caches, symlinks and root folders held by `Form: …/ none:` are excluded. Review path names locally. The two minima count whole files read and whole-file bytes including the entry. They can follow different routes. Null means unreachable. These observations measure neither tokens nor human comprehension. Check the actual answer with a [Knowledge Walk](../../02_protocol/impacts-architect/references/formwahl.md#knowledge-walk).
