---
type: process
id: process:review-case
result:
  summary: Decided review case
  metric: Lead time from request to decision
  acceptance:
    - Check report is available
    - Decision is approved by the responsible human
  achieved:  # optional: each end that achieves the result
    - end:decided
entry_ref: step:check
---

# Decide a review case

The Core process is the root at `processes/<slug>/CONTEXT.md`; its steps live directly at `processes/<slug>/<NN-><step>/CONTEXT.md`. This body carries Identify context for people and harnesses, not another schema. Replace every prompt and example value with this definition's content; delete optional blocks you do not use.

## Result and scope

State the result, recipient, intended use and process boundary in one compact passage. Make `result.summary`, `metric` and every `acceptance` condition observable. For a result with more than one component, make the required components, assemblies and joints within the scope of this process's result traceable under `02_protocol/impacts-method.md#service-blueprint`, naming the steps that produce or jointly complete each sub-result and the consuming step or terminal recipient. Having several components alone requires no separate list or additional assembly.

## Relevant environment

Recipient, participants, dependencies and result boundaries. Include market, demand or intermediary relationships only when relevant to the decision.

## Value flow

Valued result and recipient; customer, payer and external parties only where relevant. Link each required condition, with who imposes it and its basis, to its producing job, prerequisites and acceptance evidence. For retained coordination, link the dependency it manages. Link its evidence at the source. Given a product or service, distinguish its promised or agreed scope from this process's result and actual fulfillment. Reference existing definitions and records; mark unresolved dependencies as `open` with their next action and use restriction.

## Objective and guardrails

One primary objective and observable acceptance. Protect quality, time and cost with decided guardrails, thresholds and acceptance limits.

## Touchpoints

Name each customer touchpoint of this process with its reason; its value, `standard` or `sacred`, is declared once in `customer_touchpoint` of the step that holds it (`02_protocol/impacts-method.md#identify` defines the values).

## Automation boundary

Which human boundaries apply, why, and who may change them? Input variance, result tolerance, harm, reversibility and detectability determine permitted assistance. Distinguish habitual division of work from required authority and actual availability; each step names its concrete contributions.

## Path to the result

Which steps contribute each required sub-result or prerequisite (including where several steps jointly deliver one usable component), how prerequisites and exclusions are checked at the consuming step, and how success, rejection or an incomplete case ends or waits. List each `end:<slug>` that achieves the result in `result.achieved`. `entry_ref` and step routes own the sequence; optional `phase` and `owner` on steps serve display and primary execution only, and this explanation does not maintain a second route table. Subject stages belong to the subject record under `02_protocol/binding.md#record-writeback`; progress weights belong in analysis.

## Setup completion

Definition setup is complete when every applicable required condition within this process's declared scope, including `acceptance`, required components, assemblies, joints, obligations and material prerequisites, traces to responsible work/check or an evidenced prerequisite and its use boundary. Conditions retain their role; they need not each become an output or new step. For a continuing duty, trace the action/control required within this process and its continuing owner; a seven-year retention duty does not require a seven-year active case. Completion also requires that `entry_ref` and every step route can reach an `end:<slug>` route, each material claim has its source and evidence state, and every unresolved dependency names its next action and use restriction. Before the candidate commit, write and review here a supported path, a missing or conflicting prerequisite and a plausible forbidden inference. For each, record its premise and expected result. Link the review evidence under `02_protocol/impacts-method.md#maintain-agent-instructions`.
