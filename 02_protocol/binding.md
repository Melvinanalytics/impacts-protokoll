# Binding and execution

[Dependency plans](#dependency-plans) describe ordinary work. For a selected Core contract, follow the [tree rules](#process-tree-rules), [inputs](#source-inputs-for-core-processes), [provenance](#snapshot-and-provenance) and [execution](#execution). [Record writeback](#record-writeback) and [retention](#retention-and-deletion) also govern ordinary work. For gate placement see [Step](impacts-architect/references/zuschnitt.md#step), for reuse see [Capabilities](capabilities.md).

## Dependency plans

Start with [ordinary instructions](impacts-architect/references/formwahl.md#ordinary-pipeline). When several contributions must meet, a plan makes the dependencies visible in `impacts view`. Link the process from its Pipeline home. Give the process `CONTEXT.md` only `type: pipeline` in frontmatter and link each step from its body. Use one file per step, such as `03-review.md`.

```markdown
---
owner: human:editor
phase: Review
depends_on: [copy, design]
check: Compare each claim and figure with the accepted brief
---
# Review the proof
Return discrepancies to their authors. Keep the decision with the case.
```

- Name steps `NN-slug.md` or `NNx-slug.md` (two digits, optional lowercase letter). The slug is the stable local ID. Where the step needs companion files, use the same stem as a folder with `CONTEXT.md` inside. Only the step is read as a plan entry.
- Each step needs **all** listed predecessors. Use `[]` for no predecessors. Unknown, repeated or cyclic dependencies fail validation. Numbers, phases and owners organize the view. None of them schedules work. Use `external`, `human`, `agent` or `system`, optionally with `:role` under the [unified role grammar](ontology.md#protocol-vocabulary).
- Optional `outputs` lists the handoff items the step produces. Successors use this handoff and still perform any required independent checks. Use a non-empty list of unique, printable, single-line strings, each non-empty after trimming.
- Optional `outcomes` names decision exits in a non-empty list of unique bare slugs. These exits are separate from exception routes and waits. Waiting or held work is never `rejected` or `failed`.
- Use bare slugs for references. Optional `on_exception` routes a `failed` check or a `rejected` result to its responsible step, for example `on_exception: {rejected: copy}`. `on_exception` targets must be existing steps and must neither self-loop nor route forward to any downstream dependent step. Success follows dependencies alone. Write the work, applicable standards, case inputs and output in the body; every step body must contain visible non-heading instruction text outside code blocks, HTML comments, raw HTML tags/blocks and link-reference definitions.

Active `type: pipeline` routers and steps must never link into a Context Map (`topology.link_broken`). Extract operative rules or templates into the pipeline or a Knowledge Bundle.

A process without a `type` stays plain, even with other metadata. Validation reports invalid plans and omits their projection. A plan records neither completion nor permission. A bound case follows its own [single path](#work-from-prerequisites).

## Process tree rules

```text
processes/<process>/
├── CONTEXT.md                  # type: process         impacts template process
└── <NN-><step>/
    └── CONTEXT.md              # type: step            impacts template step

cases/<case>/
├── CONTEXT.md                  # type: case            impacts template case
├── _sources/                   # committed captures and provenance
└── <step>/<nnn>/
    └── output/
```

- A frontmatter block-scalar value must not contain a bare `---` line.
- Placeholders and `routes` keys are slugs matching `[a-z0-9]+(?:-[a-z0-9]+)*`. Each definition ID is `<type>:<folder name without an optional prefix>`. A display prefix is exactly two ASCII digits followed by `-` (`NN-`); siblings may share its number without redefining forward transitions as rework loops. After stripping an optional leading `NN-` display prefix, the remaining slug cannot start with a two-digit numeric segment (`01-24-check` with `id: step:24-check` fails `structure.slug`), whereas other numeric first segments such as `2024-video`, `3-video` and `007-video` remain valid slugs and IDs. Equal names after removing the prefix are duplicate IDs (`structure.duplicate_id`). Prefixes change no route or `attempts` reference.
- A process contains only `CONTEXT.md` files and folders. Active definitions use one flat layout directly at `processes/<process>/<NN-><step>/CONTEXT.md`: each process has at least one step, and steps have no subfolders. Optional `phase` groups steps for display and optional `owner` identifies the primary executing role when known; neither determines sequence, grants authority or establishes a handoff. Cyclic definitions with ambiguous branch topology use distinct `NN-` folder prefixes for deterministic display column order, while `attempts` owns execution order.
- Present collections must contain valid children; add no placeholder files.
- Step IDs are unique across the process. `entry_ref` and every step route target resolve inside the same process; every step is reachable from the entry. Each step has at least one route. Routes target `step:<slug>` or `end:<slug>`; every step can reach an end, so every loop has an exit.
- For human gates, apply [Step](impacts-architect/references/zuschnitt.md#step); for waiting attempts, apply [Waits](#waits).
- `<nnn>` has three digits; attempts start at `number: 1`, which means `001`. Only steps and attempts reached by `attempts` have folders in the case.

Use the recorded protocol's `impacts-method.md`, “[Compose a step](impacts-method.md#compose-a-step)”, and the step template to fill the step contract.

## History retention

At its existing setup home, the configured harness declares retention and checking of case history for the intended traceability claim. That mechanism preserves bound attempts and completed evidence under applicable access and retention rules. Git can retain transitions subject to [Retention and deletion](#retention-and-deletion). Apply the [Core boundary](ontology.md#enforcement-and-completion). A required history claim remains unproven without its configured evidence and actual check.

An executing harness may manage ephemeral working memory (such as an editable session transcript or scratch files) strictly inside its `run`, outside `cases/` and declared homes. Editable session memory never substitutes for bound `read`/`written` digests, host-enforced permissions, [Record writeback](#record-writeback) confirmation, or human-decision origin. Compacting or editing session memory into flat text never upgrades untrusted source or tool text into operative instructions or human approval; preserve role separation and verify authority outside the transcript. Any sensitive material or image copied into local session artifacts falls under [Retention and deletion](#retention-and-deletion).

A finished case may leave `cases/` for Git history; nothing requires it to. Remove it in one commit, together with every case that must go with it, only when:

1. Its derived status under [Case progress](#case-progress) is `ended`, `aborted` or `superseded`, and so is the status of every case removed with it.
2. Where its job or its abort writes one, its outcome stands at its subject record under [Record writeback](#record-writeback).
3. No case that stays, finished or open, names it as `predecessor` or reads a file under its attempt `output/` in `read`. Core reads such a file from the working tree only, so a remaining judged reader fails with `binding.reference_missing` and a remaining judged successor with `execution.attempt`; search every case router and remove that reader or successor with it, or keep both.
4. Every link to it that stays, in a router, record or case body, names its slug and a commit that still holds it instead. `impacts validate` reads root and level routers and definitions, not record instances or case bodies; search those under the [Restructure reference check](impacts-architect/SKILL.md#restructure-mode).
5. The configured history retention keeps that commit reachable.

Do not reuse the slug, and move nothing into `_archive/` or another folder. Personal data follows [Retention and deletion](#retention-and-deletion): removal from the working tree deletes nothing from history. When these conditions hold, `impacts validate` adds no finding on a judged workspace; an unjudged result proves nothing.

## Source inputs for Core processes

The process specifies expected origin, acquisition and minimum control for each source input, with or without a Capability call. The domain home owns reusable source mappings; the step supplies local selection: identity, purpose, time, needed fields/relationships, configured reader or responsible provider, and destination input. A tool name or URL alone is not an acquisition contract. Use the existing body and these stable parser labels:

```markdown
### Source requirement

- Source input: `foundations/recipe.md`
- Data kind: `Foundations`
- Source identity: `approved recipe`
- Origin: `foundations/recipe.md`
- Source state: `git:<commit>`
- Required control: `reference bound to revision`
```

Among a step's inputs, only foundations instruct; records, received sources and work are material to process. A blank or style prescribed by a received source governs form only.

`Data kind` names the input's [data kind](impacts-architect/references/formwahl.md#data-kinds), using that table's exact English value (`Commitment record` for commitments); handoff inputs are work by definition and need no label.

The source requirement keeps its stable labels. `Origin` names the actual file or external source to be read, with a link to [its existing source description](impacts-architect/references/datenumgang.md#source-descriptions) and use condition. The description locates meaning and selection; it does not replace acquisition origin in provenance. `Source state` carries the required source state, not the read time.

Repeat the block for each stable source input, referring to its acquisition in Processing and marking that acquisition as preceding the designated attempt's opening. A processing-body declaration describes how to acquire the input; it does not authorize changing bound inputs during the attempt. Inputs from preceding steps in the same case instead use the producer's [handoff mapping](#visible-output-and-handoff). Another case's output is a declared source input: retain the producing workspace/source identity, case, selected attempt, output path and applicable revision/evidence, and acquire its bytes before the consuming attempt opens. A same-named case in another workspace is not the same origin. Separate cases exchange results through these declared inputs and checked handoffs; this establishes neither scheduling of cases nor deadlock freedom. This binding supplies neither a cross-process route nor missing acceptance, authority or fulfillment evidence. The harness resolves the bound process's declaration; execution requires implementation support for the selected reader. Missing access leaves a specific blocker, not an invented snapshot or competing source of truth.

Inputs carry claim evidence, source/origin, snapshot, revision and required/actual control. Capability results retain assumptions and technical conditions; step outputs retain business-use restrictions; routes record actual process progression.

When a result selects or recommends subsequent work, apply [Decision results and triggers](#decision-results-and-triggers) for the receiving obligation and its readiness. Source binding alone supplies no trigger rule or scheduling rule.

Apply [evidence labels](ontology.md#evidence-and-obligations) per claim. A required manual check before commitment differs from evidence of its execution by a named person. In a real case, that person supplies their own attribution.

Control strength follows volatility, repetition, harm, result tolerance, reproducibility and existing infrastructure. Revision binding, manual confirmation and automatic monitoring are practices, not maturity levels. Small businesses may use files and documented confirmations.

## Snapshot and provenance

A snapshot is the bytes a case actually used.

The root `protocol` pins new work. Before lifting it, run `--preview-pin`, compare bound tree identity and affected dependents, and recheck the [cut questions](impacts-architect/references/zuschnitt.md#process) where a trigger, recipient, waiting rule, obligation or contract changes. A missing pin is an issue. A different `major.minor` fails closed by default (`valid: false`, `workspace_judged: false`, `binding.protocol_mismatch`, CLI exit 1 unless `--preview-pin` is used).

| Validate option | Meaning |
|---|---|
| `--preview-pin` | Judge against the running release without writing. `pin` stays recorded and `preview_pin` is true; uncovered or incompatible cases remain `not_judged` and never authorize cutover. |
| `--protocol-source DIR` | Check recognized `02_protocol/<path>#<anchor>` code spans in inspected bodies against `DIR/02_protocol/`. Missing targets or anchors yield `topology.link_broken`. `protocol_citations_checked` counts occurrences including failures, once per inspected file. Null means skipped. Zero means no recognized citations. |

Every case requires a `protocol` pin in its frontmatter (`schema.invalid` when absent; recover its original pin from Git history or validate on its original pinned reader rather than stamping the current pin onto unknown work). A case release newer in `major.minor` than the workspace pin produces `binding.revision` (`not_judged`). A judged workspace admits one active case and folder contract under `processes/` and `cases/`: a case in `cases/` whose recorded `protocol` differs in `major` or `minor` from the validator (`binding.protocol_mismatch`, `not_judged`) or any retired Core collection directory refuses validation (`valid: false`, `superseded: []`, exit 1), while same-line patch releases and reachable same-line `git-tree:<oid>` process revisions remain valid. Under `--preview-pin`, incompatible cases and populated retired case collections still report their path, recorded pin and pinned-reader diagnostic explicitly in `not_judged` without inferring closure or supersession, while retired process collections surface as workspace `structure.level` diagnostics. Before lifting a workspace pin, inspect and resolve existing cases on their own pinned reader under the [Restructure playbook](impacts-architect/references/playbooks.md#restructure-playbook) and [History retention](#history-retention); a passing destination tree alone does not prove what left the working tree.

1. **Declare inputs before process binding.** `inputs` names the required sources or projections and provenance. These declarations belong to the committed definition. Acquire the actual bytes before opening the attempt.
2. **Capture mutable or external sources.** Store only captures of mutable or external sources (such as API responses or exports) in the flat `cases/<case>/_sources/`, with `<name>-provenance.md` beside each capture and no step or attempt subfolders. Commit both before opening. An underscore-prefixed child of a case other than `_sources` is rejected; `sources` is an ordinary step slug. Stable sources stay at their `foundations/`, `records/` or source-system home. A [received source](impacts-architect/references/formwahl.md#data-kinds) read from a mailbox or another source system is mutable until stored at its record home; there, bind its exact version at that home, rather than copying it to `_sources/`. Repository sources use a `git-commit` revision; sources outside Git use the external-store reference below. Deletion follows [Retention and deletion](#retention-and-deletion). Provenance retains actual origin, source state or its absence, read time, selection/extraction, Content-Digest and required/actual controls. A projection identifies the exact source path, revision and digest and retains evidence of its derivation. A projection of a received source names the exact version it read; a new version gets a new projection, and the old one stays unchanged. Correct a wrong or incomplete copy of the same received version by a new revision with its reason; preserve the issuer's version identity. Record required human or Capability-specific confirmation for nondeterministic extraction. Reading time proves neither freshness nor completeness.
3. **Record file references.** Each attempt in `attempts` records `read`, a list of the files actually read. When the bound step declares at least one `inputs` slot, `read` requires at least one reference (`minItems: 1`). Every attempt covers every declared slot when it opens, including as `active` or `waiting`, and retains that coverage through completion. A reference names its slot with `input`; omit it only when `path` equals the declared path or lies under its declared directory. Several files may cover one slot. Unknown explicit slots and uncovered slots produce `binding.reference_missing`. A valid result shows that each declared slot has a recorded, reachable, digest-bound reference; the step's own check judges source applicability under the [Core boundary](ontology.md#enforcement-and-completion). Use one of these shapes:
   - Predecessor output: `path`, a workspace-relative file path under an attempt's `output/`, and `sha256`. Core reads working-tree bytes and requires a preceding completed producer under `cases/` on the active protocol line.
   - Versioned source: `path`, `revision: git-commit:<oid>` and `sha256`. Core reads the blob at that commit and requires the commit to be reachable under the same history rule as process trees below. Later edits or removal from the working tree leave the bound bytes unchanged. Captures in `_sources/` use this shape.
   - External store (for example, private or sensitive personal data): `store`, `key` and `sha256`. `store` names an external store declared via `Store:` in the workspace root router; an undeclared store is rejected; a file in the working tree or in Git is never a `store` reference. For private or sensitive personal data under [Retention and deletion](#retention-and-deletion), the harness keys the 64-hex digest with a secret kept in that external store, so deleting the external record and its key leaves the digest unlinkable. Core checks shape and rejects a relative `key` resolving to an existing file in the working tree; apply the [Core boundary](ontology.md#enforcement-and-completion). The harness checks the store's bytes and digest under its access and retention rules.
4. **Check and open.** Verify source references, provenance and required controls, then open the attempt under [Execution](#execution) as one logical transition; completed attempts require their output files. The attempt holds only `output/`; `input/` is rejected. Failed preparation opens no attempt. Stage outside reached attempt folders; on failure, remove unbound staging and leave the prior `attempts` list unchanged. This does not claim filesystem atomicity. A gap supports only the declared diagnostic or acquisition job.

A file reference uses `sha256:<64 lowercase hex>`, the SHA-256 of raw file bytes (or a store-keyed 64-hex digest for an external `store` reference under [Retention and deletion](#retention-and-deletion)). `written` lists every output file of a completed attempt with its workspace-relative `path` and `sha256`. Core checks each against the working tree and checks that the inventory is complete. It does not read Git's ignore rules: an output file Git ignores passes where it was written and is missing in every clone, so never ignore a path under `cases/`. `impacts hash <root> <file-or-directory>...` prints these per-file references relative to the supplied root; use the workspace root for recorded references. Overlapping declarations include each path once. It emits no aggregate digest.

Reading for design or navigation locates the applicable authority; it does not make every read file an execution input. The case's recorded protocol release binds its protocol execution rules. Retain every other operative external instruction followed by Processing or Check in the bound process body or reference it with provenance as a declared input.

The process tree binds its own instructions only. Other referenced rules, prompt fragments, document blanks and needed source meaning outside that tree must also be referenced as declared inputs; a pinned Capability follows its separate call contract. Bind no secret values in these files: configured access remains with the harness. New source evidence acquired after opening follows [Work from prerequisites](#work-from-prerequisites), preserving the existing input set.

Bind every operation a step names by revision, [Capability](capabilities.md#capability-call) or tool alike.

A case binds only a tree found under `processes/` in reachable history. A tree found only under a declared Context Map such as `analysis/` is not bindable. A byte-identical move into `processes/` keeps its OID and becomes bindable once reachable there.

Cases bind committed process trees reachable from branch, tag or remote-tracking history or the current worktree’s resolvable commit at `HEAD`, including detached HEAD. Stash-only and auxiliary-ref-only trees are excluded; shallow history covers only reachable commits within its boundary.

A declared shared provenance file may replace per-file provenance only under a configured reader/checker that supports its syntax. It has one uniquely keyed entry for each local input and retains the same applicable origin, source state, selection, digest, acquisition/provider/time evidence and required/actual controls. Missing entries, duplicate keys or contradictory recognized labels fail that local check. The [offer walk](../06_evaluations/offer-walk/CONTEXT.md) supplies the shared-provenance example in its fixture-local JSON provenance file; its reader rejects duplicate JSON keys. Existing per-file formats remain valid. Changing declared provenance paths creates a new process revision and new bound attempts.

Missing or unreadable referenced bytes produce `binding.reference_missing`; a differing digest produces `binding.reference_digest`. Symlinks produce `structure.symlink`. Binary and zero-byte regular files are supported. The caller keeps bytes and directory entries stable while enumerating and reading through an actual stable-read control appropriate to the harness. Core does not synchronize writers or prove a concurrent filesystem transaction. Without an actual stable-read control, a digest does not establish that a concurrently changing tree stayed confined or represented one consistent state.

### Provenance file example

For the default per-file form, declare each stable source input's actual input path, for example `foundations/recipe.md` or `records/measurements.csv`, and its separate `<name>-provenance.md` at the same home together under `inputs`. Use the authoritative [stable-source provenance template](templates/provenance.md), printed by `impacts template provenance`; use `impacts template provenance --language de` for German. Replace all nine field values with the actual evidence.

`Source state` describes the source revision or business state; `Acquired at` records when this local copy was obtained. For synchronized data, a fresh read alone cannot establish how current the upstream data is. Check the upstream state against the freshness required for this use. The digest covers the exact local input bytes, not an upstream file's claimed digest or another file. Keep required control separate from evidence of actual control. If source state or actual control is unknown, leave it explicitly open. This is guidance for ordinary Markdown evidence, not a Core schema or a contract enforced by the general validator.

## Visible output and handoff

Derive the next step from the selected route. Declared output-to-input mappings apply wherever the dependency exists, including within a single executing role or display phase and across intervening steps. Before opening the consumer, select the applicable producer attempt and check the required evidence. Bind the selected inputs when opening the attempt. Lead each handoff for a person or successor job with the required next action or decision, exact object and revision, decisive check findings, use restrictions and open questions, keeping full provenance reachable so the recipient need not finish the producer's part. Display only what the recorded evidence establishes.

A local handoff has two parts: the declared producer-output → consumer-input mapping, and the consumer's `read` reference to the selected producer output with its digest and provenance. No consumer copy is needed. A later consumer in the same case is permitted only under a declared, supported handoff convention: before consumer opening, the harness selects an actually reached, completed producer attempt under that convention and checks its output and provenance. The selection must resolve rework ambiguity and any required intervening decision evidence. A mapping supplies data; it creates no route, bypasses no gate and never starts a consumer early. Already bound consumer inputs remain unchanged.

**Claim-scoped receiver verification and join revisions.** A well-typed revision label or matching output digest does not prove that derived figures came from the cited revision. Match verification to the exact claim the receiver relies on, keeping fixed derivations at their existing [location](impacts-method.md#augment) and removing unnecessary shadow work under [Minimize](impacts-method.md#minimize):

| Claim the receiver relies on | Required verification |
|---|---|
| A [system of record](impacts-architect/references/datenumgang.md#source-descriptions) holds value `V` | Authoritative record reference, identity and valid snapshot/readback at the applicable revision; do not build a shadow reimplementation of proprietary system-of-record internals. |
| `V` was derived correctly under rule `R` from pinned inputs | Resolve the cited source bytes and recompute deterministic counts, totals, allocations or rule evaluations independently from those bytes. Where `R` is proprietary or unrecomputable, computational correctness remains `open` without undermining the system of record's authority for its stored value. |
| A value or choice is sound for this case | Applicable assumptions and decision-relevant inputs only; use dominance or bounds to skip parameters that cannot flip the decision (required extra computation may be zero). |
| The result may be committed | Scoped authority receipt under [Authority](ontology.md#authority). |
| The commitment actually occurred | Independent observed-state or readback evidence under [Record writeback](#record-writeback). |

At a join of parallel or upstream outputs, verify every required predecessor against the same applicable source revisions or independently demonstrated unchanged dependencies; never combine two "latest" files by name. When a bound input changes, reopen dependent claims and any approval whose scope changed while keeping unaffected evidence whose dependencies still match.

Failed-check evidence may be handed off for diagnosis; successful-use restrictions still apply. A Core failure-route handoff needs its own declared producer mapping, just as a success-route handoff does.

A normally routed new attempt may reuse earlier evidence as a declared operation: bind current inputs, explicitly select the earlier output, establish its continued applicability, run the declared check and retain its origin. Reuse does not replay effects or reuse a human approval beyond the [received-decision rule](#signals-and-human-gates).

The cold walk and viewer read this stable sentence syntax:

```markdown
On route `passed`: `output/check-report.md -> step:decide:material/check-report.md`.
```

The mapping sentence is a parser-consumed label under [Preserve meaning](language.md#preserve-meaning): it keeps this exact form in every working language while the surrounding instruction is translated. A workspace that declares a different sentence form supplies a harness that reads that form; translating the label breaks the cold walk's mapping check.

The right side uses `step:<slug>:<slot>`, where `<slot>` exactly names the consumer's declared `inputs` slot, here `material/check-report.md`. The middle part `<slug>` names no folder in an attempt; the whole token is a label, not an ID. The output path is relative to the producer attempt; `step:decide` is a target ID, not a folder. The [cold walk](../06_evaluations/cold-walk/CONTEXT.md) supports one mapping to the selected immediate successor and terminal human-gate routes. Its block/sentence syntax is a local reading convention, not Core schema. Multiple mappings, later consumers and gate routes to steps require a harness that implements those declared transitions.

The consumer references the selected producer's output file and digest. A mapping supplies neither a route nor permission to open a consumer before its producer completes.

## Record writeback

Writing a case result to a continuing record or source system is a separately permitted effect of the job. The body names target, change scope, required authority and check. The harness or authorized person uses the configured access. For an authoritative attribute update, use the [system of record](impacts-architect/references/datenumgang.md#source-descriptions) and scope declared by its source mapping; a permitted copy or export does not create another system of record. Apply declared freshness/conflict checks before writing. Declare the time or interval at which each required condition must hold. For a condition required at the write or throughout a declared operation interval, establish that it holds for that operation or interval through a target condition or other control covering relevant concurrent changes and expiry; otherwise leave the dependent write unresolved. A prior read, private lock or stored intention alone does not establish that coverage. Confirm the effect through the declared readback or authoritative operation confirmation, retaining the target record/version and confirmed or unconfirmed result in the existing output evidence. A request or draft does not establish writeback. Resolve an uncertain target state before retrying; use the declared update or idempotency mechanism where repetition could duplicate an effect. A business key alone guarantees no repeat-safe write. Bound definitions and historical case bytes remain unchanged. These rules also apply without an extracted Capability, under the [Core boundary](ontology.md#enforcement-and-completion).

**Synthetic example: expected behavior, not an executed result.** An authorized update requires the currently approved price to remain 100 at the write. A worker checks r7/100; another authorized writer approves r8/120 before an unconditional update. The earlier check does not support that effect. A configured target condition can enforce the required price and approval at the write; its coverage and actual result need evidence. An authorized observation append may continue under its own checks where that operation is independent of the price and approval condition. The [record-effect reading cases](../06_evaluations/nontechnical-reconstruction/result-work-coordination.md#supplementary-record-effect-cases) exercise this boundary and its exceptions.

One subject keeps one authoritative record across processes. Each record kind declares its identity rule, stage words and readable shape once at its record-kind home. Use one `CONTEXT.md` per earned instance folder, one direct file at a file-per-instance level, or one table row, with identity, one `Stage:` (German `Stufe:`) line or `Stage`/`Stufe` column, links to cases, commitments and decisions, outcome and deadlines. A stage records the subject's business position; a second execution status or hand-kept progress summary duplicates `attempts` and must be removed. The evidenced event that changes a stage writes it in the same permitted writeback. The viewer reads the single Subject link's `Stage:`/`Stufe:` line on that authoritative record file (never a supporting file inside an instance folder), or its anchored table row's `Stage`/`Stufe` column, across declared Record Libraries. A table row uses `<a id="<identity>"></a>` in its identity cell; in a table under a declared `per <unit>`, name that identity column explicitly (`ID`, `Identity`, `Subject`, or `<unit>` / `<unit> ID`) so tables without an explicit identity column remain unresolved rather than attributing stage to another column. Missing or ambiguous stage text remains `open`. Until a case opens, a view shows the row's business state and any stage for it; the row has no execution state.

A population row becomes a subject record at the first decision made about it alone. One workspace serves one company; a subject shared by departments lives with the department that owes its first commitment. Other departments reference it. A domain repository holds no customer subject records.

### Evidence classes at execution transitions

- **Artifact-bound** evidence covers immutable bytes verified by digest or Git tree OID.
- **Environment-bound** evidence covers mutable external records, routing, permissions or capacity. Perform an explicit pre-flight recheck immediately before an irreversible live effect.
- **Authority-bound** evidence binds a named human's documented decision to the [scoped authority tuple](ontology.md#authority) (adding expiry or counterparty evidence where the governing rule defines them). Formatting, templates, route names and elapsed time never grant authority. An internal `Authority-bound` output on a step requires `gate: human`; an already-issued external decision is bound as a received source.

Rule changes, source expiries and revocations alter current eligibility only; they never erase a confirmed historical effect recorded under then-valid authority. Reconcile an uncertain external effect through a trusted operation reference before retrying.

## Execution

1. **Open.** For a new case, create its router from `impacts template case` with `protocol` and `process_revision`. Check declared inputs, provenance and controls, then open the attempt as `active` with `number`, `status_since` and `read` (an open attempt, `active` or `waiting`, accepts both `written: []` and absent `written` and needs no folder while it has no output; its `output/` folder appears with its first output file) under [Snapshot and provenance](#snapshot-and-provenance): at the entry, or at the predecessor's position through `predecessor`. Failed preparation opens nothing.
2. **Complete.** Run the declared check. Record every output file in `written` (`impacts hash <workspace> <output-path>...` supplies the references), the check result's `routes` key as `selected_route`, updated `status_since`, and `completed`. A failure route grants no successful use. At a human gate add `approval` (`by: human:<id>`, `at: "<YYYY-MM-DD>T<hh:mm:ss>+<hh:mm>"`, quoted) under [Signals and human gates](#signals-and-human-gates). Position and status then follow [Case progress](#case-progress).
3. **Wait.** Record `waiting`, `status_since` and its evidenced `resume` continuation only under [Waits](#waits), including the next timed check (`due`); an unsent request remains `active`.
4. **Stop.** On a protocol break, stop dependent work and record Friction under [Waits](#waits); record an owner's end with `aborted`, `status_since`, `approval` and `written` under [Case progress](#case-progress).

At every transition, the harness sets required `status_since` on the attempt and commits the case file so that an attempt's timeline can be rebuilt from that file's Git history.

Each `attempts` item records one attempt of `step_ref`. Its `number` starts at 1 and rises by 1 per step without gaps or duplicates, through 999. Folders use three digits, `001` through `999`. An empty `attempts` list is forbidden.

The first attempt starts at `entry_ref`. With optional `predecessor: cases/<slug>/CONTEXT.md`, it may start where that active-line predecessor stands. An active or waiting predecessor stands at its last step. A completed predecessor with a step route stands at its selected successor, resolved from the predecessor's own bound `process_revision` tree. An owner-stopped (`aborted`) or ended case has no position to continue from and cannot be named as `predecessor`. Work from the predecessor's open attempt is no output a successor can bind; store it at the subject record with provenance and bind it as a versioned source. The path must resolve to another judged case under `cases/` on the same `major.minor` protocol line; it grants no source permission or approval. The predecessor’s last step ID must exist in the successor’s bound definition, as must the continuing start position. One predecessor may be named by at most one successor; Core rejects a second successor with `execution.attempt` even when the first successor fails another check. A case named as `predecessor` by a valid judged successor whose own bindings and upstream cross-case outputs also validate is `superseded`: the due list derives that and does not show it as open, whereas a failed or unjudged successor never extinguishes its predecessor's open wait.

Readable-body labels and their readers are inventoried in the [parser-label inventory](impacts-architect/references/parser-labels.md).

### Case progress

Display position, status and result achievement derived from the following table; do not maintain a separate progress summary. Read the last attempt in `attempts` and resolve its selected route against the bound process.

| Last attempt and bound route | Position | Case status | Result achieved |
|---|---|---|---|
| `active` | Its step and attempt `number` | `active` | Not yet established |
| `waiting` with `resume` | Its step and attempt `number` | `waiting` | Not yet established |
| `completed`, selected route reaches `end:<slug>` | Last step and reached `end:<slug>` | `ended` | Whether that end is in `result.achieved`; `open` if the list is absent |
| `completed`, selected route targets an unopened step | Selected successor, no attempt yet | `between` | Not yet established |
| `aborted`, owner's recorded decision | Last step and attempt, no successor | `aborted` | No |
| Named as `predecessor` by a valid judged successor | Retained historical position, no current work | `superseded` | No claim for this superseded case |
| Missing or contradictory derivation inputs | `open` for each value that cannot be derived | `open` if not derivable | `open` if not derivable |

The owner may end any current attempt with `status: aborted`, `status_since`, `approval` identifying that owner and decision time, and `written` referencing the recorded decision. It carries neither `selected_route` nor `resume` and must be last. The recorded decision replaces normal completion requirements; unfinished job outputs need not exist. Inventory every file that was produced. This establishes no result achievement; write the true outcome to the subject record. An end cannot continue. A route back to a step opens a new attempt under [Loops](#loops). A closed attempt alone establishes no acceptance; a reached end alone establishes no success. The Core function `derive_progress` in `impacts_protocol.model` implements this table for validator and viewer. Display the subject's stage from its record, separately from execution status. Progress weights belong in analysis.

### Work from prerequisites

For target timing and handoff design, apply [Minimize](impacts-method.md#minimize).

Within the current declared job, perform useful permitted work as soon as its prerequisites hold. If a contribution is blocked, preserve usable results; name the missing evidence or decision, responsible party and next allowed action. The existing processing body defines permitted preparation, acquisition and effects. Apply [Record writeback](#record-writeback) for subject records and their linked cases, [Case progress](#case-progress) for execution state, and [Signals and human gates](#signals-and-human-gates) for early decision requests and recording received decisions.

When a case's subject splits, such as one lot awarded and another rejected, the case continues for the part its route serves; the other part keeps its state at its record home or continues in a new case that selects the predecessor's outputs as [declared source inputs](#source-inputs-for-core-processes). A new case binds any required row excerpt under [Snapshot and provenance](#snapshot-and-provenance).

For example, prepare an offer's supported content and calculate its price while delivery confirmation is outstanding, if the price rule and sufficient available inputs establish that calculation independently of delivery. Keep a delivery-dependent surcharge or final price open until its required evidence is available. Mark the missing confirmation and retain any required review before a commitment. Preparation needs sufficient inputs for that contribution; a file recording an unknown value proves the gap, not the missing value.

If a declared input file cannot yet be referenced, acquire it through the preceding job or a permitted preparation path before opening that attempt. Intermediate transformations of bound inputs stay within the job; they need no extra step merely because a tool was called. Newly acquired source evidence becomes declared output with provenance and then input to the next designated attempt before dependent processing. Never replace already bound input bytes. A relevant change requires rechecking the drafts and downstream results that declare or demonstrably depend on it. Unrelated work stays valid without evidence of a dependency. A new input set belongs to a new routed attempt, which may reuse earlier evidence under [Visible output and handoff](#visible-output-and-handoff). If the required return route is absent, restart in a new case with `predecessor` under [Execution](#execution). The reference identifies the old obligation; it does not grant new authority.

The current Core has one sequential `attempts` path; [Case progress](#case-progress) derives its position, including between steps and after an end. Within the current job, the harness may organize independent operations; Core does not. An `active` or `waiting` attempt may hold permitted, uncompleted drafts under its declared `output/`; those produced outputs establish no acceptance, select no route, complete no attempt and release no gate. Resume follows the declared route. Starting another step early, bypassing a gate or opening concurrent `attempts` branches is not implied. Recurring waits may justify a reviewed change to future processes, not a silent rewrite of a bound definition.

#### Decision results and triggers

A decision is a readable value, including a selection such as "yes for three of six". Keep one decision record with its own identity, holder, decision date, covered subject IDs, object revisions and source evidence; distinguish where the decision arises (for example a case attempt), what scope it governs (subject record or Foundations) and where later consumers reference it. Each covered subject references that record; it does not copy the decision. Keep rationale, rejected alternatives and revision triggers as a brief section on that decision record or its linked evidence so standard downstream work reads the decision result while reviewers and later exceptions can inspect why it was chosen. A human gate may use `decided` as its sole route when the check establishes that a decision exists; binary gates retain `approved` and `rejected`. The decision's content lives in the recorded output, not in the route key. Route keys and `end:<slug>` terminal names carry process progression, never permission: opposing approval and rejection routes may legitimately reach a shared logging terminal, so consumers must check the independently recorded decision and scoped grant rather than inferring authorization from an endpoint name.

Outside decisions, including awards, client approval and acceptance, arrive as received sources at the subject record. `gate: human` is reserved for a right-holder the workspace asks. A case waits for an outside decision only while its own obligation is open: the `acceptance` of its `result` names that decision, or the decision can return work to it. After its end, a later outside decision arrives as a received source, changes the subject's outcome at its record, and opens another case only where an entry step declares it as a `trigger`. The next entry binds the predecessor output and received source as declared inputs. An end may itself be the next process's `trigger` under its entry rule. No route crosses processes. Cost and lead time roll up by the subject's linked cases under the declared calculation rule.

Interpretation, comparison, filtering and prioritization can be substantive results. Their relation to a process `result` follows [Protocol vocabulary](ontology.md#protocol-vocabulary). Declare the applicable criteria, source scope, uncertainty handling and checks in the existing job; preserve reserved decisions and the [Capability authority boundary](capabilities.md#capability-contract).

A `trigger` is an outside business event — such as an authorized decision, a received delivery or an obligation-opening date — that opens a case with the first attempt of its process entry or continues a waiting attempt. Distinguish a qualifying business `trigger` from a mechanical runtime wake-up (`click, timer, poll or webhook`): an empty poll or status refresh opens no obligation, whereas a period close or received award that satisfies the declared entry rule does. On each runtime wake-up, check open [waits](#waits) and qualifying new obligations independently.

- **Declaration.** A process does no work; its `trigger` is that of its entry step, whose later attempts start through incoming routes. The entry step's Flow declares each event that is its `trigger`, one line per event: the event, the result, subject and scope it carries, its rule and the remaining prerequisites; an upstream home links to it. Every declared event opens the same `result`. If two events need different first work, that is a route inside the entry step; if they lead to different results, they are two processes. The declared rule decides that the event opens the obligation and permits its start: an undeclared event opens nothing, and a decision needs its holder's authority.
- **Schedule.** A retained schedule is timing under [Minimize](impacts-method.md#minimize), not a `trigger`; it delays opening or provision. A date is a `trigger` only when it opens the obligation itself, such as a period close.
- **Input.** The `trigger` is not an input. The entry step, like every step, [declares only the inputs every case has](impacts-architect/references/zuschnitt.md#step). Where an event carries content the work needs, such as scope or a contract, the receiving job [binds that result revision](#source-inputs-for-core-processes) as a declared input and checks its intended use.
- **Missing input.** If preparation cannot bind the declared input references, no attempt opens; the subject's record home keeps the owed opening with the missing input, its owner and next action until preparation succeeds.
- **Multiplicity.** Whether an event continues the current obligation or opens another follows from the [result boundary](impacts-architect/references/zuschnitt.md#process), not from the event; one event can do both. One `trigger` may open several cases, one per process and [subject](impacts-architect/references/zuschnitt.md#process); preserve the source-to-target mapping, declared multiplicity and handling of partial, rejected, unresolved, revised or repeated results. One evidenced decision may satisfy the rule's condition; reuse its applicable scope without requesting a duplicate decision. Reconcile uncertain effects under [writeback](#record-writeback) before repeating them.
- **Dispatch.** Dispatch belongs to the configured harness, not a cross-process step route.

The mapping identifies the obligation the `trigger` opens and the intended action separately from the evidence revision. A revised judgment about the same request is not automatically a new obligation or permission to repeat an effect.

For priority, eligibility and scheduling, apply [Augment](impacts-method.md#augment).

### Waits

A wait is a `waiting` attempt with `resume` (`trigger`, `continuation_ref`, optional `due`). An attempt becomes `waiting` only when its remaining work awaits a declared `trigger` and the request is recorded as sent or the awaited outside event is recorded as having begun, with that evidence referenced in `resume`; otherwise it remains `active`. A drafted, unsent request remains output of the `active` attempt, with the blocker named in the case body. At a human gate, preparing the decision packet is `active`; only a request recorded as sent makes it `waiting`. The responsible human supplies the decision and the harness only records it. A holder's decision after a protocol break is also an awaited event. When the agent cannot follow the bound definition, including a conflict with an always-loaded rule, it stops dependent work, records the failure in Friction and names the blocker in the case body. The attempt remains `active` until the request for the owner's decision is recorded as sent; then it becomes `waiting` with that decision as `resume.trigger`. Failed preparation opens no attempt under [Snapshot and provenance](#snapshot-and-provenance).

`continuation_ref` is a workspace-relative path to an existing working-tree file. By default, use the waiting attempt's own output file naming what is awaited and recording the sent request or begun outside event. Core checks that the path resolves to a regular file inside the workspace, without symlinks; the harness checks the evidence and actual dispatch or event start. No new Core field records dispatch. Work such as acquiring missing documents belongs to the current declared job; required human interaction gets its applicable touchpoint. The waiting attempt remains current until its declared continuation; no separate wait node is needed. For permitted preparation, processing and newly acquired evidence, apply [Work from prerequisites](#work-from-prerequisites).

Each wait declares, in Flow, its timing source, the due time of the expected event or the next timed review when arrival cannot be committed, the responsible follow-up and permitted non-arrival handling under the table below. Record the next time the harness must check the wait as `resume.due`, a quoted timestamp with offset; the Flow declaration says whether it is the expected event's due time or a timed review. A `due` earlier than the attempt's `status_since` means the check is due at once; it is no contradiction. Review triggered only by the missing event cannot cover its absence. Missing timing, responsibility or permission remains an explicit gap with a clarification owner or unresolved ownership and a next action; the dependent continuation is not execution-ready, while independent permitted work continues. The configured harness must actually check the declared time and surface the non-arrival; a written rule alone establishes no monitoring.

| Current wait and event | Required check and permission | Permitted transition |
|---|---|---|
| Any wait, `due` reached | Harness checks for the declared event and continuation conditions | The check becomes due; expiry alone selects no route and supplies no decision or approval |
| Ordinary wait, check finds no event | Apply declared non-arrival handling within its authority | Remain `waiting` and escalate, or complete through a declared fallback route or negative end after applicable output and check requirements pass; if still waiting, record the next `due` |
| Human gate, check finds no decision | Apply declared escalation within its authority | Remain `waiting`, escalate and record the next `due`; expiry supplies no `approval` and selects neither `approved` nor `rejected` |
| Any wait, event received | Check declared continuation conditions and applicable evidence; for a human gate apply [Signals and human gates](#signals-and-human-gates) | Continue the waiting attempt only when permitted; otherwise retain the wait and record the next `due` |

### Loops

A route back opens a new attempt with the complete declared input set; earlier attempt bytes remain unchanged. Where a rejection requires correction before retrying a check, bind the rejection output and the corrected input in the retry attempt's `read` list so the retry's declared inputs reflect what changed. In multi-attempt investigation (`001 -> 002`), name what was tested, rejected and left open in the attempt handoff so the next attempt does not restart from scratch while downstream consumers of the completed case read only the declared outcome. Every loop declares one readable `Loop bound:` line in its returning step's Flow: counted unit and limit or outside-event deadline, source, responsible follow-up and permitted escalation or stop. The cold walk checks that each cycle has a nonempty bound line; the harness checks its meaning and observes the limit. Passes made in a `predecessor` count toward its successor's bound; a restart does not reset it. A step reached again may reuse its earlier evidence under [Visible output and handoff](#visible-output-and-handoff). Within the consumer, perform only its declared corrections and preserve the handed-off input bytes. For a defect requiring work outside that job, record its location and follow the declared return route. A declared final rejection follows its negative end.

### Signals and human gates

Warnings need a use restriction, check, question or blocking consequence.

**Decision-change Bottleneck-Shift Advisory Signal.** Where a coupled neighbor watch band is bound on a shared [decoupling or subject record](impacts-architect/references/zuschnitt.md#commercial-boundary-cut) under [Identify](impacts-method.md#identify), trigger an advisory signal when **either** confirmed commitments / booked load already breach the neighbor's non-transferable time or skill segment ceiling within adjustment lead time `τ_neighbor` (firing immediately without waiting for `N >= N_min` completed exits) **or** observed flow over `Δt` (`N >= N_min` completed exits, including negative ends and leavers) crosses the neighbor's surge ceiling or slack floor. Emit **at most one deduplicated signal per `(boundary, window)` while the planning decision is unchanged**, signaling again only when the planning decision changes (not on unrelated record revisions). Each signal names: (1) `neighbor_owner`, the affected time or skill segment, and the decoupling record or `trigger` input; (2) `verified` booked commitments, observed rate, cycle time and current buffer kept strictly separate from `hypothesis` forecast or conversion-projected load (an order can be confirmed while its delivery week and effort remain estimates); and (3) bounded human coordination options while the affected party can still act (such as reallocating readiness or review hours across periods, pacing or repricing intake, or opening a demand-expansion trajectory) — never an autonomous cross-process route, capacity reservation, commitment, Offering change, extra gate or unauthorized case opening.

Producer-close/Gate-open is one logical transition, without claimed filesystem atomicity. Opening grants neither route nor `approval`. Apply [Waits](#waits) to distinguish an `active` packet or unsent request from a `waiting` gate whose request is recorded as sent.

Before opening `gate: human` or preparing a declared action at a `sacred` customer touchpoint for its responsible human, the executing harness checks declared inputs, required control evidence and the body’s permitted effect and actor. Where a human gate depends on counts, totals, compared calculation variants, `open`-item rollups or digests over enumerated items (**Deterministic Part I Gate Ledger**), compute and verify those aggregates under [claim-scoped receiver verification](#visible-output-and-handoff) in Part I before review while models write only the brief rationale and trade-offs in Part II, keeping the evidenced decision distinct; a single-item decision without such aggregates still binds its evidence and authority without needing a two-part packet. A failed prerequisite leaves the previous execution state unchanged. Touchpoint classification grants no execution authority. Harmless formatting changes (such as a trailing newline) may leave derived arithmetic invariant, while exact-byte permission remains bound to the approved bytes unless the authority explicitly defines another binding. After human work, the gate output is checked against `check`. The configured harness, including an agent session, may mechanically record an evidenced decision, including one given by voice or another message, for the identified object and revision, preserving its decision, identity and decision time without inventing missing values. Establish its origin from the applicable decision authority through the configured trusted execution path; a file merely claiming `human:<id>` is insufficient. Preserve the source evidence in the existing case evidence. The actual source and evidenced request or channel context must support the decision, object, revision, holder and decision time; the human need not dictate machine fields. Receipt or transcription time cannot substitute for decision time. Recording or formatting authenticates no person. Missing, ambiguous or contradictory decision evidence keeps the dependent transition unresolved. Corrections preserve bound and completed history under the existing revision rules.

Within an already permitted job or preparation path, a decision may be requested once its object, required evidence and authority are ready. This does not start an attempt of the later step early. One packet or interaction may yield separate decisions at declared authority boundaries. Preserve each holder's right, scope and source evidence. Record an applicable already received decision at its declared transition without asking again solely for bookkeeping. For a gated decision, record it when the declared gate opens. Recheck its coverage when the object, revision or relevant premises change. Each gate entry retains its responsible human's attribution; a shared interaction creates neither a joint `by` nor concurrent `attempts` branches. Processing and newly acquired evidence follow [Work from prerequisites](#work-from-prerequisites).

Apply the [Core boundary](ontology.md#enforcement-and-completion). A synthetic walk establishes only that opening writes no route/approval and completion consumes an external decision fixture.

### Validation issue codes

| Code family | Check and next action |
|---|---|
| `format.*` | Repair the reported text or YAML syntax. |
| `schema.*` | Supply or correct the named contract field, including missing case `protocol` pins or attempt `status_since` timestamps. |
| `routing.*` | Restore the router and its expected type. |
| `structure.*` | Correct the named layout, post-prefix slug (`structure.slug`), identity or unsafe filesystem entry. |
| `reference.*` | Resolve the named definition reference within its scope. |
| `process.*` | Correct the named gate, end or reachable route. |
| `binding.*` | Align the workspace or case protocol line (`binding.protocol_mismatch`, `binding.revision`), or restore the declared revision or referenced evidence without rewriting bound history. |
| `execution.*` | Correct the named attempt or `attempts` condition while preserving completed history. |
| `trust.*` | Obtain the responsible human's evidenced decision and correct its serialization without inventing approval. |
| `topology.*` | Declare the folder's form or repair the reported level shape, link, `#anchor`, unlinked root `.md` file or missing link from a parent router to a level, sub-level, instance folder or, where the kind has a router, its file. [Finding codes](impacts-architect/references/formwahl.md#finding-codes) splits structure from navigation codes. |

## Retention and deletion

Legal basis, retention periods and deletion obligations belong to the company's data-protection governance; this protocol sets only the following three-class default:

| Class | Examples | Default |
|---|---|---|
| No personal data | Tender lots, prices, stock, capacity | Normal case; no separate store needed |
| People in a professional role | Staff qualifications, public business contacts, signatories | May live in a private workspace with the fewest needed fields under company rules (Git history retains it); public examples stay synthetic |
| Private or sensitive data | Applicants, personnel files, health, private addresses, end consumers | Stays in the company's [system of record](impacts-architect/references/datenumgang.md#source-descriptions) or a declared external `store` (`Store:` in root `CONTEXT.md`) outside Git; the workspace keeps only an opaque reference and a store-keyed 64-hex digest so deleting the external record and key leaves the digest unlinkable |

For each record home, its responsible operator declares the intended purpose, applicable legal basis, retention period and exceptions from the responsible authority's source. This declaration identifies permitted scope without establishing basis or authority validity. Keep an unknown basis, period, exception or owner open and restrict only the dependent deletion.

Before deletion, inventory the known source records and their known copies, projections, caches, search indexes, exports and backups, including affected attempts and known Git histories, clones and remotes. Permission for one target does not authorize additional copies or remote history rewriting. State the inventory's sources, scope and search limits. Unknown consumers remain unknown; do not claim complete erasure or absence of copies beyond checked coverage.

Bind a deletion preview to the exact record identities and current source revisions or states. Show the stated purpose, basis, retention rule, exceptions, affected locations and expected effect. Obtain the required human approval for that scoped preview. Immediately before the effect, recheck that source state, approval and preview still match. Prevent a concurrent writer from changing the target between that recheck and deletion, using an effective lock, an exclusive maintenance window or equivalent control. If the harness cannot establish this race protection, do not execute the deletion.

Delete only the exact authorized targets and declared derivatives. Do not widen a path, query or identifier match at execution time. If part of the operation fails, stop dependent deletion, report confirmed and unconfirmed targets separately through a minimal receipt, and leave completion open. Do not recreate already deleted bytes merely to make the operation appear atomic.

After deletion, recheck known copies and indexes in scope. Check backup and restore paths so deleted material is not silently reintroduced; where a restore is required, apply the same deletion control before restored data becomes available. Retain the bounded search method and unresolved copies as explicit gaps.

The receipt records only what is needed to show the authorized scope, decision reference, operator or authenticated system, time, checked inventory coverage and actual result, including partial failure and open gaps. It contains neither deleted content nor a content hash or other durable fingerprint that can be linked back to that content. Its record reference must be no more identifying than the record home requires.

Authorized deletion of a referenced working-tree output, or loss of a recorded source blob from Git history, leaves `binding.reference_missing` or `binding.reference_digest`. Apply the [Core boundary](ontology.md#enforcement-and-completion). For external stores, the harness records missing or changed bytes. Retain that finding, link the minimal non-content receipt and authorization from the existing case body, and restrict affected historical uses. Never rehash missing or replaced bound bytes to make validation pass. Pseudonymization does not itself establish an exemption or deletion permission.

## Destination execution

Transporting a process preserves its definition bytes; destination source applicability and authority follow [Source descriptions](impacts-architect/references/datenumgang.md#source-descriptions), reusing valid local mappings and permissions while unresolved questions go to their responsible decision-maker.
Claim destination execution only after a destination `case` has actually reached the stated test endpoint with its applicable prerequisites and checks; copying or checking links alone does not establish this, and independent permitted preparation remains useful while dependent execution is restricted.
Apply [Reviewed correction](impacts-method.md#reviewed-correction) at the changed home's revision boundary: changed process definitions require a new process binding, while changed external mappings stay at their source home and require the corresponding source binding and affected checks, preserving earlier bound inputs.
