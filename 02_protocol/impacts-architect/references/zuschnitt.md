# Process decomposition: from observed work to result, process and step

Owns: the `result` test, the cut into `process` and `step`, when a gate, wait, loop or check is declared, executor choice at the automation boundary, and folder naming. Reader: author. Does not own: what happens when a declared element runs, see [Execution](../../binding.md#execution).

Read this at the work report and [Identify](../../impacts-method.md#identify) for the unit, and at [Perfect](../../impacts-method.md#perfect) and [Augment](../../impacts-method.md#augment) for the cut. Each rule names its boundary test. Core fields, trees and attempt contracts apply when selected under [Tooling stop](formwahl.md#tooling-stop); source and evidence requirements apply to every form.

## Result

The valued state leaving the process. Test: an identified recipient can accept or use it under observable conditions. `summary` names the state, `metric` its readable result-metric statement and `acceptance` the conditions or thresholds under which it counts as reached. Link `metric` to an independently maintained domain metric (`metric:<slug>`) when one is cited, reused or changed; observed values remain case evidence. A metric without an established process remains domain knowledge and does not earn a process.

## Process

The complete path from `entry_ref` to the `result`. Each terminal state gets its own `end:<slug>`, including negative ends: `end:declined`, `end:out-of-scope`, `end:cancelled`. A path that can only end well is incomplete.

A process defines one kind of `result`; each case owes one instance of it, from the `trigger` of its entry step to a terminal state an outsider could check, such as accepted, refused, cancelled, killed, or an owed condition met or missed by its deadline. A case achieves the `result` when its output fulfills the acceptance and completion conditions, whether an internal or external party accepts it. Where `result.achieved` is declared, it lists the ends that achieve the `result`; every other end is negative. A later claim against a fulfilled obligation, such as a defect notice, is the `trigger` of another case; rule 3 decides whether its remedy needs another process.

**Repeating unit.** Before drawing a tree, state the unit in one line: subject, who owes whom, the event from which it is owed (its [trigger](../../binding.md#decision-results-and-triggers): a qualifying outside business event or obligation-opening date — never a mere schedule or mechanical runtime wake-up such as a click, timer, poll or webhook, where an empty poll opens no obligation while a period close can) and every end, negative ones included. Example: `one parcel | carrier to shipper | accepted shipping order | delivered with proof, returned, declared lost`; one order of three parcels opens three. A unit that runs once is stated the same way. Rules 1 and 2 decide where one instance stops and the next begins. When the counterpart works in its own workspace, each side states its own unit; the other side's acts arrive as received sources at the subject record.

The unit's instances are what the method works on: [Identify](../../impacts-method.md#identify) observes and counts them; [Minimize](../../impacts-method.md#minimize) judges each activity against one instance's `result` and tests whether a batch is owed; [Perfect](../../impacts-method.md#perfect) routes every instance to an end; [Augment](../../impacts-method.md#augment) sizes context and executor by how often instances recur. The subject is a [business object](datenumgang.md#data-objects) whose record kind declares its identity rule once ([writeback](../../binding.md#record-writeback)); that key joins `trigger` sources, cases and the objects an instance touches.

Synthetic contrasts:

| Work | Unit | Not the unit |
|---|---|---|
| Parcel carrier | One parcel, from accepted order to delivered, returned or lost | The delivery tour, when each parcel is owed on its own: a batch formed for capacity (rule 2). A tour hired whole is the subject |
| Month-end close | One month of one entity, from month end to sign-off or cancellation | A booking: within the close none is owed on its own |
| Recruiting, employer | One application, from receipt to reply; one vacancy, from approved requisition to signed contract or closed unfilled | The shortlist: work or a decision record inside the vacancy. An agency commissioned to deliver it owes it as its unit (rule 1) |
| Support contract | One incident, from report to fix, refusal or withdrawal; one month, from month end to its service-level statement | The contract: a [standing agreement](formwahl.md#data-kinds) with no execution state |

1. **New result.** Open another case when further work owes a `result` beyond the scope the current case owes; it belongs to another process only when the existing result contract cannot represent it (rule 3). Exercising an option or amending the same obligation before its end stays in the current case; after that end it opens another case. Waiting for the reply to this obligation stays inside; the reply that discharges it is its end, even when it is also the `trigger` of the next case. A separately commissioned assessment or decision with its own `result` and completion conditions requires a separate case; rule 3 decides whether the existing process can represent it. A choice required within the current obligation stays in its job or gate. Where an outside party's decision creates a new obligation with its own acceptance, such as an award that creates an order, the current case ends at that decision and its end is the next `trigger`. Override rights decide authority, not the cut.
2. **Instance.** Before cutting, name what one case is owed for, to whom and from which commitment. The subject is the domain object a case's `result` is owed for. One case per subject that reaches its own terminal state. A period, round or batch is the subject only when the `result` is owed and accepted for it as a whole; a batch formed only for capacity, such as a tour of parcels each owed on its own, is not.
3. **Definition.** Another definition is needed when the existing result and control contract cannot represent the required work. Supported input-bound scope, acceptance parameters and routes are configuration; identical end labels alone do not establish equivalent contracts.
4. **Never alone.** A change of actor, tool, executor, document type, object count, recipient or duration does not cut.
5. **Tie.** Keep work together unless separating removes evidenced coordination, recovery or duplicate-definition work.

Ask three questions when cutting, and recheck them before lifting a repository's protocol pin wherever a trigger, recipient, waiting rule, obligation or contract changes:

- Per end: what does the organisation owe whom at this moment?
- Per wait on an outside party: does `acceptance` name the awaited decision, or can it return work to this case? If neither, the case ended earlier.
- Per `trigger` line: is the `result` owed the moment this event occurs?

### Commercial boundary cut

Operationalize [Demand and Supply](../../impacts-method.md#demand-and-supply) by keeping the following commercial responsibilities distinct before drawing any tree:

| Responsibility | Home / form | Trigger | Output / decoupling point |
|---|---|---|---|
| **Offering & service blueprint** | `foundations/` (Knowledge Bundle) | Owner's commercial decision (new revision) | Stable promise, scope and shared [service blueprint](../../impacts-method.md#service-blueprint), with pricing rules and delivery format beside it, not as components inside it; never a Pipeline |
| **Customer journey** (Demand) | Existing customer or opportunity record when needed | Observed contact or renewed need | Decision, fulfillment experience and subsequent use where known |
| **Customer-specific offer** (`offer`) | `processes/`, or its existing home or job section until a Pipeline is earned | Enquiry or holder's decision to bid | Agreed endpoint: [approved draft](datenbezug.md#offer-example), submitted revision, decision or documented stop. Record a commitment on award. |
| **Supply fulfillment** (`order`) | `processes/`, or its existing home or job section for single-pass work | Signed Commitment record or call-off | Fulfilled `result` against the Commitment record; reads shared capacity/inventory across the decoupling point |
| **Shared readiness** (`readiness`) | Separate `processes/`, or its existing home or job section, on the supply side of the **decoupling point** | Forecast, stock threshold or supply schedule for shared readiness. Trace order-specific procurement to its order. | Updated shared **Subject / Inventory / Capacity record** in `records/` that Delivery reads |

A separate offer process can precede, accompany or follow lead development. Its preparation may run alongside fulfillment for other orders. Give it its own process when independently owed and accepted under [Process](#process), even if no order follows. A standard price shown at checkout may need no separate process. The accepted offer can bind scope without becoming a component of the final product. Include it in the service blueprint only if the recipient is owed the document as part of that delivery.

When provider and customer have separate workspaces, the Offering and internal commercial pricing stay in the provider workspace, while customer facts, the offer draft and the commitment live in the customer workspace. Connect the two by explicit references and joints, and carry neither customer facts into the provider workspace nor internal pricing into customer text. An Offering need not lead to a Pipeline: training or advisory work can be delivered from the Offering through an existing home.

A **decoupling point** is the shared record (`records/`) where forecast- or threshold-triggered supply meets order-triggered delivery. The readiness process writes to that record via permitted [writeback](../../binding.md#record-writeback); Delivery reads it as a declared input without routing back into procurement. Made-to-order work with no shared buffer has no decoupling record between readiness and delivery, so procurement stays inside or directly triggered by the Delivery order under rule 1.

### Result components and sub-results

Trace each required component, assembly and joint of the [service blueprint](../../impacts-method.md#service-blueprint), along with evidenced prerequisites and exclusions, directly in the process (`Result and scope`, `Value flow` and `Path to the result`) and at the consuming step without an intermediate folder level. Name which steps produce or jointly complete each sub-result, which check establishes its required state (such as checked or released), and which subsequent step or terminal recipient consumes it; the commitment that creates the `result`'s obligation is its `trigger`, never an internal prerequisite. A department, executing role or display phase signals a possible handoff to inspect, not a structural cut. A negative end does not claim completion of unfulfilled components; preserve evidence of components already produced, completed or delivered and effects already caused.

## Step

One coherent job with a visible, verifiable result. Cut a new step when a separately needed result, route or authority boundary requires its own declared `inputs`, `outputs` and `check`. An actor or tool change alone does not earn a new step. Contributions of different executors may compose inside one job when they serve one result without a separate use, route or authority boundary. Gate readiness still follows the [gate rules](../../binding.md#signals-and-human-gates). Declare:

- `inputs`: declare only the inputs every case of the `result` has; an input some cases lack is no prerequisite and is reached through a declared input such as an index or record. Declared inputs are referenced by source path and digest in the attempt's `read`. Stable references keep their source home; apply [Snapshot and provenance](../../binding.md#snapshot-and-provenance).
- `outputs`: paths under `output/`; drafts remain editable, while bound or completed outputs require a traceable new revision. Every declared output surface contains at least one regular file when its attempt completes, on every selected route; directory surfaces and zero-byte regular files are allowed. Each file must satisfy the declared meaning of that output.
- `check`: one observable verification rule; it may reference several relevant checks. A long explanation alone does not earn a new step.
- `routes`: named by the check result, the value `check` returns; targets are `step:<slug>` or `end:<slug>`.
- `gate: human` only where the applicable rule reserves an actual decision, approval or legal act for the responsible person. Then the routes are exactly `approved` and `rejected`, or solely `decided` under [Decision results and triggers](../../binding.md#decision-results-and-triggers); the declared output preserves the actual decision and its evidence under [Signals and human gates](../../binding.md#signals-and-human-gates).
- `owner` and `phase` (optional): primary executing role under the unified role grammar (`agent | external | human | system` with optional `:<role>`) and single-line display grouping, governed by their [Protocol vocabulary boundary](../../ontology.md#protocol-vocabulary).
- `evidence` (optional): maps declared `outputs` paths to transition evidence classes (`Artifact-bound`, `Environment-bound`, `Authority-bound`, single value or unique list). Declaring `Authority-bound` requires `gate: human`.
- `customer_touchpoint` (optional): `standard` or `sacred` as [Identify](../../impacts-method.md#identify) defines them. Declare the effect and responsible human; apply the [execution preflight](../../binding.md#signals-and-human-gates).

For source mappings needed by this step, apply [Source descriptions](datenumgang.md#source-descriptions).

The body follows the template: one section per [step area](../../impacts-method.md#step-areas), with Excluded context as part of Inputs, plus Setup completion. [Step composition](../../impacts-method.md#compose-a-step) defines how its prompt, tools and data form one executable job; every input has a source/acquisition or producer handoff, every output a check and permitted use.

When the step calls reusable processing, apply the [Capability extraction criteria](../../capabilities.md#when-to-extract) and [local call contract](../../capabilities.md#capability-call). The step names only the local call tuple, inputs, expected output and minimum check, without duplicating the Capability contract.

For handoffs, human gates and waits, follow [Visible output and handoff](../../binding.md#visible-output-and-handoff), [Signals and human gates](../../binding.md#signals-and-human-gates) and [Waits](../../binding.md#waits). In synthetic coaching or skill-building assessments (`hypothesis`), cut assisted practice separately from any unaided transfer check required by `acceptance`, applying [Identify](../../impacts-method.md#identify), [Emerging projects](../../impacts-method.md#emerging-projects) and [Test](../../impacts-method.md#test).

### Synthetic example across levels

`hypothesis`: design example, not observed execution evidence.

| Level | Forecast example |
|---|---|
| `process` | Financial forecast (`financial-forecast`) defines a period forecast and the path to it. |
| `result` | A quantity and value forecast for the period; `metric` measures the percentage of forecast-backed capacity decisions in the recipient's November planning review that cite this forecast within seven days of delivery; `acceptance` requires traceable offer and study assumptions and checked quantity and value calculations. |
| Result components | Forecast quantities (C1) and forecast values (C2) trace in the process directly to their producing steps and checks. |
| `step` | `estimate-offer-quantities` and `estimate-study-quantities` produce the offer and study quantity inputs, `compile-quantity-schedule` checks their combined quantity component (C1), and `value-quantities` applies the declared prices and checks the value component (C2). |
| `case` | The November forecast owes this `result` for November as its whole subject under rule 2. It achieves the `result` when the quantity and value outputs fulfill `acceptance`. |

Assume November has 10 forecast units from offers and 5 from studies, all at 100 CU per unit. `compile-quantity-schedule` checks `10 + 5 = 15` units; `value-quantities` checks `15 * 100 = 1500` CU under the rule forecast value = forecast quantity times unit price. These numbers are synthetic design premises. The 1,500 CU is a calculated output; observing the recipient-use metric does not delay acceptance because this example's `acceptance` does not require it.

Missing study quantities leave the forecast incomplete under this acceptance contract; a checked offer component alone does not achieve the `result`. Changing the person calculating values does not create another step: the result and authority boundary stays the same.

The same November subject continues into `capacity-planning`, a second process whose `result` is a checked capacity plan. Its entry rule takes the delivered forecast end as `trigger`. `case:november-capacity` binds `case:november-forecast`'s checked output as a source with `sha256`; it does not route back into that process. Both Subject sections link `records/periods/november/CONTEXT.md`. The period-kind home declares `forecast-needed`, `forecast-delivered`, `capacity-planned` once. The record's `Stage: forecast-delivered` cites the delivery event and links both cases and their commitment.

Synthetic decision `decision:planning-11` records the planning holder, 2026-11-10 decision date, source and revisions for November and December: "approve November capacity; defer December". Both period records cite that one decision. A gate requesting this selection uses `decided`; the selection is its readable output. Example derived due-list line: `November | capacity plan owed | planning holder | 2026-11-12T17:00:00+01:00 | decision planning-11 and forecast output | open capacity case when inputs pass`. This line coordinates; the record and bound outputs keep the facts. A missing forecast blocks only its dependent plan. An outside recipient's later response is a received source at the period record and does not reopen the delivered forecast case.

### Synthetic supply chain

`hypothesis`: design example, not observed execution evidence. One case per obligation; each end lands at the subject record, and only a declared `trigger` line opens the next case.

| Link | `offer` (Offer) | `order` (Delivery) | `readiness` (Shared readiness) |
|---|---|---|---|
| Owed for | One enquiry `inquiry-007`, to the enquiring client | One order for that enquiry, to the same client | One replenishment batch or capacity block, to operations |
| `trigger` | The holder's decision to bid on `inquiry-007`; checking the enquiry before it is its own obligation, owed to that holder from their request to check, and ends at that decision, because nothing is owed at a public enquiry's receipt | The written award: "Order for offer `inquiry-007`, carries the agreed scope; opens on the client's signed award; requires the offer in its submitted revision" | Forecast threshold or reorder point crossed on shared inventory/capacity record `records/capacity/pool.md` (decoupling point) |
| Inputs | The enquiry as received source at `records/inquiry-007/` | The order record `records/orders/order-007.md` (reaching award `records/inquiry-007/award.pdf` and submitted offer) plus shared capacity/inventory state at `records/capacity/pool.md` | Current state of `records/capacity/pool.md`, supplier terms in `foundations/` and forecast snapshot |
| Waits inside | For the client's questions, an invitation to the next procedure stage and the award: each can return work or is named by `acceptance` | For the recipient's acceptance of the delivered result | For supplier confirmation and goods/capacity receipt |
| Ends | `end:awarded`, `end:declined`, `end:withdrawn` | `end:accepted`, `end:cancelled` | `end:available` (writes back to `records/capacity/pool.md`), `end:cancelled` |

The award ends the `offer` case, because it creates a new obligation with its own acceptance; the record shows the owed opening until the `order` entry opens. On the supply side, `readiness` ends by updating the decoupling record `records/capacity/pool.md`; `order` reads that record as a declared input without calling or routing into `readiness`. A direct order without an enquiry is a second `trigger` line of the `order` entry; an order covering several awarded enquiries is one subject, whose entry binds its order record, through which each submitted offer is reached. When the client calls off phases one by one, each call-off after the previous case's end opens another `order` case, linked at the order record. An accepted order also writes a reference record that the next `offer` binds, so the chain feeds back without a route. A later defect notice arrives at `records/orders/order-007.md` and is the `trigger` of the remedy; rule 3 decides whether `order` can represent it.

## Loops

For a declared rework loop, route to the producer or a separate rework step whose already-declared `inputs` carry the rejected result and the rejection details needed for that job. The rejecting step's output and handoff must supply that content, possibly together in one file, compatible with the inputs' bound meaning and shape. Every declared input must have applicable content on every attempt, including the first; do not add an input to the bound definition during a case. If the producer has no suitable declared input, define a separate rework step before binding the process. See [Loops](../../binding.md#loops) for executing a return route. Every loop has a check result that reaches an end; the validator rejects a loop without exit, but this does not prove that execution will take it. Declare each loop's bound before further repetition: a counted unit with a source-backed limit or, for a loop whose passes start only when an outside event arrives that the loop did not request, a source-backed deadline after which no further pass starts. For either bound, declare the responsible follow-up and the permitted limit handling: escalation or a stop. Apply the [time and counting evidence requirement](../../ontology.md#enforcement-and-completion) before selecting that check result. A continuing service bounds each activation or review interval, not the service lifetime. Technical retries share an aggregate effort ceiling across parallel work and retries: check completion, report unfinished work when that ceiling is exhausted, and reconcile uncertain external effects under [Record writeback](../../binding.md#record-writeback) before retrying; they neither consume nor reset a business-pass count unless its rule says so. A missing bound remains a design gap, not permission for unbounded repetition; a counter reset cannot bypass it.

## Automation boundary

An executor is who or what performs a contribution.

First apply Identify's independent [result-work and coordination questions](../../impacts-method.md#result-work-and-coordination) and Minimize the observed arrangement. Those answers expose contribution and dependency without selecting executors, conferring authority or creating exclusive step types.

Before selecting an executor, lock reserved `Human:` decisions and `sacred` interactions from Identify, apply [Augment's point-of-use context](../../impacts-method.md#augment) requirements for each retained contribution, and state whether next-action control follows a fixed sequence or bounded executor choice within declared limits (sharing the aggregate effort ceiling across parallel work and retries, checking completion, retaining and reporting unresolved work on exhaustion, and reconciling uncertain external effects before retry):

| Executor | Suitable work | Boundary |
|---|---|---|
| Deterministic system | Explicit rules, calculations, reproducible checks and classical data-science reductions, bounds or constraint checks | Requires valid rules, decision-preserving summaries, appropriate inputs and permission for any external action |
| Classifier | Recurring judgments whose answer is one value from a supplied set: a yes/no/open test, one category or an ordered rating | The set includes `open` or abstention; behavior must be evaluated on representative repeated cases before reliance; the answer is a typed judgment, not evidence of the classified fact, permission or a business metric |
| Agent | Variable language, interpretation and proposals | States uncertainty and stays within permitted actions |
| Human | Required interaction, accountable judgement or authorization | Decision scope and permitted consequence must be understandable |

Where helpful as an optional orientation aid across five common IT system functions (requiring no extra schema fields or tokens):

| Function | Deterministic system | Classifier | Agent | Human |
|---|---|---|---|---|
| Store | Authoritative writes and snapshots under declared target conditions | — | — | Accountable sign-off on manual records |
| Relate | Validated joins, key checks and revision bindings | Candidate entity or category match (`+ open`) | Propose draft mappings for review | Resolve ambiguous domain meaning |
| Reason | Fixed rules, arithmetic, bounds and optimization checks | Closed-set routing or triage (`+ open`) | Open diagnosis, synthesis and bounded option drafting | Value trade-offs, exceptions and rule changes |
| Communicate | Templated notifications from checked data | Intent or urgency routing (`+ open`) | Prepare tailored drafts and context summaries | `standard` and `sacred` personal touchpoints |
| Execute | Permitted idempotent or condition-checked system calls | — | Orchestrate permitted read/prep tool calls inside bounds | Accountable commitments and physical or high-consequence acts |

Test each model contribution by its output. If its answer is a category from a supplied scheme, a yes, no or open, or a rating, no fixed rule decides it, and it recurs, design it as a classifier contribution. A smaller dedicated classifier may be evaluated for it as a lower-latency, lower-cost option than a general model; neither benefit nor quality is established until that evaluation covers this exact question. Keep a general model where the output is variable language. Independent judgments stay separate questions; choosing an action considers only currently eligible candidates.

### Choose how to deliver

Match each contribution bidirectionally to its rule structure, stakes and complete-route cost per accepted business case instead of defaulting either to a frontier model for fixed rules or to a weak model that shifts rework downstream:

1. **Run known rules and math directly in code:** Route explicit formulas, thresholds, bounds and reproducible checks directly to a `Deterministic system:` from day one rather than passing known arithmetic through a language model.
2. **Right-size variable judgment in both directions:** Consider typed `Classifier:` contributions (`+ open` abstention) and smaller or open-weight models alongside frontier models. Use a stronger model where novel or high-variance cases need exploration within authorized boundaries ([retention and deletion](../../binding.md#retention-and-deletion)) to surface missing context and lock regression checks under [Reviewed correction](../../impacts-method.md#reviewed-correction); repair missing facts, unclear rules or poor handoffs before upgrading model tier.
3. **Verify whole-request coverage, preconditions and stationarity before crystallizing into fixed code:** Before relying on a compiled script or narrower shortcut route, check whole-request coverage, preconditions (including exception clauses that invalidate the cheaper route) and stationarity of governing determinants; on mismatch hold dependent use and take the permitted fallback, and reassess reuse when repair rates rise. Prove claimed savings over eligible volume including build, upkeep, fallback and verification while keeping mandatory correctness independent of volume payback, keeping non-stationary market, pricing or coaching levers parametric and reversible, and keeping reserved `Human:` judgment and `gate: human` decisions exclusively with the responsible person.
4. **Score complete-route burden across the three-way route check:** Evaluate router, executor, retries, fallback and human review or rework together under [Test](../../impacts-method.md#test) (`B vs. A`, `C vs. B` against the anchored recipient floor, and `C vs. A`).

These are not exclusive step classes. Result work may require a deterministic calculation, human authorization or physical operation; necessary routine coordination may be deterministic or agent-assisted. Frequency informs whether implementation effort is worthwhile, not who has authority. Record the executors in the existing processing body. For automatic extraction by a view, use one list item per contribution beginning with `Deterministic system:`, `Classifier:`, `Agent:` or `Human:`. Other wording remains source text; a view does not infer an executor from it. Gate and touchpoint semantics remain as declared above.

### Required checks and review

At design time, the responsible human uses the method's constraints to determine essential and optional checks and reviews for the intended result. Assess result tolerance together with input variation:

- What harm could a wrong result cause?
- Would the mistake be discovered before that harm occurs?
- Could the result or effect be reversed, and at what cost?

Consider how inputs can vary or violate the assumed premises; variable inputs need applicable source controls and exception handling. Declare the required conditions, permitted use and failure consequence in the existing criterion/body before execution. This qualitative decision adds no numerical score, field or mandatory form. Reuse an already authorized design decision or configuration for routine checks; no fresh approval ceremony is needed. If consequential premises change, the responsible human reassesses the design. For an uncalibrated recurring job, the design may declare temporary quality review: whether it is essential, its purpose, accountable reviewer, withdrawal evidence and reinstatement condition. A person checking quality does not by itself add `gate: human`. Withdrawing an essential review requires design reassessment. For changed bound work, withdrawal also requires a reviewed new definition revision. The executing agent applies the declared choice within assigned authority and cannot guess or demote essential checks. An undeclared consequence stays a design question; independent permitted preparation continues.

Low result tolerance does not automatically require Git. Fixed calculations need actual deterministic calculation checking; that establishes neither input truth nor permission. Variable inputs do not justify probabilistic money calculations. This assessment can underestimate harm; passing declared checks does not repair a mistaken assessment. Files declare the requirements and guide the agent; mechanical enforcement can be claimed only for conditions actually enforced by an available checker or harness.

## Naming

Below a stage folder, folders carry domain names; level names are types declared in each `CONTEXT.md` frontmatter, never folder names. The linked tree supplies the executing agent's context. Name processes for the process or result and steps with verb phrases, as in the [synthetic forecast example](#synthetic-example-across-levels). Ends name terminal states. Slug and ID rules: [layout rules](../../binding.md#process-tree-rules).
