# ICM form selection

Choose a home by what someone will change or retrieve: distinguish changing a reusable instruction from producing one case's result, and identify who steers, checks and relies on it. Treat form selection as provisional until [Minimize](../../impacts-method.md#minimize) and delivery bounds settle. For a new result, [trace it backwards](../../impacts-method.md#reverse-engineer-a-product-or-service). For a business question use [capture](../../impacts-method.md#capture-business-meaning). Follow [Use](../../ontology.md#use) for existing meanings and [Author or change](../../ontology.md#author-or-change) when they change. Keep [evidence and obligations](../../ontology.md#evidence-and-obligations) with each claim in the [working language](../../language.md#enforce-at-use-boundaries).

## Select the form

| What needs a home? | Form | Keep separate |
|---|---|---|
| A repeatable result with its inputs, work and check | [Ordinary Pipeline](#ordinary-pipeline), or a [Core contract](#tooling-stop) when its binding or checks matter | The instruction, each case's work and the authority to act |
| Continuing facts, decisions or staged evaluation charters about identifiable subjects | Record Library, one shape per kind | Keep status with the record. Link to the work that produced it. |
| Domain meanings, standing rules, source mappings, examples and templates | Knowledge Bundle | Cite received sources at their record home by version and digest. |
| Observations, relationships, open questions or alternatives across files | Context Map linking their [evidence homes](#analysis-placement) | Derive summaries. Keep the underlying claims at their sources. |
| Independent Pipelines | Umbrella routing to each | A router earns no new unit or shared state. |
| A repository whose code agents change | System Map using the existing root and local routes | Preserve the forms and ownership of its contents. |

### Ordinary Pipeline

Where commercial obligations differ, [separate their triggers and acceptance](zuschnitt.md#commercial-boundary-cut). Parallel customers, orders and teams can share one definition.

Start as soon as the recipient, repeatable result and how to check it are recognizable. A [single job](../../impacts-method.md#document-a-recurring-job) may fit its existing file. Give a process its own folder when people need to find or resume it independently. Mark uncertain premises and their effect on use. A wait, new tool or change of actor alone keeps the same [unit](zuschnitt.md#process).

Synthetic example (`hypothesis`). The writer can draft this instruction before the first request arrives. Each case keeps its request and resulting brief together. Add the [workspace header](../../../FIRST-WIN.md) only to request structural validation.

`CONTEXT.md`

```md
Working language: en

Form: delivery/ Pipeline per service
[Prepare a brief](delivery/CONTEXT.md)
```

`delivery/CONTEXT.md`

```md
For a new request, [prepare the production brief](brief/CONTEXT.md).
```

`delivery/brief/CONTEXT.md`

```md
Prepare an internal brief for the producer from the case's authorized request.
Match each promised item to the exact request revision and cite it beside the item.
If scope is missing or conflicts, mark that item open until the requester clarifies it.
Save the draft in the same case. Check each item against its source in both directions.
No release or customer contact is authorized by this instruction.
```

### Folder structure by form

Use populated folders. At the root, declare each top-level folder with one unindented `Form: <folder>/ <form> per <unit>` line. The unit tells the reader what one entry represents. Code folders omit `per <unit>`. No declaration is needed for `processes/`, `cases/`, dot entries, Git-ignored entries or `__pycache__/`. Reserved names have fixed forms. Other domain names may use any applicable form, including Context Map.

| Form | A level holds | What structural validation checks |
|---|---|---|
| Pipeline | A top-level home of plain process folders, each with a `CONTEXT.md`. Optional [dependency plans](../../binding.md#dependency-plans) describe work with material joins. Core uses `processes/` for definitions and `cases/` for bound cases. | Loose files and missing process instructions fail. Core checks its own layout. A bound case needs a committed definition under `processes/`. |
| Record Library (fixed for `records/`) | Only record-kind sub-levels, period sub-levels of one kind, or instances in one shape. Use a folder each or a file each, which may be one table. With instance folders, keep the kind's table in the router. | Mixed shapes fail. The level router links each sub-level or instance folder itself. For file instances a router is optional and, if present, links every file. |
| Knowledge Bundle (fixed for `foundations/`) | Foundations, with any entry folder declared as a Knowledge Bundle sub-level; optional 6-column domain routing tables (`ID \| When/If \| Then/How \| Next \| Avoid \| Why`) behind an explicit intake scope check | The router links every entry; undeclared folders and ISO date prefixes fail. Structural and navigation checks verify links and declared table headers only, never rule prose or approval completeness: the executing harness derives which decisions the case and governing rules require and verifies their evidence for the exact version, recipient and action before any effect (leaving technical enforcement `open` where no checker exists). |
| Context Map (fixed for `analysis/`) | One file per capture or one folder per captured case | The router links every entry. Any declared `Context Map` folder (`analysis/` or another domain folder declared as `Context Map`) may retain unbound `type: process` candidate definitions at any depth without a shape finding. |
| `Capability` (fixed for `capabilities/`), `Tool`, `Check` | Code and its documents, top level only | A misplaced process definition fails. |

**Route readers.** Link each populated Pipeline, Record Library, Knowledge Bundle and Context Map directly from the root, by folder or router. A Form line or a link into a deeper file cannot replace that link. In a plain Pipeline, link each process instruction from its home. For Record Library and Knowledge Bundle sub-levels, declare the parent's form in the parent router or write `Form: <form> per <unit>` in the child's own `CONTEXT.md`. Only these forms have sub-levels.

Every Record Library, Knowledge Bundle and Context Map router includes headings `What to load` and `Overview` (German `Was laden` and `Übersicht`, case-insensitive). See `impacts template level`. Link each extra root Markdown file directly or move it to its home. Standard root files are `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `CONTEXT.md`, `README.md`, `CONTRIBUTING.md`, `CHANGELOG.md` and `LICENSE.md`.

**Links.** Use inline relative Markdown links with a visible, nonempty label on one line, exact spelling and angle brackets around paths containing spaces. A picture, code example, comment or metadata field supplies no route. Paths and Markdown anchors must resolve inside the workspace. Only the root may point out, without checking the outside target. Checked surfaces include root and level routers and Core definition bodies outside dot or underscore folders. A root or level link to a folder needs a regular `CONTEXT.md` or `README.md` there, except for that level's own entries, declared levels with their own rules, code and Core paths. Git-ignored entries count as absent. Validation sees untracked files too, so check the committed copy before claiming portability.

A person can hold a folder pending migration by writing `Form: <folder>/ none: <reason>; decided by human:<id>` in the root. This is possible for `analysis/` and non-reserved names. An agent never supplies that decision. On each judged run the validator lists held folders and skips their contents. A link into a held folder fails at its source. Use the hold declaration itself to explain the gap. A hold takes precedence over a duplicate active declaration, which still fails validation. This limits discovery and projection. It grants no access protection.

Validation cannot classify entries by meaning. Split mixed forms by ownership. Review the unit, shared names, case boundaries and links from the reader's actual entry.

#### Router size and table contracts

The validator caps the root router, Knowledge Bundle routers, code routers (including each direct entry's router) and Core step files at 24,000 bytes. Keep routes short. Move detail to linked sibling files or, for steps, referenced foundations. Split a large Knowledge Bundle into declared, linked sub-levels. Repair imported trees in the source repository and [transport](../../capabilities.md#transport) the revision intact. This byte limit supplies no token measurement or proof of easy navigation.

Record Library and Context Map routers must link every entry. Neither has a size finding. For large record kinds, split by a fixed period such as opening year (`records/offers/2026/`). Preserve shape and unique names across periods and verify them in review. In one commit repoint every Subject link, including those in `cases/`, after the [reference check](../SKILL.md#restructure-mode). Keep stage changes in the record's `Stage:` line so they never move the record. Broken Subject links in case bodies can appear as `open` in the view without a validation finding.

For a table a tool writes, the router can declare this contract outside code.

`<!-- impacts:table-contract heading="<Heading>" columns="<Col1>, <Col2>" -->`

Both attribute orders work. Each matching section (case-insensitive) needs a first Markdown table with all named header columns and the same number of delimiter cells. Escape a pipe as `\|` in the header and declaration. Headings and tables in HTML comments do not count. The check covers root, levels, plain process homes and process folders, code routers and Core definition bodies. It skips record instance and case routers, and tables with no declaration.

#### Finding codes

A topology finding fails validation. The overview lists findings outside Core and each process page lists its own, including on refused pages. Core checks cases separately. An invalid workspace or inaccessible `cases/` can prevent case discovery. An unrelated folder or plan problem leaves judged cases and checked successor relationships intact.

| Code | Family | Reports |
|---|---|---|
| `topology.form_missing` | Structure | A top-level folder without its Form line |
| `topology.form_invalid` | Structure | A Form line that names no folder, a wrong form or a second line |
| `topology.shape` | Structure | An unreadable entry or router, a misplaced definition or invalid dependency plan, a loose file or a process folder without router in a process home, mixed Record Library shapes, a dated or undeclared Knowledge Bundle entry, a broken symlink entry |
| `topology.link_missing` | Navigation | A level, entry or root `.md` file that its router does not link, or a level that has no router to link its entries |
| `topology.link_broken` | Navigation | A relative link or `#anchor` in a router or a definition body that does not resolve, points to a path Git ignores, is absolute, leaves the workspace, differs from the on-disk spelling or contains spaces without angle brackets. Also covers links from active `type: pipeline` routers or steps into a Context Map |
| `topology.link_unindexed` | Navigation | A root or level router link to a folder outside its own entries, the Core folders, code homes and held folders, that has neither `CONTEXT.md` nor `README.md` (one Git ignores does not count) |
| `topology.router_sections` | Navigation | A Record Library, Knowledge Bundle or Context Map router without the `Overview` or `What to load` heading |
| `topology.router_size` | Navigation | A root, Knowledge Bundle, code or `step` router above 24,000 bytes; the message says how this form shrinks |
| `topology.table_contract` | Navigation | A declared table contract whose heading, table or named header column is missing, or a malformed contract comment |

## Work report before proposing a tree

In conversation, briefly state what repeats or happens once, the [unit](zuschnitt.md#process) for process work, the smallest populated home, why it fits and what can wait. For a split, identify who needs the separate part and what would be lost without it. No report file is needed.

## Composition

Combine forms at their own homes. An Umbrella routes several independent Pipelines. Where several Core processes coexist, the root's value-chain table links each `result` and entry `trigger`, its record kind, the event or prior end that opens it and each consumer of its end. Follow the [subject record](../../binding.md#record-writeback) for the individual case.

A coordination list can link several open decisions in a case to their holder, required inputs and consequence. Date it and replace each pending question with its [decision record](#data-kinds) link. A Core case's execution state comes from its `attempts`.

### Separation of Concerns

Group work by its result and the [boundary that needs its own check or authority](zuschnitt.md#step). Compare each consumer's meaning, inputs, checks, access and operating needs before sharing code or deployment. Sharing a tool alone establishes no common business contract.

For example, one job can render slides and a standalone PDF from shared claims. The PDF needs the explanation a speaker would supply. Specify format, editability and acceptance per recipient, recheck affected outputs when claims change and treat publishing as a [separate effect](../../binding.md#record-writeback).

## Native topology and boundaries

Route from the root `CONTEXT.md` through the relevant domain router to the fact and its source. The root owns orientation, working language and any protocol source and revision. Keep process instructions at their process home, implementations in their source or dependency, and earned [Capabilities](../../capabilities.md#when-to-extract) in `capabilities/<slug>/`.

<a id="data-kinds"></a>

Classify each datum from the holding business's perspective by what changes it and how to check it. Ask the numbered questions in order and take the first yes. A derived view or coordination list needs no additional fact home.

| Data kind | Holds | Changed by | Check | Home | Decided by | ICM form |
|---|---|---|---|---|---|---|
| Work | What work and review produce: a case's drafts, check reports and offer; observations and findings with their evidence | The step or review that writes it | Hashes, routes and gates in a Core case; outside one, source and evidence label beside each claim | [Analysis placement](#analysis-placement) for analysis; [Tooling stop](#tooling-stop) for ordinary work; [exact attempt paths](../../binding.md#process-tree-rules) for Core execution. Selected Core runs live in `cases/`; ordinary outputs stay with the case they serve | 1. Is it a selected Core case's run, or that case's work and review output? 9. Is it analysis, or other work and review output? | Pipeline run for a selected Core case; Context Map for analysis; none for ordinary work under [Tooling stop](#tooling-stop) |
| Foundations | How work is done: domain meaning, source mappings, rules, calculation rules with their decided parameters, document blanks, examples and style, standing preferences and pre-filters | Its responsible decision-maker, by decision, as a new revision; for a rule in a step body, that is a process revision | Authority and revision; each use names the revision it applied | The step body when only that step applies it and it fits as text; otherwise the existing domain/source home, with populated `foundations/` files only where needed. A Capability only implements a calculation; its rule stays here. Plain instructions stay at the job or process. A Core Definition uses only [typed `CONTEXT.md` files](../../binding.md#process-tree-rules) in `processes/` | 2. Does it define how work is done, including a process Definition? Definition is the named case that declares a process: its whole tree is bound by tree OID; other foundations are bound at use by revision | Pipeline for a process, Knowledge Bundle for shared foundations |
| Population | Rows of a bulk source nobody has decided about yet, keyed by their source, such as all public tenders | Source updates | Source scope and identity | Outside Git, described by `source:`; promotion to a subject record follows [Record writeback](../../binding.md#record-writeback) | 3. Is it a row of a bulk source that nobody has decided about yet? | none |
| Received source | A document or message an outside issuer issues as a whole: one version of a tender with its documents, a signed contract, a customer email | Never edited in place: a change arrives as a new version or a signed amendment beside the others; see [snapshot step 2](../../binding.md#snapshot-and-provenance) | Digest | The record home it belongs to, such as the customer's case file, or the source system | 4. Did an outside issuer issue it whole? | none |
| Commitment record | A named record: offer, order, project, mandate or staged evaluation charter; parties, agreed scope and version, guardrails, validity, acceptance or cancellation | Evidenced agreement or permitted change | Coverage and remaining obligations | `records/`, linked from its subjects | 5. Is it an offer, order, project, mandate or staged evaluation charter? | Record Library |
| Subject record | Continuing business data about one domain object: a reference project, a staff qualification profile, insurance, capacity | Its maintainer, a case through permitted [writeback](../../binding.md#record-writeback), or a declared job outside a Core case, on an evidenced event or correction, such as a decision about that object by the party it concerns | Evidence, [source state and validity time](../../ontology.md#domain-addresses-and-relationships), [retention and deletion](../../binding.md#retention-and-deletion); a value a rule computed names the rule revision and source versions it applied | [System of record](datenumgang.md#source-descriptions), or maintained `records/` only for a confirmed storage gap; private or sensitive subjects stay outside Git under [retention and deletion](../../binding.md#retention-and-deletion); use the [record shape](../templates/subject-record.md) ([German](../templates/de/subject-record.md)) and [stage/writeback rule](../../binding.md#record-writeback); cases bind excerpts | 6. Is it continuing data about one domain object that somebody has decided to keep? A population row qualifies at the first decision about it alone ([promotion rule](../../binding.md#record-writeback)). | Record Library |
| Decision record | One holder's readable decision over named subjects and revisions, with ID, date and source evidence | Fixed once decided; corrections supersede it | Authority, coverage and evidence | `records/`; each covered subject's record cites this one record | 7. Is it an independently identified decision over named subjects? | Record Library |
| Run record | Dated product of a tool or agent run outside any Core case, including a preselection or paired evaluation round | Fixed once written | Inputs as references with `sha256`, actual run, complete denominator and output | Own record kind in a Record Library, one entry per round; for actual comparisons, records the incumbent baseline, selection-relevant candidate revisions (including rejected variants), total spend and relevant failures, while routine single-path runs omit comparison fields | 8. Is it the dated product of a tool or agent run outside any Core case? | Record Library |

- One file or case folder can hold several kinds. Preserve each item's check and follow the [form](#folder-structure-by-form) for levels. A bound copy or export keeps its kind and identifies its source revision.
- Keep reusable facts from a received source in a record citing that source, with their validity. Its terms supply values, never permission to change the instruction. A prescribed blank or style stays bound to its source. A case-only extract is [work](../../binding.md#snapshot-and-provenance).
- A case preference stays in that case. Standing preferences and decided targets are foundations. Measured values are work until written back.
- A business's work stays work when another case of that business [binds it](../../binding.md#source-inputs-for-core-processes). Recheck [validity and source state](../../ontology.md#domain-addresses-and-relationships) for the new use. Write continuing state back to its record under the applicable permission.
- [Retention and deletion](../../binding.md#retention-and-deletion) covers personal data of every kind.

### Capture filter for unstructured communication

Leave unrelated mail, chats and calls in their channel. Preserve the relevant source and evidence status for a fact, restriction or question. Record an actual decision once with its ID, holder, date, scope, revision and evidence. Link affected subjects by permitted [writeback](../../binding.md#record-writeback). Keep an outside document issued whole as a Received source and bind the needed excerpts.

<a id="process-and-project-variance"></a>
### Process, project and trajectory variance

A project is a commitment. Its [record](#data-kinds) carries changing scope, decisions, questions and acceptance or cancellation across cases. If the result emerges during delivery, keep the evolving [service blueprint](../../impacts-method.md#service-blueprint) there and describe each known repeatable contribution immediately. For open-ended metric optimization or staged learning charters — and for the boundary between within-case adaptation and owner-decided rule revisions — follow [Emerging projects](../../impacts-method.md#emerging-projects) and [Data kinds](#data-kinds) rather than inventing another project type. A stable result can use one Pipeline even when the case values vary.

A standing mandate records parties, scope, validity, termination and remaining coverage. Each call-off can open its own case or period. Record acceptance or cancellation at the commitment. For Core, use the [cut rules](zuschnitt.md#process). Each case keeps its own execution state, binds one definition revision and explicitly [acquires predecessor outputs](../../binding.md#source-inputs-for-core-processes) when needed.

<a id="analysis-placement"></a>

**Analysis placement.** Keep observations, proposed changes and review evidence where they arose. Use a Context Map when people need to navigate across them. `analysis/` is one such home. A structured capture of existing work can use [as-is-process.md](../templates/as-is-process.md) ([German](../templates/de/as-is-process.md)). Mark a proposed removal as `removed` in that evidence and link the rule owner's decision separately; `removed` itself grants no permission. An analysis is evidence, never a rule to execute.

Draft the instruction directly at its chosen home. For selected Core contracts, author under `processes/<slug>/` and follow [setup review](../../impacts-method.md#maintain-agent-instructions). Neither moving a candidate through a Context Map nor collecting all case inputs is a prerequisite. [Clearance](../../templates/workspace.md#tree-clearance-and-imports) governs real work. A draft, move, commit or validation alone establishes no clearance.

**Links and scope.** Route to one authoritative claim. For independent citations and reuse, use [domain addresses and relationships](../../ontology.md#domain-addresses-and-relationships) and [table keys](datenumgang.md#tables-and-relationships). Link a relationship where maintained. [Use](../../ontology.md#use) distinguishes navigation, data dependencies and execution. Root order does not control execution.

- Cite another repository with `<repo>:<path>` and the applicable revision. Only the root records the protocol checkout path and revision. Other files cite `02_protocol/<path>#<anchor>` as code spans.
- Start instances sharing a lifecycle in one file or table. Separate those with independent queries, changes, evidence or relationships. Keep local types simple until a real query needs more.
- Link every `reported` handover claim to the preserved artifact. Mark reconstructed work `hypothesis` and unknowns `open`. Keep internal material out of customer answers.
- State an empty collection in its router until entries exist. This can complete navigation. A claim of business absence needs its own evidence.

### Capability orientation

Where a workspace uses Capabilities from a domain repository or another domain home, its root `CONTEXT.md` links the early responsible router. That router identifies their supported local uses and directly links the existing source/adoption, setup and domain-contract homes needed for those uses. Use existing bindings to distinguish locally adopted revisions, historical use and candidates. Keep domain payload at its authoritative home.

Select the needed branch under [local context selection](../../impacts-method.md#load-context-locally-first). When that use combines domain meanings or relationships, apply [scoped harmonization](../../ontology.md#domain-addresses-and-relationships). The selected process explains the Capability's contribution to its `result`; the step binds its operation under the [Capability call contract](../../capabilities.md#capability-call).

Orientation is complete when the selected path from the actually loaded repository instructions or declared entry resolves the local use, applicable source/revision, required domain meanings and operation/check contract, or retains a specific gap and its dependent-use restriction. Before adopting a changed route, exercise a supported use, a missing or incompatible source, and a nearby task that does not need that Capability. Record the actual read path and result. Finding the contract establishes navigation; execution and domain-use checks follow [enforcement and completion](../../ontology.md#enforcement-and-completion).

## Tooling stop

Plain work needs only readable instructions, sources and a place to resume. Check the saved result, its limits and continuation directly. A [Core definition](../../impacts-method.md#construct) earns its place for a specific check or binding when the next permitted job can be declared through `inputs`, `outputs`, `check` and `routes`. A single case can warrant it. Recurrence alone cannot. A [human gate](zuschnitt.md#step) reserves a decision.

Choose only what the claim needs.

- For history or repository changes, establish the repository and comparison revisions. For a new Core workspace use `impacts init PATH --language en|de`. For an existing folder preserve the files and follow [Restructure mode](../SKILL.md#restructure-mode).
- For structure, use `impacts validate <path> --json` at the intended revision. For bytes use `impacts hash`. These need Python. A standalone definition check and hashing can run without Git. A Core case needs the workspace Git root, committed definition and bound attempt surfaces.
- Core follows one sequential `attempts` list. A configured harness owns scheduling, isolation, messaging, deployment, actual reads, actions and checks. Record the setup reference at the root and verify the needed operations, handoffs and human boundaries before real use.
- A [required check](zuschnitt.md#required-checks-and-review) that cannot run is missing. Keep its diagnostic distinct from an observed failure. Report the result, effect on use and next action at the affected home. Continue independent permitted work. Passing establishes only the [checked condition](../../ontology.md#enforcement-and-completion).
- Add a derived graph only when real questions repeatedly require full scans after repairing local links and reverse routes. Compare total burden under [Minimize](../../impacts-method.md#minimize) and keep the view reproducible and removable. Navigation needs no graph or calculation service.

## Knowledge Walk

From the declared entry, ask a fresh reader about an instance's identity and boundary, a relationship, or a decisive claim's evidence. Exercise each relevant question independently. Follow the needed links only, stopping at the answer or an explicit gap. No external search, discovery scan, generated index, execution or prior conversation supplies missing context.

Check the required points and limits under [Use](../../ontology.md#use). Name the opened paths, identities, applicable revisions, relationship direction and evidence. For reverse questions, report the coverage of the declared route or linked view and its source state. An omitted condition fails the walk. Repair an inaccessible fact at its link or home. Ask for genuinely missing evidence.

Record wrong turns and unnecessary reads. Target root plus at most 2 further routers (3 with period sub-levels) and <= 8,000 tokens of workspace payload, from which the 24,000-byte single-router ceiling is derived. Report bytes or words when a payload tokenizer is unavailable. Separate workspace content from model, tool and harness overhead. Claim savings only after a [matched comparison](../../impacts-method.md#test).
