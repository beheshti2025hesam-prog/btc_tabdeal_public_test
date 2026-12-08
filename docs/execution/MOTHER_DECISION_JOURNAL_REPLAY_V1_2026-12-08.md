# Mother Decision Journal Replay v1 — 2026-12-08

**Status:** isolated implementation candidate; Draft/HOLD.  
**Purpose:** verify one append-only Mother journal event and deterministically reconstruct the v1 authority outcome from the event's complete stored evidence envelope.

## Contract

- The writer hashes the complete `gate_evidence` object as `gate_evidence_sha256`.
- It then hashes the complete event (including the evidence hash) as `event_sha256`.
- Replay recomputes both hashes before interpreting any decision fields.
- Replay requires exactly one Decision stage with the versioned Mother authority contract and rejects malformed Candidate/Proposal evidence.
- The journal writer preserves top-level Mother reason codes; replay reconstructs the exact first-seen canonical union across Mother, Consensus, Proposal, family lane, and all stages, then compares it with both `reason_codes` and `gate_reasons` plus the `no_trade_reason` projection.
- The orchestration audit digest includes the full Mother authority object, not only its evidence reference.
- Candidate and Proposal directions are independently reconstructed from the stored family lane and strategy proposal.
- Conflict classification and the mandatory `MOTHER_CANDIDATE_PROPOSAL_CONFLICT` reason are recomputed, not trusted from a summary flag.
- Missing, altered, malformed, or unsupported evidence returns `UNVERIFIABLE`; it never guesses or repairs missing data.
- A Candidate/Proposal directional conflict must reproduce `NO_TRADE / NONE`.
- The Decision specialist's local direction is distinguished from the final Mother orchestrator decision. Mother may preserve a local LONG/SHORT in the Decision-stage evidence while a downstream Confirmation/Risk/consensus veto makes the journal's final decision `NO_TRADE`.
- A directional final result is verifiable only when it matches both the Decision specialist's authority result and the legacy Proposal, Mother consensus agrees, and every required stage is recorded as passed (`data_quality`, `market_structure`, `signal`, `confirmation`, `risk`, `decision`, `evaluation`). Candidate evidence can never promote or reverse the Proposal.
- In every case, execution and orders remain disabled.

## Scope limitation

This replay proves deterministic reconstruction of the stored Mother authority decision and its recorded gate-evidence envelope. It does **not** regenerate raw market candles or recompute technical indicators from hashes alone. That stronger data-to-decision replay requires immutable source payloads to be addressable and independently retrievable by their hashes. No Paper/Live authority or order is enabled by this verifier.
