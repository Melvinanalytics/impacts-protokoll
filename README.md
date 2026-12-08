<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/hero-light.svg">
    <img alt="IMPACTS: Portable plain-file business context across AI tools, with optional Git and SHA-256 verification" src=".github/assets/hero-light.svg" width="100%">
  </picture>
</p>

<p align="center">
  <a href="#version-and-entry-points"><img alt="Edition v0.10.0 Open Beta" src="https://img.shields.io/badge/Edition-v0.10.0_Open_Beta-141413?style=flat-square"></a>
  <a href="LICENSE"><img alt="Apache-2.0 License" src="https://img.shields.io/badge/License-Apache--2.0-1e6628?style=flat-square"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-263a96?style=flat-square">
  <img alt="Plain Files + Optional Git" src="https://img.shields.io/badge/Runtime-Plain_Files_%2B_Optional_Git-7a5b10?style=flat-square">
  <a href="02_protocol/language.md"><img alt="Languages: English & Deutsch" src="https://img.shields.io/badge/Languages-English_%26_Deutsch-57564f?style=flat-square"></a>
</p>

<p align="center">
  <strong>Own your business context in plain files. Switch AI tools freely. Keep checks and human decisions inspectable.</strong><br>
  <a href="FIRST-WIN.md">Try in 1 prompt (no install)</a> ·
  <a href="#why-impacts">Why plain files</a> ·
  <a href="#optional-technical-use">CLI &amp; HTML view</a> ·
  <a href="#trust-and-security-boundaries">Trust boundaries</a> ·
  <a href="#version-and-entry-points">Agent start</a>
</p>

> **Agent start:** Resolve [Version and entry points](#version-and-entry-points), read [CONTEXT.md](CONTEXT.md), and follow one route. Keep customer work in its own repository; the Core stays small.

---

## Try it in 60 seconds (no install)

1. Put 1 to 3 approved or sample business files (for example a price sheet, service sheet or sample inquiry) into one folder.
2. Open that folder in **Claude, ChatGPT, Gemini, Codex, Cursor or Langdock** and paste the single starter prompt from [FIRST-WIN.md](FIRST-WIN.md).
3. Close the chat, open **another authorized AI tool** on the exact same folder, and run the fresh-session check: standing rules, linked sources, active holds and open questions carry over cleanly in plain Markdown.

**Built for international teams, native German ready:** English owns the protocol, docs and starter guide; German (`Working language: de`, `--language de`) ships as a first-class localized mirror with SHA-256-verified templates ([language contract](02_protocol/language.md)). In optional Core mode, a small fixed set of canonical machine tokens (`Hauptprozess`, `Vorgang`, `Leistung`) stays uniform across languages so tooling never splits by locale.

---

## Why IMPACTS

Most teams using Claude, ChatGPT, Gemini or Codex keep their business context trapped inside chat sessions: switch tools or open a fresh thread, and you re-explain how your business works from scratch. IMPACTS replaces session lock-in with a **portable plain-file business context layer** that starts with one prompt and zero installation — no Git, Python, database or workflow platform required.

**Complexity stays inside the agent, not on the user.** Under the [Invisible Architect](02_protocol/impacts-architect/SKILL.md#invisible-architect-plain-language-surface) contract, the AI assistant interviews you in everyday language, designs work backwards from the target result, removes unneeded steps, structures your folder silently behind the scenes, and keeps linked sources, holds, calculations and human approvals explicit. When a workflow later earns stricter verification under [Tooling stop](02_protocol/impacts-architect/references/formwahl.md#tooling-stop), your business files stay intact: adding a 4-line header to root `CONTEXT.md` (plus `git init` for views or bound runs) promotes the same folder into IMPACTS's optional Core — binding [Vorgänge](02_protocol/ontology.md#protocol-vocabulary) *(tracked runs)* to versioned definitions and declared inputs, with `init`, `template`, `validate`, `hash` and `view` in the Python CLI.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/contrast-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/contrast-light.svg">
    <img alt="Trapped chat sessions compared with an IMPACTS portable plain-file workspace" src=".github/assets/contrast-light.svg" width="100%">
  </picture>
</p>

**IMPACTS bridges business clarity and the cost-to-outcome frontier.** On the business side, plain-language discovery, ontology and market topology turn tacit operations into clean domain objects and explicit obligations. On the AI side, the workspace works like Unix: plain files in and out, composable folders, retained check cases and [difficulty routing](02_protocol/impacts-architect/references/zuschnitt.md#difficulty-routing-cost-to-outcome-tiering). Explore with the strongest authorized model to uncover missing context, lock accepted outputs and corrections as check cases, then route each retained step to the cheapest reliable executor: **deterministic checks compute and verify, smaller or frontier models handle checkable language by difficulty, and people decide.**

**Grounded in open plain-file foundations:** Folder-directed routing is inspired by [ICM (arXiv:2603.16021)](https://arxiv.org/abs/2603.16021) and typed directory bundles by [OKF v0.2](https://github.com/GoogleCloudPlatform/open-knowledge-format/blob/main/SPEC.md); IMPACTS adds the business method, evidence binding, and human-gate harness on top of those principles.

Validation and execution follow the [Core boundary](02_protocol/ontology.md#enforcement-and-completion). IMPACTS does not authenticate people, grant permission or detect a coordinated rewrite of content and its recorded digest. A `human:<id>` value records attribution only.

---

## Seven Phases, Backwards from the Result

Automation comes last by sequence, never by ambition: automating a step that should not exist only accelerates waste (Michael Hammer, *"Reengineering Work: Don't Automate, Obliterate"*, *Harvard Business Review*, 1990). IMPACTS starts at the target result (**Leistung**), traces its required components backwards, cuts unnecessary work in **Minimize**, and closes each remaining step's inputs, outputs, check and routes in **Perfect**. Only then does **Augment** match each retained contribution to the right executor: deterministic code for fixed rules and calculations, smaller or frontier models by task difficulty for checkable language, and people for accountable judgement and customer contact.

Waiting to automate does not mean waiting to use AI. From phase one, an agent absorbs the folder mechanics, guides the interview in plain language, reads existing files, drafts the backward trace and surfaces candidates to cut, while people decide what stays. As context stabilizes and real cases accumulate, [Test](02_protocol/impacts-method.md#test) runs paired stratified checks so routine steps can move to smaller models or deterministic code without sacrificing outcome quality. Whenever the work does not earn Core binding or checks under [Tooling stop](02_protocol/impacts-architect/references/formwahl.md#tooling-stop), it stays in plain Markdown.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/method-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset=".github/assets/method-light.svg">
    <img alt="IMPACTS seven-phase method: Identify, Minimize, Perfect, Augment, Construct, Test, Scale" src=".github/assets/method-light.svg" width="100%">
  </picture>
</p>

---

## Progressive Architecture: Plain Files First, Optional Core

Start with plain linked Markdown folders and zero installation. Every populated top-level folder declares one ICM form in root `CONTEXT.md`. When Core binding is selected, process definitions freeze by Git tree OID, every attempt records per-file SHA-256 digests (`gelesen` and `geschrieben`), and `impacts view` compiles the workspace into read-only static HTML with zero server.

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
| Set up, structure or fix a workspace (Invisible Architect) | [Architect skill](02_protocol/impacts-architect/SKILL.md) |
| Inspect end-to-end synthetic runs | [offer walk](06_evaluations/offer-walk/CONTEXT.md) · [cold walk](06_evaluations/cold-walk/CONTEXT.md) |
| Install or run the CLI (`init`, `template`, `validate`, `hash`, `view`) | [Optional technical use](#optional-technical-use) |

---

## Optional technical use

The CLI requires Python 3.11+. Create a virtual environment (`python3 -m venv .venv && source .venv/bin/activate`), then install from one verified source:

From the published immutable Release [v0.10.0](https://github.com/Melvinanalytics/impacts-protokoll/releases/tag/v0.10.0), download the wheel, complete source archive and `SHA256SUMS` into one folder, verify every listed asset with `shasum -a 256 -c SHA256SUMS`, then run `python -m pip install ./impacts_protocol-0.10.0-py3-none-any.whl` (or extract the verified source archive and run `python -m pip install -e .`).

```bash
impacts init ../impacts-demo             # add --language de for German
impacts validate ../impacts-demo --json
impacts validate ../impacts-demo --preview-pin --protocol-source .
impacts template arbeitsschritt
impacts hash ../impacts-demo/vorgaenge/example/check/001 input --json
impacts view ../impacts-demo --out ../impacts-view --json
impacts view ../impacts-demo/vorgaenge/example/CONTEXT.md --json-stdout
```

`init` writes minimal Core workspace files (`.gitattributes`, `.gitignore`, `AGENTS.md`, `CONTEXT.md`, `hauptprozesse/`, `vorgaenge/`) and creates no Git repository. `impacts view` exports read-only static HTML (and optional `model.json`, or `--json-stdout` without writing files); it decides and changes nothing (see [Human view](02_protocol/impacts-method.md#human-view)). Stable Python interfaces are the CLI, `impacts view --json`, `impacts view --json-stdout`, `impacts_protocol.__all__`, `impacts_protocol.view.site_model(workspace, vorgaenge=...)` and `impacts_protocol.view.vorgang_model(path)`. [Tooling stop](02_protocol/impacts-architect/references/formwahl.md#tooling-stop) owns the ordinary-files and CLI boundary; [offer walk](06_evaluations/offer-walk/CONTEXT.md) and [cold walk](06_evaluations/cold-walk/CONTEXT.md) show end-to-end synthetic runs.

### CLI output and exit codes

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

Edition v0.10.0 (Open Beta). Use the published immutable Release [v0.10.0 release](https://github.com/Melvinanalytics/impacts-protokoll/releases/tag/v0.10.0) for new work. External adoption and independent-implementation gates remain open prior to v1.0; field feedback and adoption records are welcome under [External adoption and deployment gates](CONTRIBUTING.md#external-adoption-and-deployment-gates). Check `[project].version` in [pyproject.toml](pyproject.toml), `impacts --version` or `python -m pip show impacts-protocol`. Keep the complete source archive together: the wheel ships only the CLI, static viewer HTML, schemas and templates (including `impacts template herkunft` with nine fields, which is a template layout and not a universal line-count rule, and `impacts template ebene` for level routers); method, Architect, references and evaluations live in the complete source. A copied Architect folder is incomplete: it depends on parent protocol files and root guidance.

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
