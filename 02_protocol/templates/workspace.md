---
type: workspace
protocol: v0.14.0
---

Working language: en

# IMPACTS Workspace

Customer work uses this working language under `02_protocol/language.md`. Every `02_protocol/` path here resolves against the protocol source and revision recorded below, not against this customer tree.

## Source, harness and homes

Before applying a protocol route, record the source, revision and Architect entry by the source's root `README.md`, “Version and entry points”. Missing after `init`? Identify the package with `python -m pip show impacts-protocol` and fetch the complete source from [releases](https://github.com/Melvinanalytics/impacts-protokoll/releases); the package version alone names no exact revision. On resumption, use what is recorded here. Changes to instructions or working language follow `02_protocol/impacts-method.md#maintain-agent-instructions`.

- Complete source location (release pin is in frontmatter): `<path or URL>`
- Source commit and local changes: `<commit and each local change>`
- Architect entry: `<resolvable path of 02_protocol/impacts-architect/SKILL.md>`
- Harness and setup reference, when Core execution is selected: `<harness and setup reference, or not selected>`
- Domain homes: `<link and purpose of each home>`
- Value chain, with more than one Core process (`02_protocol/impacts-architect/references/formwahl.md#composition`): `<per process: result and trigger links, unit, what opens it, who uses its end>`

`Store: <name> <location or system>, <access rule home>`: one unindented body line per external store.

`Form: <folder>/ <form> per <unit>` (or bare `Form: <folder>/ <Capability|Tool|Check>` without `per <unit>` for code folders, such as `Form: capabilities/ Capability`, `Form: tools/ Tool`, `Form: checks/ Check`): one unindented body line per top-level folder (`02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form`).

Select each home by form selection; keep facts at their source. Given products or services, apply `02_protocol/impacts-method.md#reverse-engineer-a-product-or-service` before assuming a Pipeline. Capture or change domain meaning under `02_protocol/ontology.md#author-or-change`; apply it under `02_protocol/ontology.md#use`. For Capabilities from a domain repository or another home, link its responsible router under Domain homes and apply `02_protocol/impacts-architect/references/formwahl.md#capability-orientation`.

## Routing

Separate work from read-only questions (`02_protocol/impacts-method.md#load-context-locally-first`). Replace placeholder rows only with populated links; leave unpopulated areas out.

### Work (creates or changes output)

| Intent | Open | Additional, only when triggered | Output and target | Check |
|---|---|---|---|---|
| `<recurring job without Core step>` | `<link to owning file#job-section>` | `<when <observable trigger>: <link to the source then needed>>` | `<artifact and target path>` | `<observable check>` |
| `<ordinary Pipeline or dependency plan>` | `<link to <pipeline-home>/<slug>/CONTEXT.md>` | `<when <observable trigger>: <link to the source then needed>>` | `<result and target path>` | `<executed receiver check or explicit blocker; plus impacts validate when structured>` |
| `<selected Core Pipeline>` | `<link to processes/<slug>/CONTEXT.md>` | — | `<case output>` | `impacts validate` plus `<executed receiver check / achieved acceptance state, or explicit wait/blocker>` |

The standard case reads only Open; "Additional" names a trigger and the source it then needs, so whoever works the standard case knows what to skip. Each level router follows `impacts template level`.

### Read-only questions

A pure read question goes straight to this table and skips the work rules above.

| Question about | Open | Stop condition |
|---|---|---|
| `<foundations, rules, offerings>` | `<link to foundations/CONTEXT.md>` | `<cited rule and evidence status>` |
| `<cases, commitments, subjects>` | `<link to records/CONTEXT.md>` | `<cited record and as-of time>` |
| `<captures, candidates>` | `<link to analysis/CONTEXT.md>` | `<cited analysis and open gaps>` |

## Setup

`init` creates `AGENTS.md`, this router, `processes/`, `cases/`, `.gitattributes` (`* -text`, so a checkout keeps bound bytes and hashes) and a `.gitignore` for system and office leftovers. Absent `processes/` or `cases/` count as empty. An empty valid workspace is not an executable process.

Add `analysis/`, `capabilities/`, `foundations/`, `records/` and plain Pipeline homes only with content. Place new or moved files by `02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form` and `02_protocol/impacts-architect/references/formwahl.md#data-kinds`. Name domain folders by `02_protocol/impacts-architect/references/zuschnitt.md#naming`; Core layouts, slugs and identities follow `02_protocol/binding.md#process-tree-rules`.

<a id="tree-clearance-and-imports"></a>
## Tree clearance and imports

Clearance line shape:

`process:<slug> cleared for real work: human:<id>, <YYYY-MM-DD>, git-tree:<oid>, tested by case:<id>[, ...]`

Only the responsible person writes it, in their own commit or by dictating and confirming it. Delete a superseded line; Git history keeps it. The line authenticates nobody; Core does not check it.

One import line per imported tree, outside that tree; first import and reviewed takeover follow `02_protocol/impacts-method.md#scale`:

`Imported <process|capability>:<slug>: source repository <repository>, commit <commit>, tree git-tree:<oid>, source protocol <domain-repo protocol pin>`

## Operating contract

1. For Core cases, the workspace root is the Git root.
2. Design a Core process at its selected home; `impacts template <kind>` supplies each `CONTEXT.md`. Import from another repository only by `02_protocol/impacts-method.md#scale`; localization is a new revision.
3. Before opening a real case, find a clearance line naming the current process tree. Without one, ask the responsible customer and open nothing. Mark a synthetic test subject "synthetic test case".
4. Run cases under `02_protocol/binding.md#execution` of the pinned release.
5. Run `impacts validate` for required Core conformance; it exits 1 when the pin names another release line (`02_protocol/binding.md#snapshot-and-provenance`). Exit 0 checks structure only (`02_protocol/ontology.md#enforcement-and-completion`) and replaces no domain check or human decision; because a structurally valid case can still be `waiting` or unaccepted, delivery requires the executed receiver check and achieved acceptance state, or an explicit blocker.
6. The bound step body supplies the prompt, operations, permitted effects and checks; the configured harness loads declared inputs and retains actual output evidence (`02_protocol/impacts-method.md#compose-a-step`).
7. Keep each recurring job without a Core step in one section of its owning file (`02_protocol/impacts-method.md#document-a-recurring-job`, `02_protocol/impacts-method.md#maintain-agent-instructions`), or promote it to an ordinary Pipeline (`02_protocol/impacts-architect/references/formwahl.md#ordinary-pipeline`) with an opt-in dependency plan (`02_protocol/binding.md#dependency-plans`) when parallel contributions must meet.
8. Agents never invent a `Store`, write a clearance line or create a human decision.
9. When ordinary work shows a demonstrated defect or consequential repeated friction, open the recorded Architect entry (`Choose a mode`) and apply `02_protocol/impacts-method.md#reviewed-correction`.
