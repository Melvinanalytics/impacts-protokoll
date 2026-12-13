# Bounded scenario comparison

[The calculator](run.py) owns the synthetic operations. [CLI tests](../../tests/test_computation_walk.py) check these expectations. No settlement, deployment or business approval is implied.

## What belongs where

| Responsibility | Existing home |
|---|---|
| Meaning, method and applicability | [Foundations](../../02_protocol/impacts-architect/references/formwahl.md#data-kinds). An earned Capability links the rule. |
| Required sources and controls | Calling Arbeitsschritt, under [source governance](../../02_protocol/binding.md#source-inputs-for-core-hauptprozesse) |
| Actual values, origin and time basis | The attempt's snapshot |
| Results, dependencies, gaps and questions | Ordinary output. Derive other views from its bindings. |
| Verification and next action | Existing `pruefung` and route |

## Selected operations

| Operation | Interpretation and required scope |
|---|---|
| Demand | Distinct eligible buyers × deduplicated reach share × conversion among those reached × cases per purchasing buyer in the same window. |
| Capacity | Usable pool hours / effort per accepted case including review and rework. |
| Volume | Minimum of demand and all resource bounds. Requires comparable cases, a common window, non-overlapping pools and all dominant constraints. |
| Unit contribution | Net price less genuinely volume-variable cost in CU per homogeneous case. |
| Operating result | Volume × unit contribution less retained fixed and incremental operating costs. Payroll retained in the period cannot count as avoided spend. |

Demand and economics are optional. Each named pool requires hours and effort. Missing demand leaves total volume unknown. A missing pool input, unsupported unit or unconfirmed assumption blocks the combined result. Independent calculations stay available. Zero is a value. The job assigns each open question to its owner.

## Partial, negative and changed results

| Synthetic configuration | Modeled volume | CU per month |
|---|---:|---:|
| [Baseline](scenario.json) | 80 | 12,000 |
| Production effort halved, 2,000 CU added | 120 | 26,000 |
| Same speed, reach 75%, total added cost 3,000 CU | 120 | 25,000 |
| Same plus review capacity 160 | 160 | 41,000 |
| Baseline with reach 25% | 60 | 4,000 |
| That lower reach with production effort halved and 2,000 CU added | 60 | 2,000 |
| Review hours unknown | unknown | unknown |

Compare whole configurations. A faster operation can reduce the result if demand limits output. The continuous-volume model cannot establish integer batches, scheduling, queueing, mix, cash, lead time or causal effects.

## Limits that a caller must keep visible

The input declares its origins, evidence labels and assumptions. Use an ISO date and time with `T` and `Z` or `±HH:MM` for `as_of`. This identifies the scenario time. The CLI establishes no real-world truth, identity, permission, freshness or compatibility between snapshots. Retain the actual bytes at the appropriate access boundary. The CLI repeats the evidence on stdout.

JSON decimal tokens enter as exact decimals and appear as strings in evidence. Reject duplicate keys and nonstandard numbers. Parameters must be finite and nonnegative. Effort must be positive and shares lie in [0,1]. Nonzero inputs require adjusted decimal exponents from −999 to 999 to bound the magnitude of the displayed results. Intermediate values are exact fractions. Only the displayed decimal strings use a limit of 28 significant digits.

## Transfer recipe

Start with the recipient's decision. Trace only the necessary calculations to their sources. Keep the approved operation, parameters, checks and questions for gaps at the existing formula home. Follow [calculation design](../../02_protocol/impacts-method.md#design-a-kpi-and-calculation-model) for a new model.
