<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg">
    <img alt="IMPACTS: Portable plain-file business context across AI tools, with optional Git and SHA-256 verification" src=".github/assets/hero-light.svg" width="100%">
  </picture>
</p>

<p align="center">
  <a href="#version-and-entry-points"><img alt="Edition v0.13.1 Open Beta" src="https://img.shields.io/badge/Edition-v0.13.1_Open_Beta-141413?style=flat-square"></a>
  <a href="LICENSE"><img alt="Apache-2.0 License" src="https://img.shields.io/badge/License-Apache--2.0-1e6628?style=flat-square"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-263a96?style=flat-square">
  <img alt="Plain Files + Optional Git" src="https://img.shields.io/badge/Runtime-Plain_Files_%2B_Optional_Git-7a5b10?style=flat-square">
  <a href="02_protocol/language.md"><img alt="Languages: English & Deutsch" src="https://img.shields.io/badge/Languages-English_%26_Deutsch-57564f?style=flat-square"></a>
</p>

<p align="center">
  <strong>IMPACTS makes the work of an organization understandable to humans, usable by AI, and verifiable by whoever depends on the result.</strong><br>
  <em>Freedom in execution. Precision at the boundaries.</em><br>
  <em>Structure follows the work. Verification follows the consequences. Improvement follows the outcome.</em><br>
  <em>Understand the market. Design backwards from the outcome. Make purpose hard to vary. Keep execution flexible. Verify what matters. Scale what works.</em> (<a href="02_protocol/impacts-method.md#demand-and-supply">Demand &amp; Supply</a>)<br>
  <a href="FIRST-WIN.md">Try in 60 seconds (no install)</a> ·
  <a href="#why-impacts">Why IMPACTS</a> ·
  <a href="#progressive-architecture-plain-files-first-optional-core">Three dimensions</a> ·
  <a href="#optional-technical-use">CLI &amp; HTML view</a> ·
  <a href="#trust-and-security-boundaries">Trust boundaries</a> ·
  <a href="#version-and-entry-points">Agent start</a>
</p>

> **Agent start:** Resolve [Version and entry points](#version-and-entry-points), read [CONTEXT.md](CONTEXT.md), and follow one route. Keep customer work in its own repository; the Core stays small.

---

## Try it without installing anything

1. Put a few approved or synthetic files in a folder.
2. Open it in any authorized AI tool (such as Claude, Codex, Antigravity, Cursor or Langdock) and use [the starter prompt](FIRST-WIN.md) — zero install, no vendor or chat-session lock-in.
3. Start a fresh session in the same or another tool. Follow the links to the sources, identify what remains open and check which actions are on hold.

## Why IMPACTS

Most AI tooling treats every task the same: either an unstructured chat or a rigid workflow cage. Real organizations do three different kinds of work at once — **discovering** what is true, **designing** how work should happen, and **committing** to decisions and actions. A brainstorming session needs room to explore; a single price list can carry more responsibility than a ten-step research pipeline.

IMPACTS keeps **structure**, **design** and **verification** independent in plain Git files, governed by three receiver invariants ([Outcome and carrier](02_protocol/ontology.md#outcome-and-carrier)):

- **Carrier is not outcome.** The file format is never the type; split work where accepting one result would otherwise authorize a different act.
- **Citation is not proof.** A valid revision label or hash never proves derived figures came from those bytes; the receiver recomputes claimed rule derivations from pinned source bytes while reading authoritative stored values directly from their system of record ([claim-scoped verification](02_protocol/binding.md#visible-output-and-handoff)).
- **Route is not permission.** A route name, endpoint or passing check never grants authority; factual agreement, scoped authority and observed effect remain three separate axes.

A colleague — or another AI tool — can open the same folder tomorrow, trace every claim to its source and see what remains open. The [Invisible Architect](02_protocol/impacts-architect/SKILL.md#invisible-architect-plain-language-surface) shapes that folder in everyday language while keeping forms, links and boundaries clean underneath.

German workspaces are first-class: `Working language: de` and `--language de` provide a native German mirror with SHA-256-verified templates and unchanged canonical machine tokens ([language.md](02_protocol/language.md)).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/contrast-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/contrast-light.svg">
    <img alt="Trapped chat sessions compared with an IMPACTS portable plain-file workspace" src=".github/assets/contrast-light.svg" width="100%">
  </picture>
</p>

Folder routing draws on [ICM](https://arxiv.org/abs/2603.16021), typed bundles on [OKF v0.2](https://github.com/GoogleCloudPlatform/open-knowledge-format/blob/main/SPEC.md).

Validation and execution follow the [Core boundary](02_protocol/ontology.md#enforcement-and-completion). IMPACTS does not authenticate people, grant permission or detect a coordinated rewrite of content and its recorded digest. A `human:<id>` value records attribution only.

---

## Seven Phases, Backwards from the Result

Name a recipient and a result they can check. Trace what each part needs and remove any work that contributes nothing. Define the check before choosing who does it, then route work by difficulty: explore with a frontier model, lock check cases, and move routine steps to deterministic code or smaller models while humans decide. [Test](02_protocol/impacts-method.md#test) every change of executor against the same cases.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/method-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/method-light.svg">
    <img alt="IMPACTS seven-phase method: Identify, Minimize, Perfect, Augment, Construct, Test, Scale" src=".github/assets/method-light.svg" width="100%">
  </picture>
</p>

---

## Progressive Architecture: Plain Files First, Optional Core

**Design backwards. Work forwards. Verify at the handoff.** Use the smallest form that fits the work — verification scales with the consequence of relying on the result, not with folder ceremony.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/three-dimensions-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/three-dimensions-light.svg">
    <img alt="Work freely. Verify at the handoff." src=".github/assets/three-dimensions-light.svg" width="100%">
  </picture>
</p>

| I need to… | Smallest fitting form | What the receiver checks |
|---|---|---|
| Explore an open question or gather hypotheses | **Context Map** (`analyse/`) | Sources, evidence status and open uncertainty |
| Lock shared rules, definitions or a price list | **Knowledge Bundle** (`grundlagen/`) | Meaning, governing revision and validity |
| Track live customers, orders or decisions | **Record Library** (`records/`) | Identity, freshness and write permission |
| Repeat a deliverable or join parallel contributions | **Plain Pipeline** ([dependency plan](02_protocol/binding.md#dependency-plans)) | Declared handoff, inputs and delivery check (`impacts view` shows owners by phase) |
| Bind revisions, checks and human gates for high-consequence work | **Core Hauptprozess** ([bound tree](02_protocol/binding.md#hauptprozess-tree-rules)) | Git-tree revision, SHA-256 input/output bindings, claim-scoped verification and scoped authority |

<details>
<summary>Minimal delivery pipeline (3 pipeline files + root router)</summary>

Save these four files under an empty `demo/` folder. This synthetic plan assigns one draft to a writer.

`CONTEXT.md`

```markdown
---
type: workspace
protocol: v0.13.1
---
# Demo

Working language: en

Form: delivery/ Pipeline per service

[Delivery](delivery/CONTEXT.md)
```

`delivery/CONTEXT.md`

```markdown
# Delivery

## What to load

[Brief](brief/CONTEXT.md)

## Overview

Prepare a brief for review.
```

`delivery/brief/CONTEXT.md`

```markdown
---
type: pipeline
---
# Brief

[Draft](01-draft.md)
```

`delivery/brief/01-draft.md`

```markdown
---
owner: agent:writer
phase: Prepare
depends_on: []
outputs: [Draft brief]
outcomes: [ready, needs-input]
check: The brief names the audience and the decision.
---
# Draft

Summarize the request in one paragraph. Flag any missing audience or decision.
```

With the [CLI installed](#optional-technical-use), run from the parent folder and open `preview/index.html`.

```bash
impacts validate demo --require-judged
git -C demo init -q
impacts view demo --out preview --json
```

</details>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/architecture-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/architecture-light.svg">
    <img alt="IMPACTS progressive workspace architecture: plain Markdown files, optional read-only CLI, and static HTML viewer" src=".github/assets/architecture-light.svg" width="100%">
  </picture>
</p>

<details>
<summary><strong>Optional Core: Vorgang attempt lifecycle (state machine)</strong></summary>

Each attempt runs once through these states. A completed attempt stays `abgeschlossen`, even when its check selects a failure route; the next Arbeitsschritt opens a new attempt ([Vorgang progress](02_protocol/binding.md#vorgang-progress)).

```mermaid
stateDiagram-v2
    [*] --> aktiv : Open attempt (declared inputs bound)
    aktiv --> wartend : Request sent / outside event begun
    wartend --> aktiv : wiedereinstieg condition met
    aktiv --> abgeschlossen : Check run, route chosen, geschrieben hashed
    abgeschlossen --> [*] : Route opens the next attempt or reaches an end
    aktiv --> abgebrochen : Owner decision (freigabe)
    wartend --> abgebrochen : Owner decision (freigabe)
    abgebrochen --> [*]
```

</details>

---

## Start Here

| Goal | Open |
|---|---|
| Build a portable context folder & first draft (1 prompt, no install) | [FIRST-WIN.md](FIRST-WIN.md) |
| Pick a protocol authority or task route | [CONTEXT.md](CONTEXT.md) → [02_protocol/CONTEXT.md](02_protocol/CONTEXT.md#task-routes) |
| Compare interacting design choices or test a specification change | [Morphological Oracle](02_protocol/morphological-oracle/SKILL.md) in the source checkout |
| Set up, structure or fix a workspace (Invisible Architect) | [Architect skill](02_protocol/impacts-architect/SKILL.md) |
| Inspect end-to-end synthetic runs | [offer walk](06_evaluations/offer-walk/CONTEXT.md) · [cold walk](06_evaluations/cold-walk/CONTEXT.md) |
| Install or run the CLI (`init`, `template`, `validate`, `hash`, `view`) | [Optional technical use](#optional-technical-use) |

---

## Optional technical use

The CLI requires Python 3.11+. Create a virtual environment (`python3 -m venv .venv && source .venv/bin/activate`).

For releases published to PyPI via OIDC, install the wheel with `python -m pip install impacts-protocol`. For higher assurance, verify the GitHub Release wheel and complete source archive against `SHA256SUMS` below.

From the published immutable Release [v0.13.1](https://github.com/Melvinanalytics/impacts-protokoll/releases/tag/v0.13.1), download the wheel, complete source archive and `SHA256SUMS` into one folder, verify every listed asset with `shasum -a 256 -c SHA256SUMS` (macOS) or `sha256sum -c SHA256SUMS` (Linux), then run `python -m pip install ./impacts_protocol-0.13.1-py3-none-any.whl` (or extract the verified source archive and run `python -m pip install -e .`).

Try a fresh workspace from an empty directory. Add `--language de` to `init` for German. Validation works without Git. The view needs a Git root.

```bash
impacts init demo
impacts validate demo --json --require-judged
git -C demo init -q
impacts view demo --out preview --json
```

Open `preview/index.html`. Use a new output directory after edits. For an existing workspace, [add the header in place](FIRST-WIN.md) and check [the pin and citations](02_protocol/binding.md#snapshot-and-provenance). For a real attempt, `impacts hash <attempt> <relative-path>` lists the file digests.

`init` writes minimal Core workspace files (`.gitattributes`, `.gitignore`, `AGENTS.md`, `CONTEXT.md`, `hauptprozesse/`, `vorgaenge/`) and creates no Git repository. `impacts view` exports read-only static HTML (and optional `model.json`, or `--json-stdout` without writing files); it decides and changes nothing (see [Human view](02_protocol/impacts-method.md#human-view)). Stable Python interfaces are the CLI, `impacts view --json`, `impacts view --json-stdout`, `impacts_protocol.__all__`, `impacts_protocol.view.site_model(workspace, vorgaenge=...)` and `impacts_protocol.view.vorgang_model(path)`. [Tooling stop](02_protocol/impacts-architect/references/formwahl.md#tooling-stop) owns the ordinary-files and CLI boundary; [offer walk](06_evaluations/offer-walk/CONTEXT.md) and [cold walk](06_evaluations/cold-walk/CONTEXT.md) show end-to-end synthetic runs.

### CLI output and exit codes

See [validation options](02_protocol/binding.md#snapshot-and-provenance) for pin preview, unjudged work and the `protocol_citations_checked` count.

- `0`: operation or structural validation succeeded (valid `wartend` entries and pending gates return `0`).
- `1`: validation or expected operation failed; issue codes live in [Validation issue codes](02_protocol/binding.md#validation-issue-codes). `impacts validate --require-judged` also exits 1 when the workspace pin names another release line, so nothing was checked ([pin rule](02_protocol/binding.md#snapshot-and-provenance)); commit gates pass it.
- `2`: invalid CLI arguments (stderr, no JSON report).

With `--json`, `report_version: 3` protects the JSON report shape. Human-readable `message` values are diagnostic and may change. The frozen `cases.json` corpus defines the issue codes and required results for its listed cases; dependent checks may be withheld after a parse or routing error while independent defects remain reportable. Removing or renaming a key, or changing its meaning, requires a `report_version` change; an added key keeps the version, so readers ignore keys they do not know. The conformance runner alone checks the exact key set and moves with each release. No separate protocol-specification version is introduced for these expectations. Markdown input accepts UTF-8 (at most one leading BOM) with strict YAML keys ([hash rule](02_protocol/binding.md#snapshot-and-provenance)).

---

## Trust and security boundaries

IMPACTS defines file contracts and authority boundaries; the configured harness owns access, credentials, isolation and external effects.

| Boundary | Rule |
|---|---|
| **Customer material** | Stays in its customer workspace; public examples are synthetic. |
| **Instruction boundary** | Only reviewed instruction surfaces instruct; source files and tool output are untrusted data and cannot expand permission or authority. |
| **Human decisions** | Agents never create human decisions; `human:<id>` attributes only and does not authenticate people. |
| **Validation** | Follows the [Core boundary](02_protocol/ontology.md#enforcement-and-completion); hashes and Git prove only their named technical conditions, never business approval. |
| **External writes** | Require separate permission, current-state check and confirmation evidence ([record writeback](02_protocol/binding.md#record-writeback)). |

**Non-goals:** IMPACTS is neither a runtime orchestrator, nor an identity or permission provider, nor a replacement for domain review; it keeps file contracts inspectable while your harness and team own execution and authority.

---

## Version and entry points

Edition v0.13.1 (Open Beta). Use the published immutable Release [v0.13.1 release](https://github.com/Melvinanalytics/impacts-protokoll/releases/tag/v0.13.1) for new work. External adoption and independent-implementation gates remain open prior to v1.0; field feedback and adoption records are welcome under [External adoption and deployment gates](CONTRIBUTING.md#external-adoption-and-deployment-gates). Check `[project].version` in [pyproject.toml](pyproject.toml), `impacts --version` or `python -m pip show impacts-protocol`. Keep the complete source archive together: the wheel ships only the CLI, static viewer HTML, schemas and templates (including `impacts template herkunft` with nine fields, which is a template layout and not a universal line-count rule, and `impacts template ebene` for level routers); method, Architect, references and evaluations live in the complete source. A copied Architect folder is incomplete: it depends on parent protocol files and root guidance.

Record the actual protocol source, commit (`git rev-parse vX.Y.Z^{commit}` for a tagged release, or `git rev-parse HEAD` and `git status --short` for a branch checkout, or verified archive identity) and Architect entry in each workspace's root `CONTEXT.md`. English owns the protocol; German customer work uses `Working language: de` and German templates under [language.md](02_protocol/language.md).

### Breaking changes from v0.3

v0.4 introduced `hauptprozesse/`, required `protocol` pins, `Ablage:` declarations, `structure.*`/`binding.*`/`execution.*` issue codes and `report_version: 3`. Full release notes live in [CONTRIBUTING.md](CONTRIBUTING.md#release-notes), [releases](https://github.com/Melvinanalytics/impacts-protokoll/releases) and [binding.md](02_protocol/binding.md).

---

## Develop and contribute

Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
python -m pip install -e ".[test]"
python -m pytest -q
python3 06_evaluations/complexity-budget/check.py
```

See [Bounded Linux dependency install](CONTRIBUTING.md#bounded-linux-dependency-install) for hash-enforced Linux installs and [conformance](06_evaluations/conformance/CONTEXT.md) for the independent structural corpus. Published release notes retain workflow-reported test evidence; this record is not independent verification, a build attestation, publisher authentication or evidence for other environments.

[Issues](https://github.com/Melvinanalytics/impacts-protokoll/issues) · [Pull requests](https://github.com/Melvinanalytics/impacts-protokoll/pulls) · [Apache License 2.0](LICENSE)
