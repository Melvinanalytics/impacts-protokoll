---
name: morphological-oracle
description: Frame and compare coupled design choices where options interact across axes. Use to evaluate joint option bundles against hard duties and shared scenarios, or check finite choice exclusions, restrictions, and minimal conflict sets (unsat_core).
---

# Morphological Oracle

Start with the recipient's decision. For one known job, [document it](../impacts-method.md#document-a-recurring-job). For one bottleneck, [trace it](../impacts-method.md#reverse-engineer-a-product-or-service). Use this skill when combinations change the answer. Keep the decision in the owning instruction. No extra folder, form or solver run is required.

## Frame the choice

Name the result, unit, period, owner and limiting unknown. Separate facts about the situation from choices someone can actually make. Begin with the current solution, a contrasting case and a plausible omitted alternative. Test whether two choices can vary independently, and never dismiss an option on one axis alone when choices interact. Include no change and removal. Compare improving flow, filling spare capacity, relieving a constraint or changing the offer where relevant. Check the effect on the whole result, including support, review and rework.

Before adding work, record just the answers that affect the decision.

| Question | Existing authority |
|---|---|
| Should this contribution exist? | [Remove unnecessary work](../impacts-method.md#minimize) first. Preserve any necessary evidence and obligations. |
| Where would investment change the result? | [Measure the constraint](../impacts-method.md#design-a-kpi-and-calculation-model). Compare the gain with the full additional cost. |
| Which parts can a person, model or program perform? | [Choose the executor](../impacts-method.md#augment) against the same check. |
| Which interactions need a person? | [Protect the interaction](../impacts-method.md#identify) even when preparation becomes automatic. |

## Compare a change

Keep protected duties fixed and name the authority for changing a field. Separate non-compensatory hard constraints ([duties](../impacts-method.md#augment) and physical or contractual infeasibility, which eliminate an option) from compensatory [standing preferences](../impacts-method.md#augment) and trade-offs, which stay in the comparison rather than entering hard exclusions. Keep no change, removal and feasible interacting bundles in the compared option set: check the baseline and each substitution separately, evaluate interacting choices jointly, and never prune an individual component as dominated before evaluating its feasible pair unless a hard duty, impossibility or proven bound across all combinations rules it out. Test the caller's bundle construction so omitted pairings do not hide a joint optimum. Skip a blocked option and explain why. Carry relevant gaps from **both** endpoints with any conditional delta.

Apply the same metric, unit, period and uncertainty to each side. Subtract baseline from alternative in each shared scenario before bounding the change, and preserve preference reversals under plausible assumptions (such as timing or capacity shifts across periods) instead of collapsing scenarios to one average. Use endpoints only with a proof they bound the result. Retain incomparable trade-offs and ties explicitly instead of inventing uncalibrated scalar weights. To prefer an alternative, require the bounded delta to clear the decision threshold and all relevant conditions to be resolved. Otherwise state what could change the decision. Include no change.

Return the decision to the originating question ([reverse-engineering](../impacts-method.md#reverse-engineer-a-product-or-service), [Minimize](../impacts-method.md#minimize), [scenarios](../impacts-method.md#scenario-use) or [work design](../impacts-architect/SKILL.md#form-selection)).

## Check one choice

When finite combinations need mechanical consistency checking after framing, the optional [runner](scripts/oracle_run.py) uses Python 3.11+ and the standard library. Put only non-compensatory duties and infeasibility rules into `exclusions` or `restrictions`; keep compensatory preference trade-offs in [Compare a change](#compare-a-change). Save the synthetic model as `box.json` and the proposal `{"finish":"polished","pack":"sleeve"}` as `choice.json`. From this skill's directory run `python3 scripts/oracle_run.py --contract box.json --choice choice.json`. The surface rule blocks this proposal.

```json
{
  "id": "sample-finish", "version": 1,
  "choices": {"finish": ["polished", "brushed"], "pack": ["crate", "sleeve"]},
  "exclusions": [{
    "id": "surface", "values": {"finish": ["polished"], "pack": ["sleeve"]},
    "status": "verified", "source": "synthetic packing trial, row 1"
  }]
}
```

A row matches when **every** named choice has **one of** the listed values. Omitted choices are unrestricted. Each row has a distinct ID, an [evidence label](../ontology.md#evidence-and-obligations) and a source locator covering its values and scope. Use a positive integer version. Change it when the model changes.

- **Exclusions** forbid matching combinations across cases. Omit the list if none apply. Preserve equivalent sources together. Use separate rows for independent exclusions.
- **Restrictions** require matching combinations for this decision. Supply a separate array of rows with `--restrictions FILE`. For example, requiring `"pack": ["sleeve"]` leaves only the brushed finish.
- Only `verified` exclusions and restrictions apply by default. Repeat `--assume ID` to include specific `reported` or `hypothesis` rows in a conditional comparison. An `open` row stays deferred. Resolve relevant gaps before relying on the result.

Pass each file option once. Combine restrictions in one array. Optional `--out FILE` creates a new file only after success. Keep the model, inputs and result together for replay.

Check the exit code and outer `status` first. An `ok` means the calculation ran. For a complete proposal read `decision.status` with its evidence. A `blocked` proposal violates an active rule. A `conditional` proposal has a deferred rule that would block it. An `admissible` proposal meets the declared constraints. Keep `blocked_by`, `conditions` and `assumed` beside the choice. These findings do not establish source truth, demand or permission.

If a decision needs the size of the remaining set, omit `--choice`. This model leaves three combinations. Read `exact_count`, `feasible` and `limited` with the assumed and deferred rows in `inputs`. When `exact_count` is `0`, `unsat_core` lists one irreducible set of active rule IDs that cannot hold together, or `null` if the search limit leaves irreducibility open. A witness proves existence. A shared search limit can leave counts or feasibility unknown (`null`). Examples are unranked and may omit options.
