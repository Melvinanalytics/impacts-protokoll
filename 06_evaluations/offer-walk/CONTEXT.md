# Paired offer walk

A synthetic, local two-step Hauptprozess demonstrates the [ontology boundary](../../02_protocol/ontology.md#enforcement-and-completion) and [working language](../../02_protocol/language.md). It starts with the prepared request from the [company example](../../02_protocol/impacts-architect/references/datenbezug.md#concrete-vorgang-inputs), renders a fixed offer, checks actual content and hands the draft, report and provenance to a pending human gate.

This fixture stops at internal review. A real team still has to identify the person authorized to decide and the channel it trusts for that decision. The example grants no sending permission.

Use the [README developer setup](../../README.md) or an equivalent dependency
installation before running this walk; the runner requires `jsonschema` and `yaml`.

```sh
python3 06_evaluations/offer-walk/run.py --language de
python3 06_evaluations/offer-walk/run.py --language en
python3 -m pytest -q tests/test_offer_walk.py
```

By default the commands use temporary repositories and remove them afterward. Add `--keep PATH` to retain a new workspace; an existing target is refused. Add `--discovery` for the synthetic capacity comparison and its decision note, linked from that workspace’s root router. Tests can retain their temporary artifacts for inspection. No customer data, sending, source-system writeback or human approval occurs. The review step remains `aktiv`. No reviewer has been assigned and no request has been sent.

The example binds the language instruction and contract, source values, blank and exact renderer bytes through committed source provenance and declared attempt inputs. The renderer pins the two supported blank digests and checks the bytes at their source home against the recorded revision; later documentation edits cannot change an existing Vorgang's template check. A changed blank requires a reviewed renderer revision. The same renderer calculates both language views; inserted values are restricted IDs/numbers and mapped catalog units. Read prices and quantities as exact decimal text or integers. Reject duplicate keys, nonstandard JSON numbers, inexact operations beyond 50 significant digits and amounts requiring an undeclared rounding rule. Arbitrary text is rejected at this fixed-output boundary. That proves the implemented surface, not perfect language detection or semantic verification for arbitrary prose.

The default command submits the renderer's own result to the handoff check. Tests also submit foreign and mutated candidate bytes through that boundary. This establishes conformance to the bound rendering rule, not an independent proof that the rule is correct. The [cold walk](../cold-walk/CONTEXT.md) separately exercises loop, wait and completed gate transitions with synthetic decision fixtures; it establishes no actual business acceptance.

The five stable sources stay in `grundlagen/` with their shared provenance. The example commits the case when it opens and again when the checked draft, report and their provenance reach the human step. Use `git log -p -- vorgaenge/angebot-001/CONTEXT.md` to see both transitions and their times. The recipient reads the producer's actual files. A clean clone retains the evidence.

Before transfer the harness checks the judged case, bound sources, renderer, calculation, localized bytes, route, human gate and exact recipient slots. It reuses matching files. Conflicting work, unexpected files, staged case edits or ignored outputs block the transfer before writing. A missing price permits only an internal clarification note that leaves other checks open. The example assumes stable files during each operation and provides no rollback after an I/O failure.

This deliberately small harness serves this example only. It is separate from Core and the existing single-handoff cold walk. It does not implement acquisition, scheduling, generic language detection, execution isolation or human authentication. Its bindings reject stale or inconsistent revisions; they cannot detect coordinated rewriting of the Vorgang, provenance and hashes without an independent trusted history. Real adoption supplies the domain's approved sources, permissions, runtime environment and checks for any additional prose or effects.

Historical Core files remain structurally inspectable. Re-executing their processing requires the approved complete checkout whose renderer matches the bound bytes; this harness rejects an implementation mismatch without rewriting the Vorgang. The stored renderer is evidence, not a standalone execution entry point. Fixture data and blanks have their single home in the [walk’s fixture files](fixtures/); prose layout does not supply executable inputs.

## Controlled source handover

[answer.py](answer.py) exercises a separate, local boundary: the harness fixes the task, source commit, exact sections, destination and complete input inventory before accepting writer output. `bind` copies source bytes and provenance into new staging outside reached attempts. A caller derives `declared_inputs` from the bound Arbeitsschritt’s `eingaben`, including provenance, and supplies its approved source mappings. The helper never infers that inventory from an answer. Its code stays outside the Hauptprozess tree.

`extract` supports UTF-8 with LF and a final newline, unindented ATX headings, adjacent `<a id="…"></a>` anchors and fenced examples. It requires a unique exact heading and, when present, its explicit unique anchor. It includes nested sections and excludes the next peer section’s anchor. It does not guess slugs, duplicate-heading suffixes, setext headings or arbitrary HTML; unsupported forms fail. `render` preserves selected source spans byte for byte. German presentation wraps necessary original quotations; it does not silently translate authoritative clauses.

Operational findings cover only declared fixture files: a trusted synthetic access policy plus equality to the pinned source bytes. If supplied, structured fields must repeat exactly the input paths already fixed by the caller; they do not determine completeness. Access, status, hashes and prose are computed or rejected. `equality` checks the whole output. `deliver` uses that check for the actual candidate, staging, consumer copy and retry; fallback destinations must be fixed by another trusted contract and use the same function. Failed checks supply no successful delivery result. A post-write mutation is detected; the prototype claims no concurrent filesystem transaction or rollback of an external effect.

The return value `local_inputs_pass` describes those local checks only. It grants no business permission and opens no attempt. Missing access produces a diagnostic while the dependent business step remains unopened. An optional same-revision check models one declared freshness rule; real actions require their own current-state and authority checks. Correct reproduction of an incorrectly selected section still passes mechanically. The guarantee is limited to trusted-contract preservation, not source truth, complete answers to arbitrary questions, authentication or business effectiveness.

P1–P4 exercise a fixture-local two-step Hauptprozess: committed body supplies selection and destination; preparation binds the request, produces source bytes/provenance, and opens the answer step only after local checks. Missing access leaves the real preparation entry active with a diagnostic. A declared retry opens answer attempt 002 on a new bound source request, rechecks the edited draft and preserves 001. The fixture harness checks Core validation, the complete declared input surfaces and the current attempt before actual delivery; request/provenance changes and added or removed files block output writes. The helper alone grants no Vorgang transition. The P1–P4 and N1–N16 cases live in [test_offer_walk.py](../../tests/test_offer_walk.py). The Q1 counterexample retains the distinction between a narrow explanation and the original full question; it carries no fresh-reader score.

## Reviewed correction case

The positioning regression in [test_offer_walk.py](../../tests/test_offer_walk.py) starts with a historical campaign source and a separately maintained current positioning source. A synthetic reviewed change repoints the Arbeitsschritt’s existing source binding. A new Vorgang uses the new Hauptprozess revision and current source; the old Vorgang reads its recorded source blob even after a working-tree edit. The old campaign remains usable for historical interpretation only. No actual customer approval, preference promotion or measured reduction in recurring mistakes is inferred.

Use the method’s single [Reviewed correction procedure](../../02_protocol/impacts-method.md#reviewed-correction) for this and other forms. The complementary handoff regression retains the gate’s declared report input: removing its producer mapping blocks the transition and preserves the prior Vorgang state. Byte checks alone do not establish that deleting a real review or formatting job preserves its business function.

## Discovery before acceleration

`run.py --discovery --keep PATH` retains the existing offer Vorgang plus a synthetic automation request, its consequential clarification and four deterministic daily-capacity scenarios. Preparation 6 → 18 with review fixed at 6 raises the review queue by 12 cases/day under the declared assumptions; reviewed capacity is only an upper bound on accepted output. Sensitivity includes review at 9 and demand at 4. The changed intervention controls new preparation and investigates the limiting review work, preserving quality and decision authority.

The note and computed scenarios use ordinary `grundlagen/` homes linked from the generated router. They are a separate conditional decision aid, not a retroactive input to the already bound offer. The case names the responsible decision role without inventing an actual person or approval. No observed customer acceptance, lead-time saving or reviewer-attention reduction is claimed. A real evaluation records the same population, acceptance, waiting, rework and attention before and after; excluding difficult cases cannot count as improvement.

## File fixtures

The [fixture files](fixtures/) own the byte-preserved synthetic payloads moved from `datenbezug.md`: domain model, source CSVs, excerpt, worked step, fixed DE/EN blanks, concrete inputs and filled output. The walk and linked-data tests read these files directly; protocol prose is no longer their fixture parser.
