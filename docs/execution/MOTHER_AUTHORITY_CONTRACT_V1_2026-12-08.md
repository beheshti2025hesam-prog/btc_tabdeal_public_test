# Mother Authority Contract v1 — 2026-12-08

**Status:** isolated implementation candidate; Draft/HOLD.  
**Scope:** final adjudication of a family Candidate against the legacy Strategy Proposal in the live-data Mother runtime.  
**Policy:** no threshold, strategy score, family eligibility, Confirmation rule, Risk rule, or execution authority is changed by this contract.

## Binding rules

1. **Mother is the sole final arbiter.** Specialist outputs, Consensus, family Candidates, and legacy Proposals are evidence; none is a command to execute.
2. **Candidate is not a Proposal.** A selected family Candidate is signal evidence. It must not silently replace the legacy Strategy Proposal, and the two directions must remain separately observable.
3. **Candidate and Proposal disagree:** if both are directional and one is LONG while the other is SHORT, Mother records both, emits `MOTHER_CANDIDATE_PROPOSAL_CONFLICT`, and forces `NO_TRADE / NONE`. No directional selection is inferred from either side.
4. **Candidate without a directional Proposal:** the Candidate cannot promote itself to a final decision. Existing final gates remain authoritative; current behavior stays fail-closed.
5. **Proposal without a Candidate:** the legacy Proposal remains visible as evidence but cannot bypass Mother’s final gates. Missing Candidate is not silently synthesized.
6. **Aligned Candidate and Proposal:** alignment is necessary evidence only; it is not sufficient approval. Structure, Confirmation, Risk, data quality, and all existing safety gates remain mandatory.
7. **No authority expansion:** `execution_enabled=false`, `orders_placed=false`; no Paper/Live activation, order, leverage, or policy mutation is permitted.

## Evidence and anti-regression requirements

- Preserve Candidate and Proposal separately in the decision payload and journal evidence.
- Include contract version, both directions, conflict flag, policy, and final decision in the Mother authority evidence hash.
- Missing, malformed, or conflicting evidence must never be repaired by guessing.
- Do not relax Range/Trend thresholds to manufacture Candidates or test passes.
- This contract does not claim deterministic Journal Replay is complete. Replay must independently validate immutable evidence references and reproduce the complete canonical decision/reason set; until that gate passes, the integrated PR remains Draft/HOLD.

## Covered adversarial vectors

- Candidate LONG / Proposal SHORT.
- Candidate SHORT / Proposal LONG.
- Candidate LONG / Proposal NO_TRADE.
- Candidate absent / Proposal SHORT.
- Candidate and Proposal aligned.
- Candidate absent / Proposal NO_TRADE.

The tests assert that the current final gate remains `NO_TRADE` in every vector and that only a directional disagreement adds the explicit conflict reason. This records the current conservative authority boundary; it does not authorize a future directional result.
