# Data handling in a step

Owns: source descriptions, tables and relationships, data objects and facets, the data path, access routes with the four [access findings](#access-routes), writing data needs into the step, feeding back, checks before calculating, the worked delivery-time example and data-handling limits. Reader: author; harness for access and evidence guidance. Does not own: binding source requirements and provenance, see [Binding and execution](../../binding.md).

This reference gives authors the rules for describing business data and gives the [harness](../../ontology.md#protocol-vocabulary) the access and evidence guidance for using it in a step. Source descriptions, tables and relationships, access routes and calculation checks have their home here. Binding, provenance, handoff and writeback have their home in [Binding and execution](../../binding.md). Attempt paths, [source requirements](../../binding.md#source-inputs-for-core-processes), digests, `check` and byte-identical routed handoff apply to selected Core cases. Ordinary work records the applicable selection, source state, checks and continuation at its existing case home without mandatory Core stages or fields.

Three homes stay separate throughout:

| Home | Owns | Does not own |
|---|---|---|
| Domain home | Meaning, keys, units, source mappings, system of record per attribute, responsibility | Values of a case, credentials, a Core case |
| Step | Selection for this job: which identity, purpose, time, fields, reader, effect and check | Reusable meaning; a second copy of the source mapping |
| Harness | Access, credentials, execution of the bound operation, actual evidence | Meaning |

A step references the domain home by link and anchor instead of maintaining its own mapping. In a selected Core attempt, also bind the needed description or sufficient excerpt under [snapshot and provenance](../../binding.md#snapshot-and-provenance). That preserved input is evidence of the cited revision, not a second maintained authority. Ten steps on one customer table then share one description while their cases preserve the definitions actually used.

## Business data at a glance

Four separate questions locate any value in a workspace:

| Question | Home | Example |
|---|---|---|
| Where does the fact come from? | [System of record](#source-descriptions) (German: *führendes System*) | ERP, stock per item |
| Where do meaning and rule live? | `foundations/` (one domain home) | `metric:estimated-delivery-time`, `derivation:offer-delivery-time` |
| Where does the calculation run? | Placement chosen by the workspace under [Augment](../../impacts-method.md#augment) | Computed field in the ERP, versioned code/Capability, or checked table |
| What does the workspace keep? | Bounded excerpt with provenance under [Snapshot and provenance](../../binding.md#snapshot-and-provenance) | `cases/<case>/_sources/material-stock.csv` + `*-provenance.md` |

No data department is required: what is often called data management lives in [source descriptions](#source-descriptions), the system of record, keys and [retention classes](../../binding.md#retention-and-deletion); business intelligence lives in `metric:` and `derivation:` definitions with [checks before calculating](#checks-before-calculating); data science lives in comparisons, segments and projections checked under the same rules. Unstructured emails, chats and call notes pass the [capture filter](formwahl.md#capture-filter-for-unstructured-communication) so workspaces keep backward-derived facts, dated `Decision record`s and binding `Received source`s rather than raw dumps. Across everyday work activities, deterministic systems or code calculate and run formal checks; an agent analyzes, summarizes, drafts, enriches and communicates with provenance; a human decides at declared gates while the agent prepares options; coordination is first reduced under [Minimize](../../impacts-method.md#minimize).

## Source descriptions

Describe needed sources at existing domain/source homes, including ordinary files without a Core process or live connection.

A **system of record** (German: *führendes System*) is the system that is authoritative for a given data element in a stated scope and effective period. For each relevant attribute/domain and effective period, identify its system of record, the responsible decision-maker for meaning and allowed changes, and the duties of its maintainer and data provider. One person may perform several duties; unknown owners stay `open`. Within existing descriptions and without new types, distinguish the role of business data (reference data such as code lists, master data that transactions refer to, transaction or event rows) from its origin: captured at the source, copied as an export or replica, derived by a rule, or set by a decision. Bounded observations and derived KPI values remain distinct from both. A transaction row does not by itself prove the real event. For data-derived metric inputs, trace reports and exports to the collection/fields that capture the relevant event or attribute; constants, decided parameters and case observations retain their own rule, authority or evidence origin.

Use [Tables and relationships](#tables-and-relationships) and [ontology inference](../../ontology.md#meaning-and-valid-inference) to describe units, row meaning/grain, selection/validity time, identity and namespace, relationships and source-field semantics needed for the intended result. Document sources need the same relevant distinctions without becoming tables.

Record the known source form: file, export, report, manual input or API. The form establishes neither origin nor access route. Retain provenance and, for documentation actually read, its URL/path, version/date and read date; describe possible endpoints, schemas, authentication and access conditions only when known. Retrieve locally first; discover sources for explicit gaps. Unknown details remain questions, not fabricated interfaces.

An interface being publicly documented does not by itself establish customer-data access, current values, factual authority or permission for the intended use; retain applicable access/use terms when known. Source descriptions require no API probe, credentials or live integration. Reuse existing valid source/identity mappings and their fact/domain homes; clarify only mappings missing or conflicting for the intended use. Source equivalence or selection among competing masters needs evidence of their applicable scope/mapping. Preserve unresolved choices with their responsible decision-maker and unknown ownership at their homes, restricting only dependent uses. If a referenced record is deleted in its system of record, its value stays `open` and is never replaced by a default. If a source ID changes, record the transition with its validity period in the existing key mapping.

## Tables and relationships

For needed tables, the domain description names row meaning, unique key, source/access and required relationships: source columns, target collection, target key and business meaning. Composite keys include every decision-relevant component, such as tenant or contract version. File path, business identity and source revision differ. A source row number or physical position locates a row; only a maintained source definition can establish it as business identity. Existing schemas retain their home; local structured metadata supplies only missing meaning. Document-based facts have the same meaning/evidence obligations without requiring a table.

A document link reaches this description; actual rows join through keys, not similar names or shared folders. Automated processing executes needed type, uniqueness, reference and multiplicity checks. A matching foreign key alone establishes neither validity nor authority. No match requires sufficient coverage before claiming absence; multiple valid matches must not collapse to the first.

Selection names starting identity, purpose, time and required relationships/fields. The configured reader supplies the bounded excerpt with reproducible selection and provenance. Reuse source/relationship rules across calls. Metadata requires a reader and checker. Core implements neither table joins nor a general domain schema; see the [linked-data read path](datenbezug.md#the-question-determines-the-read-path) and [offer/agreement evidence path](datenbezug.md#from-catalog-through-pipeline-to-a-filled-offer).

## Data objects

The objects, facets and route names below are optional capture guidance. Use only distinctions needed for the question. These are capture roles, not Core types, required fields, parser labels or a closed taxonomy. A domain may rename them at its own home. The [data kind](formwahl.md#data-kinds) classifies each datum once, as judged by the business that holds it. Distinguish the definition, stored representation and case occurrence where their identity, meaning or evidence differs.

| Object | What it is | Address, if independently cited | Typical confusion |
|---|---|---|---|
| Business object | Class of things the business keeps data about: customer, item, order, offer | none | The table that stores part of it |
| Attribute | Property of a business object; refers to a value domain | none | The field that carries it; two fields can carry one attribute |
| Value domain | Allowed values with meaning, type and unit: a code list or a rule | none | The code list and its maintained content (reference data) |
| Event | Occurrence in the world with a time that produces data: offer sent | none | The stored row about it: “offer created” is not “offer sent” |
| System | Software system or channel that keeps or supplies data: ERP, CRM, shared mailbox, recurring manual input | `source:` | The table inside it |
| Data collection | Named set of rows with one structure: table, report, export, file or hand list | `source:` | A report or export taken as the system of record |
| Field | Physical carrier of an attribute in a data collection | part of a source description | Entry date taken as event date |
| Key mapping | Evidenced link between keys of two systems or collections, with multiplicity and match rate | scoped mapping home | Equal names or numbers taken as the same identity |
| Lineage edge | Directed link: B derives from A, as designed flow or as actual execution | none | The derivation rule: lineage says from where, the rule says how |
| Measure | Quantity that enters an aggregation, at the grain of an event or object | input variable of a rule | The metric; a price never aggregated is an attribute |
| Derivation rule | Rule that derives, filters, aggregates, converts or checks | `derivation:` | Its implementation (workbook, SQL) or one execution |
| Metric | Meaning of a quantity: what is counted, unit, population, grain, time basis | `metric:` | Its value, target or threshold |
| Hierarchy | Ordered roll-up levels over attributes of a business object; several per object, each with validity | none | The is-a hierarchy of terms |

A concrete value or source state stays at the home its [data kind](formwahl.md#data-kinds) names; a Core case keeps its existing contract. An `observation:` identifies a scoped claim, not the value itself. Composite terms combine these distinctions:

| Term | Composed of |
|---|---|
| Data model | Business objects, attributes, keys and relationships; physically, data collections and fields |
| Master data management | System of record per attribute, key mappings, duplicates and responsibility |
| Golden record | A record derived from several systems by a key mapping and a rule; a hub that maintains it is a system |
| KPI | A metric with a target and a steering purpose; the role sits in the result contract |
| Data quality | Results of checking rules against an explicit requirement |
| Data contract or interface | Agreement about exchanged collections/fields, meaning, grain, keys, time, quality and responsibility; a derivation relationship is stated separately |
| Lineage | Lineage edges from a metric back to fields |

Each facet answers a separate question about a scoped definition or claim. Apply it where relevant; a mixed collection may contain several origins or value kinds. Distinguish those parts when the intended use depends on the difference. An event and a metric over it retain their own meanings:

| Facet | Question | Values |
|---|---|---|
| Level | Definition or occurrence? | definition · occurrence (value, stored row, state, execution) |
| Data role | Which function in the business? | reference data · master data · transaction data |
| Origin | How did it arise? | captured · copied (export, replica) · derived · set by decision |
| Time character | How does it relate to time? | point (event) · cut-off (stock) · period (flow) · timeless (value domain only) |
| Value kind | Which claim does a value make? | actual · plan (planned data value) · forecast · target · threshold · comparison · assumption |
| Aggregation | May it be summed? | additive · semi-additive (not across a named dimension, usually time) · non-additive |
| Evidence | How established? | [evidence labels](../../ontology.md#evidence-and-obligations) per claim |

Record these details at the object's domain home where they apply: grain and complete key (including tenant and version); which [clock](../../ontology.md#domain-addresses-and-relationships) counts; population and filters; unit and conversion; location as system › collection › field; responsibility; system of record with valid-from date; validity of master data at event time.

## The data path through one step

Each station names the question, the existing contract slot that answers it and the evidence it leaves. The stations follow data through the [step areas](../../impacts-method.md#step-areas); they are not a second way to cut a step: Define to Check input fall under Inputs (permission for a route's effect stays under Authority), Process under Processing, Check result under Check, Hand off and Write back under Outputs and effects.

| Station | Question | Contract slot | Evidence left | Typical failure |
|---|---|---|---|---|
| Define | What does the input mean? | [Use](../../ontology.md#use) for an existing definition; [Author or change](../../ontology.md#author-or-change) for missing meaning | Definition with address and revision; needed meaning bound in a selected Core attempt | Live link treated as a bound definition |
| Locate | Which object in which system holds it, and which system is the system of record? | [Source descriptions](#source-descriptions) | Source description with form, system of record, responsibility | Export or report named as the source |
| Reach | By which route can a reader get it, and may that route write? | Source description and tool line; [access routes](#access-routes) when reader, effect or permission is unresolved | The four separate access findings | Tool listed, therefore treated as usable |
| Bind | Which bounded excerpt does this attempt use? | [Source requirement](../../binding.md#source-inputs-for-core-processes) and `*-provenance.md` | Input bytes, provenance, digest | New live read used as an input during the same attempt |
| Check input | Is the excerpt usable for this job? | `Required control` in the source requirement | Executed input checks | Missing values counted as zero |
| Process | Which transformation serves this job, by whom and under which rule? | Processing body: selection, extraction, join, conversion, calculation or interpretation; placement and executor under [Augment](../../impacts-method.md#augment); [calculation checks](#checks-before-calculating) when the job calculates | Input and rule revision, parameters, result, checks and any used model configuration | Interpretation claimed as a checked calculation |
| Check result | Is the result correct for its use? | `check` | Executed checks and their check results | Query that runs taken as correct |
| Hand off | What does the successor need first? | Handoff mapping and successor's first action under the [forward check](../../impacts-method.md#reverse-engineer-a-product-or-service) | Byte-identical handoff with provenance | Verdict without the affected content |
| Write back | Does the result change a continuing record? | [Record writeback](../../binding.md#record-writeback) | Target, version, confirmation | Draft or request taken as written |

Inspect extracted values against their source before a dependent calculation. Interpretation and nondeterministic extraction do not establish source truth or deterministic reproducibility.

## Access routes

Source form says what a collection is; the access route says how a reader reaches it. Record both, and record the effect separately.

| Route | Reader reaches the data by | Effect | Record at the source home | Record in provenance | Typical failure |
|---|---|---|---|---|---|
| Versioned file | Path at a repository revision | read | Path, owner | Revision, path, digest | Working copy read instead of the bound revision |
| Shared or mutable file | Path on a drive or share | read; write possible | Path, owner, update rhythm | Read time, digest, selection | Later edits silently included |
| Export | File produced by a person or job from a system | read | Producing system, table, filters | Export time, producer, table, filters | Export treated as the system |
| Report | Saved view with its own filters and formulas | read | Underlying table, report filters | Report version, run time | Report filters inherited unseen |
| Manual input | A named person supplies values | read | Recurring channel, if maintained | Person, date, question, confirmation | One answer treated as a maintained source |
| API | Documented endpoint | read or write | Endpoint family, version, auth conditions | Endpoint, parameters, response, read time | Documentation taken as access |
| CLI | Command against a system or file | read or write | Command family, version | Command, version, arguments, output, read time | Write-capable command used without a declared effect |
| MCP server | Tool exposed by a configured server | read or write | Server identity and version, tool names | Server and tool, arguments, response, read time | Listed tool taken as permission |

The four findings stay separate, each with its own evidence:

| Finding | Established by | Does not establish |
|---|---|---|
| Documented | Reading the interface or export description | Access, values, permission |
| Access verified | One actual read with the configured reader | Completeness or freshness |
| Data acquired | Acquired bytes with acquisition evidence at the existing case home; selected Core cases bind bytes under [Snapshot and provenance](../../binding.md#snapshot-and-provenance) | Authority or permission for this use |
| Use permitted | The applicable authority for this purpose, such as a processing agreement or owner decision | Correctness of values |

The step names route kind and operation in its tool line; credentials stay with the harness. The job declares the effect and establishes its required authority and checks. A missing finding blocks only the use that depends on it: without verified live-system access, an already acquired mutable export with provenance can still support one recalculation within its stated scope if use for that purpose is permitted.

## Writing it in the step

The processing body names route, operation, timing and effect. Synthetic step fixture:

```markdown
### Source requirement

- Source input: `cases/<case>/_sources/material-stock.csv` (with `material-stock-provenance.md`)
- Data kind: `Subject record`
- Source identity: `Read-only ERP material stock`
- Origin: `ERP, material stock` ([source description](foundations/delivery-time.md#source-erp-material-stock): stock per item and warehouse only; excludes prices)
- Source state: `business state 2026-09-16 06:00`
- Required control: `Keys unique; missing stock counted; no fallback values for this job`

### Source requirement

- Source input: `cases/<case>/_sources/capacity.csv` (with `capacity-provenance.md`)
- Data kind: `Subject record`
- Source identity: `Read-only production planning`
- Origin: `Production planning, free capacity` ([source description](foundations/delivery-time.md#source-production-planning): six weeks from cut-off date)
- Source state: `planning state 2026-09-16 06:00`
- Required control: `Weeks and units complete; missing capacity stays open`

## Processing

3. Acquisition before opening this attempt: read ERP via CLI `erp-read` 4.2,
   operation `stock --items <ids> --as-of <date>`, read-only. Read production
   planning via MCP server `planning` 1.3, tool `read_capacity`, read-only.
   Materialize responses; record arguments, source state, read time and actual
   control in the two declared provenance files before binding the inputs. On
   missing access do not open this attempt; record the specific blocker and
   permitted acquisition/continuation. Processing uses the bound inputs with no
   fallback values and no modification to their provenance bytes.
```

The `*-provenance.md` file follows the [stable-source provenance template](../../binding.md#provenance-file-example): source state, acquisition time, selection, reader, digest, and required versus actual control each keep their own field.

## Feeding back

Four ways a result leaves a step. Only the first changes a continuing business record.

| Way | When | How | Evidence |
|---|---|---|---|
| Permitted record writeback | After its required checks and any required gate are satisfied | Apply [Record writeback](../../binding.md#record-writeback): target, scope, authority, freshness, conflict and confirmation | Target, version, confirmed or unconfirmed |
| Handoff to a successor | On the declared route | Byte-identical output into the successor's input with provenance | Handoff mapping, digest |
| Visible output | With the attempt | Ordinary output file; a report or draft stays a case result | Output file and checks |
| Change of meaning | When a definition or mapping must change | [Author or change](../../ontology.md#author-or-change) at the domain home | New definition revision |

## Checks before calculating

Select checks required by the calculation's grain, rule and intended use; these are examples, not a universal list. Keep any missing premise and its dependent-use restriction explicit. When a provider such as the system of record, a calculation service or a Capability delivers a derived item, the applicable rows below are premises its provider must evidence; the consuming step checks that evidence for fit to its use and keeps an unevidenced premise `open`. For a KPI, check definition, filters and [source state and validity time](../../ontology.md#domain-addresses-and-relationships). Apply [claim-scoped verification](../../binding.md#visible-output-and-handoff) to distinguish the recorded value from the correctness of its derivation.

| Object | Check |
|---|---|
| Metric | Check unit, aggregation and population. For a derivation claim, recalculate the relevant period from pinned inputs and explain any difference. If the rule cannot be reproduced, keep that claim `open`. |
| Derivation rule | Inputs, constants, parameters and assumptions have declared meaning and source or authority. For a combined ratio, calculate from the combined numerator and denominator; a mean of individual ratios is a different metric. Apply medians or other aggregations only under their stated definition |
| Measure | Identify the relevant event, stock/state, period or derived quantity and its source fields or rule. Count missing values and distinguish them from zero; any imputation requires an explicit applicable rule and retained evidence |
| Event | Compare event, validity and entry clocks where the calculation depends on them; test the declared ordering with its time-zone and correction rules |
| Field | Fill rate in the period is measured; type and unit are uniform |
| Data collection | Check the complete key against the declared row grain; count duplicates and required-period gaps. Trace report filters/formulas and export source/state; where needed, reconcile with the underlying data |
| Key mapping | Declare multiplicity and show unmatched and multiple matches; match commercial participant role and state across joined keys and ratio populations ([Commercial relationships](../../ontology.md#commercial-relationships)), keeping only an unresolved ambiguous ratio `open` while accepting an explicit definition in context. Before aggregation, check whether the join repeats a measure; aggregate the contributing side to the needed grain or apply an explicitly sanctioned allocation. A legitimate one-to-many relationship remains one-to-many, not a first-match lookup |
| Chain | A result's support is limited by each needed input and rule premise; retain their separate evidence and scope instead of inventing a combined confidence score |
| Comparison across cases or periods | Same definition and population on both sides, including cases that left; counts shown beside ratios/deltas; equal post-entry outcome maturity at the [validity/source-state time](../../ontology.md#domain-addresses-and-relationships) before claiming an effect (an immature interim read states open count and age and keeps affected tail quantiles `open`); composition and measurement-capture shifts checked before a difference is read as change ([Pre-post](../../impacts-method.md#pre-post-measurement)) |
| Segment, cluster or outlier | Enough cases per group; group assignment as of the event time; the number of groups scanned stated; before replacing values with a summary (`mean`, `median`, `max` or cluster label), verify that no threshold breach or tail difference changes the decision (for example `[10, 10]` and `[9, 11]` share count and mean `10`, while `[9, 11]` breaches `<= 10`) |
| Projection | History over several cycles under one definition; no input from after the [validity/source-state time](../../ontology.md#domain-addresses-and-relationships); fit and sensitivity under [Scenario use](../../impacts-method.md#scenario-use); an expectation carries its range and base rate over a stated horizon. When the result steers who is acted on, later outcomes reflect that steering; retain who was acted on and why, so that [Test](../../impacts-method.md#test) can separate that effect |

## Worked example: estimated delivery time

Synthetic design continuation of the [ontology relationship example](../../ontology.md#example-derivation-offer-delivery-time). The proposed job `estimate-delivery-time` would apply `derivation:offer-delivery-time` for one offer request and hand the estimate to offer preparation in the [offer pipeline](datenbezug.md#reusable-offer-pipeline). The parent example reports revision 3 but supplies no adoption decision; rule sanction, actual access and purpose-specific use permission remain `open` and block the dependent calculation and use. The table describes required preparation and intended processing, not completed stations.

| Station | In this step |
|---|---|
| Define | Resolve `metric:estimated-delivery-time` and the proposed rule revision at `foundations/delivery-time.md`; establish its sanction before dependent calculation and bind the required definitions as inputs |
| Locate | Intended mappings: `source:erp-material-stock` for stock per item and warehouse; `source:production-planning` for free capacity per week. Confirm their system-of-record scope with the responsible source owner |
| Reach | Proposed ERP CLI and planning MCP readers, both read-only. Verify documentation, configured access and permission for this purpose; none is established by this example |
| Bind | Stock excerpt (`_sources/material-stock.csv`) for the requested items at source state 06:00 and capacity (`_sources/capacity.csv`) for six weeks, each with `*-provenance.md` |
| Check input | Keys unique; missing stock counted; capacity weeks complete |
| Process | Code applies the rule; the agent only writes the explanation text |
| Check result | Estimate recalculated from bound inputs; the rule's assumptions listed |
| Hand off | To `prepare`: first action, place the estimate on the offer positions; needed content, estimate in calendar days, rule revision, inputs' source state and stated limits |
| Write back | None in this step. The offer system is the system of record for the offer revision; the estimate reaches it only through the separately permitted writeback after offer approval |

Illustrative three-step view of the same delivery-time flow (example only, not a second table to maintain; actual bindings stay on each step, and the table above zooms into step 2):

| Step | Input and origin | Rule | Where it runs and who acts | Check |
|---|---|---|---|---|
| `read-data` | ERP (stock per item, 06:00) and planning (free capacity, 6 weeks), each from its system of record | Each system's own stock and capacity fields | Read-only readers capture `cases/<case>/_sources/{material-stock,capacity}.csv` with `*-provenance.md` | Readers check unique keys, missing stock and complete weeks |
| `estimate-delivery-time` | Both bound excerpts from `_sources/` | `derivation:offer-delivery-time` | Deterministic code (Capability) in this workspace; agent only writes the explanation and limits | Code recalculates from bound inputs; reviewer checks stated limits |
| `prepare` | Handed-off delivery estimate (calendar days + limits) | None (carry value unchanged) | Agent drafts the offer text; does not recalculate | Offer check confirms stated days equal the handed-off input |

The example records no executed read, check, approval or writeback.

## Limits

This reference adds no Core field, schema, parser label or command. Naming a route proves no access; a filled table proves no availability. Transport, credentials, isolation and execution remain with the harness.
