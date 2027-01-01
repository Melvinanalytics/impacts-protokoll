# Reality and service blueprint bridge: <result>

Use this optional page when the result or its prerequisites are unclear. Keep it with the evidence it explains. For a known job, write the instruction directly. For a detailed account of current work, use [as-is-process.md](as-is-process.md).

Keep a source and one label with each claim (`verified`, `reported`, `hypothesis`, `open`). Remove unused examples.

## 1. Result boundary

- Who owes whom what, from which event, with which possible ends?
- What does the recipient check, what would improve their decision or next action, and what must remain protected?
- For commercial work, who depends on whom? What does the customer check? If there is an order, where does the customer experience fulfillment? What decision does a quotation support, if one is needed?
- Where a relevant alternative exists, state the choice, its reason and any displaced load briefly, or compare options in this table:

| Option | Varied lever | Recipient delta and hard-constraint check | Disposition |
|---|---|---|---|
| Current route | Baseline scope and channel | Baseline outcome; all mandatory obligations satisfied (`reported`) | Baseline `A` |
| Alternative | `<scope, sequence, channel or effort shift>` | `<recipient gain or moved load; confirm hard constraints and exclusions>` | `<selected, deferred or rejected with reason>` |

## 2. Service blueprint

Trace each component (`C#`) and joint or exclusion (`J#`) back to the work and source it needs. Keep case values in the case. Link shared rules at their source. See `02_protocol/impacts-method.md#service-blueprint`.

| ID | Delivered part or relationship | Standing rule or choice | Case input, owner and source | Work and check | Evidence |
|---|---|---|---|---|---|
| C1 | Priced offer line items | Catalog pricing rule v3 | Customer request and active price list (`records/`, `foundations/`) | Calculate line totals and verify currency/unit match | `open` |
| C2 | Delivery schedule commitment | Standard lead-time rule or expedited slot | Available capacity window from operations (`records/`) | Bind earliest feasible window or mark estimate | `open` |
| J1 | Joint and exclusion across C1 and C2 | Scope and surcharge agreement; expedited fee excluded when lead time stays standard | Shared item quantities, requested date and surcharge eligibility | Check C1 quantities match C2 capacity load and exclude expedited surcharge unless expedited slot is selected | `open` |

For each gap, name the affected use and what would unblock it. Which independent work can continue?

## 3. Current work and proposed change

| Activity | Serves | Observation, source and label | Proposed change and alternative explanation | Destination |
|---|---|---|---|---|
| A1 | C1 | `<work, wait or rework>` | `<what to keep or change and why>` | `<job section or process>` |
| A2 | `<none known>` | `<possible duplicate>` | `<check consumers and duties before removal>` | `open` |

Use `02_protocol/impacts-method.md#minimize` to test proposed cuts, noting any effort, review or wait displaced elsewhere. Mark a proposed removal as `removed` and link the rule owner's decision separately; `removed` itself grants no permission. A repeatable result can start as an ordinary Pipeline. Draft the instruction directly in its chosen home.
