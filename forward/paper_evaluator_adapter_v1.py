"""Controlled adapter from the existing Strategy V2 candidate journal to Paper lifecycle.

This is an explicitly invoked Paper-only runner. It does not modify the active
evaluator, its theoretical outcome cohort, RiskGate's live authority, or any
service/timer. An operator-supplied activation watermark prevents backfill.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

from .paper_lifecycle_bridge_v1 import (
    PaperLifecycleBridgeV1,
    PaperLifecycleResult,
    build_portfolio_exposure_check,
)
from .paper_position_ledger_v1 import PaperPositionLedgerV1
from .risk_gate_v1 import RiskCheck, RiskGateV1
from .risk_policy_v1 import RiskPolicyV1


@dataclass(frozen=True)
class PaperAdapterResult:
    candidate_event_id: str
    status: str
    reason_codes: tuple[str, ...]
    lifecycle: PaperLifecycleResult | None = None


def _aware_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("PAPER_ADAPTER_TIMESTAMP_INVALID")
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("PAPER_ADAPTER_TIMESTAMP_INVALID")
        return parsed.astimezone(timezone.utc)
    raise ValueError("PAPER_ADAPTER_TIMESTAMP_INVALID")


class PaperEvaluatorAdapterV1:
    """Consume only witnessed, eligible, post-watermark candidates.

    Open positions are advanced before new candidates. New fills require a
    fresh, verified portfolio check replacing—not supplementing—the existing
    proxy portfolio check in the exact eight-check RiskPolicyV1 contract.
    """

    def __init__(
        self,
        ledger: PaperPositionLedgerV1,
        bridge: PaperLifecycleBridgeV1,
        *,
        initial_equity: Any,
        activation_watermark: int,
    ):
        if not isinstance(ledger, PaperPositionLedgerV1):
            raise ValueError("PAPER_ADAPTER_LEDGER_INVALID")
        if bridge.ledger is not ledger:
            raise ValueError("PAPER_ADAPTER_LEDGER_BRIDGE_MISMATCH")
        if type(activation_watermark) is not int or activation_watermark <= 0:
            raise ValueError("EXPLICIT_PAPER_ACTIVATION_WATERMARK_REQUIRED")
        if bridge.activation_watermark != activation_watermark:
            raise ValueError("PAPER_ADAPTER_WATERMARK_MISMATCH")
        self.ledger = ledger
        self.bridge = bridge
        self.initial_equity = initial_equity
        self.activation_watermark = activation_watermark
        self.risk_gate = RiskGateV1(RiskPolicyV1())

    @staticmethod
    def _candidate_id(candidate: Mapping[str, Any]) -> str:
        value = candidate.get("candidate_event_id") or candidate.get("event_id")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("CANDIDATE_EVENT_ID_INVALID")
        return value.strip()

    def _actual_portfolio_check(
        self, candidate: Mapping[str, Any], bars: Sequence[Mapping[str, Any]],
        observed_at: datetime,
    ) -> tuple[RiskCheck | None, tuple[RiskCheck, ...], str | None]:
        evidence = candidate.get("gate_evidence")
        risk = evidence.get("risk") if isinstance(evidence, Mapping) else None
        raw_checks = risk.get("checks") if isinstance(risk, Mapping) else None
        if not isinstance(raw_checks, list):
            return None, (), "EXISTING_RISK_CHECKS_MISSING"
        checks: list[RiskCheck] = []
        for row in raw_checks:
            if not isinstance(row, Mapping):
                return None, (), "EXISTING_RISK_CHECK_INVALID"
            try:
                check_time = _aware_datetime(row["observed_at"])
                candidate_time = candidate.get("candidate_time")
                if (
                    type(candidate_time) is not int
                    or check_time > observed_at
                    or abs(check_time.timestamp() - candidate_time) > 60
                ):
                    return None, (), "CANDIDATE_RISK_EVIDENCE_TIME_MISMATCH_OR_FUTURE"
                checks.append(RiskCheck(
                    str(row["name"]), str(row["state"]), str(row["evidence_ref"]),
                    check_time,
                ))
            except (KeyError, TypeError, ValueError):
                return None, (), "EXISTING_RISK_CHECK_INVALID"
        if sum(check.name == "portfolio_exposure" for check in checks) != 1:
            return None, tuple(checks), "PORTFOLIO_RISK_CHECK_CARDINALITY_INVALID"

        latest = bars[-1] if bars else None
        marks = ({candidate.get("symbol"): latest.get("close")}
                 if isinstance(latest, Mapping) else {})
        snapshot = self.ledger.replay(
            initial_equity=self.initial_equity, mark_prices=marks,
            require_marks=True,
        )
        market_time = None
        if isinstance(latest, Mapping):
            try:
                market_time = datetime.fromtimestamp(
                    int(latest["close_time"]), timezone.utc
                )
            except (KeyError, TypeError, ValueError, OverflowError):
                market_time = None
        cfg = self.bridge.engine.config.get("portfolio_ledger", {})
        portfolio_check = build_portfolio_exposure_check(
            snapshot, observed_at=observed_at,
            market_data_observed_at=market_time,
            lifecycle_status="VERIFIED" if snapshot.status == "VERIFIED" else "BLOCKED",
            max_age_seconds=900,
            max_total_risk_fraction=cfg.get("max_total_risk_fraction", "0.005"),
            max_gross_exposure_fraction=cfg.get("max_gross_exposure_fraction", "1"),
        )
        replaced = tuple(
            portfolio_check if check.name == "portfolio_exposure" else check
            for check in checks
        )
        return portfolio_check, replaced, None

    def process(
        self,
        candidates: Sequence[Mapping[str, Any]],
        bars: Sequence[Mapping[str, Any]],
        *,
        observed_at: datetime,
    ) -> tuple[PaperAdapterResult, ...]:
        observed = _aware_datetime(observed_at)
        if not bars:
            return ()
        ordered_bars = tuple(sorted(bars, key=lambda row: int(row["open_time"])))
        results: list[PaperAdapterResult] = []
        snapshot = self.ledger.replay(
            initial_equity=self.initial_equity, mark_prices={}, require_marks=False,
        )
        if snapshot.status != "VERIFIED":
            return (PaperAdapterResult("*", "BLOCKED", ("PAPER_LEDGER_REPLAY_BLOCKED",)),)
        open_candidate_ids = {position.source_event_id for position in snapshot.open_positions}
        rows = [row for row in candidates if isinstance(row, Mapping)]
        def _sort_key(row):
            candidate_id = row.get("candidate_event_id") or row.get("event_id")
            try:
                candidate_time = int(row.get("candidate_time", 0))
            except (TypeError, ValueError, OverflowError):
                candidate_time = 0
            return (
                0 if isinstance(candidate_id, str) and candidate_id in open_candidate_ids else 1,
                candidate_time,
                str(candidate_id or ""),
            )
        rows.sort(key=_sort_key)
        for candidate in rows:
            try:
                candidate_id = self._candidate_id(candidate)
                candidate_time = candidate.get("candidate_time")
                if type(candidate_time) is not int:
                    continue
                if candidate_time < self.activation_watermark and candidate_id not in open_candidate_ids:
                    continue
                if candidate.get("source") != self.bridge.engine.config.get("scope", {}).get("source"):
                    results.append(PaperAdapterResult(candidate_id, "BLOCKED", ("PAPER_CANDIDATE_SCOPE_MISMATCH",)))
                    continue
                if candidate.get("symbol") != self.bridge.engine.config.get("scope", {}).get("symbol"):
                    results.append(PaperAdapterResult(candidate_id, "BLOCKED", ("PAPER_CANDIDATE_SCOPE_MISMATCH",)))
                    continue
                is_open_position = candidate_id in open_candidate_ids
                if not is_open_position:
                    if candidate.get("preapproval_paper_eligible") is not True:
                        continue
                    if candidate.get("execution_enabled") is not False or candidate.get("orders_placed") is not False:
                        results.append(PaperAdapterResult(candidate_id, "BLOCKED", ("PAPER_SAFETY_INVARIANT_NOT_CONFIRMED",)))
                        continue
                suffix = tuple(row for row in ordered_bars if int(row["open_time"]) >= candidate_time)
                if not suffix or int(suffix[0]["open_time"]) not in (candidate_time, candidate_time + 1):
                    results.append(PaperAdapterResult(candidate_id, "PENDING_NEXT_CLOSED_BAR", ("NEXT_BAR_NOT_YET_AVAILABLE",)))
                    continue

                paper_candidate = dict(candidate)
                paper_candidate.setdefault("timeframe", "15m")
                if not is_open_position:
                    portfolio_check, checks, error = self._actual_portfolio_check(
                        candidate, ordered_bars, observed,
                    )
                    if error:
                        results.append(PaperAdapterResult(candidate_id, "BLOCKED", (error,)))
                        continue
                    confirmation_state = (
                        candidate.get("gate_evidence", {}).get("confirmation", {}).get("state")
                        if isinstance(candidate.get("gate_evidence"), Mapping) else "UNKNOWN"
                    )
                    gate_result = self.risk_gate.evaluate(
                        observed_at=observed,
                        confirmation=SimpleNamespace(state=confirmation_state),
                        checks=checks,
                    )
                    if gate_result.state != "RISK_APPROVED":
                        results.append(PaperAdapterResult(
                            candidate_id, "RISK_REJECTED", gate_result.reason_codes,
                        ))
                        continue
                    gate_evidence = dict(paper_candidate.get("gate_evidence") or {})
                    risk_evidence = dict(gate_evidence.get("risk") or {})
                    risk_evidence.update({
                        "state": gate_result.state,
                        "reason_codes": list(gate_result.reason_codes),
                        "checks": [{
                            "name": check.name, "state": check.state,
                            "evidence_ref": check.evidence_ref,
                            "observed_at": check.observed_at.isoformat(),
                        } for check in gate_result.checks],
                    })
                    gate_evidence["risk"] = risk_evidence
                    paper_candidate["gate_evidence"] = gate_evidence

                lifecycle = self.bridge.process_candidate(paper_candidate, suffix)
                results.append(PaperAdapterResult(
                    candidate_id, lifecycle.status, lifecycle.reason_codes, lifecycle,
                ))
                if lifecycle.status in ("PAPER_POSITION_OPENED", "TRACKING"):
                    open_candidate_ids.add(candidate_id)
                elif lifecycle.status in ("PAPER_POSITION_CLOSED", "ALREADY_RESOLVED"):
                    open_candidate_ids.discard(candidate_id)
            except (KeyError, TypeError, ValueError, OverflowError):
                results.append(PaperAdapterResult("*", "BLOCKED", ("PAPER_ADAPTER_INPUT_INVALID",)))
        return tuple(results)
