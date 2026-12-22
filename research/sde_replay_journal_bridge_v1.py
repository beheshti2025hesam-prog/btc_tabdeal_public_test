"""SDE Wave02 legacy-event to Journal v1 bridge.

The bridge consumes only complete, source-site gate traces emitted by the SDE
adapter. It never infers a gate result from reason text and never changes the
strategy's candidate/entry/outcome decisions.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from research.historical_replay_journal_validator_v1 import candidate_occurrence_key_v1
from research.sde_blackbox_replay_adapter_v1 import SDE_JOURNAL_GATE_MANIFEST_V1
from research.historical_replay_journal_writer_v1 import ReplayJournalWriterV1, JournalWriterError


class SDEJournalBridgeError(ValueError):
    """Raised when source events cannot be mapped losslessly to Journal lifecycles."""


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise SDEJournalBridgeError(code)


def _epoch_ms(value: Any, code: str) -> int:
    _need(type(value) is int and value >= 0, code)
    return value * 1000


def write_sde_wave02_events_to_journal_v1(
    *,
    events: Sequence[Mapping[str, Any]],
    writer: ReplayJournalWriterV1,
    expected_selected_count: int,
    expected_selection_manifest_sha256: str,
    expected_split_id: str,
    market_ref: Mapping[str, Any] | None = None,
) -> dict[str, int]:
    """Normalize every selected SDE decision into exactly one Journal lifecycle.

    The occurrence key is recomputed from run/source fields. Legacy strategy
    candidate_event_id is retained only as provenance. SDE's currently conflated
    split/data-end censor reason is represented as CENSOR reason OTHER while the
    original reason is preserved verbatim in source provenance.
    """
    _need(isinstance(events, Sequence) and not isinstance(events, (str, bytes)),
          "SDE_JOURNAL_EVENTS_INVALID")
    _need(type(expected_selected_count) is int and expected_selected_count >= 0,
          "SDE_JOURNAL_EXPECTED_COUNT_INVALID")
    _need(isinstance(expected_selection_manifest_sha256, str)
          and len(expected_selection_manifest_sha256) == 64,
          "SDE_JOURNAL_SELECTION_MANIFEST_SHA_INVALID")
    _need(writer.gate_manifest == SDE_JOURNAL_GATE_MANIFEST_V1,
          "SDE_JOURNAL_GATE_MANIFEST_MISMATCH")

    _need(isinstance(expected_split_id, str) and expected_split_id, "SDE_JOURNAL_SPLIT_ID_REQUIRED")
    run_metadata = writer.records[0]["payload"].get("run_metadata", {})
    _need(isinstance(run_metadata, Mapping), "SDE_JOURNAL_RUN_METADATA_REQUIRED")
    dataset_digest = run_metadata.get("dataset_manifest_sha256")
    _need(isinstance(dataset_digest, str) and len(dataset_digest) == 64, "SDE_JOURNAL_DATASET_MANIFEST_SHA_REQUIRED")
    _need(run_metadata.get("evaluation_selection_manifest_sha256") == expected_selection_manifest_sha256, "SDE_JOURNAL_RUN_SELECTION_MANIFEST_MISMATCH")
    _need(run_metadata.get("split_id") == expected_split_id, "SDE_JOURNAL_RUN_SPLIT_ID_MISMATCH")
    split_policy = writer.run_manifest.get("split_exit_close_policy")
    _need(isinstance(split_policy, Mapping) and split_policy.get("policy_id") == "ALLOW_EXIT_CANDLE_CLOSE_EQUAL_TO_SPLIT_END_V1" and split_policy.get("timeframe_seconds") == 14_400, "SDE_JOURNAL_OPTION_A_SPLIT_POLICY_REQUIRED")
    policy_splits = split_policy.get("splits")
    _need(isinstance(policy_splits, list) and any(isinstance(x, Mapping) and x.get("split_id") == expected_split_id for x in policy_splits), "SDE_JOURNAL_SPLIT_NOT_IN_OPTION_A_MANIFEST")
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for event in events:
        _need(isinstance(event, Mapping), "SDE_JOURNAL_EVENT_NOT_OBJECT")
        key = event.get("candidate_occurrence_key")
        _need(isinstance(key, str) and len(key) == 64, "SDE_JOURNAL_OCCURRENCE_KEY_REQUIRED")
        grouped[key].append(event)

    _need(len(grouped) == expected_selected_count, "SDE_JOURNAL_SELECTED_COVERAGE_MISMATCH")
    ordinals: list[int] = []
    summary = {"NO_TRADE": 0, "REJECTED": 0, "ENTERED": 0, "RESOLVED": 0, "CENSORED": 0}

    for occurrence_key, rows in grouped.items():
        first = rows[0]
        decision_candle_id = first.get("decision_candle_id")
        ordinal = first.get("evaluation_ordinal")
        selection_sha = first.get("evaluation_selection_manifest_sha256")
        _need(isinstance(decision_candle_id, str) and decision_candle_id.isdigit(),
              "SDE_JOURNAL_DECISION_CANDLE_ID_INVALID")
        _need(type(ordinal) is int and ordinal >= 0, "SDE_JOURNAL_ORDINAL_INVALID")
        ordinals.append(ordinal)
        _need(selection_sha == expected_selection_manifest_sha256,
              "SDE_JOURNAL_SELECTION_MANIFEST_MISMATCH")
        expected_key = candidate_occurrence_key_v1(
            run_id=writer.run_id, adapter_id="sde_wave02_v2",
            adapter_version="sde_wave02_v2",
            decision_candle_id=decision_candle_id, evaluation_ordinal=ordinal,
        )
        _need(occurrence_key == expected_key, "SDE_JOURNAL_OCCURRENCE_KEY_RECOMPUTE_MISMATCH")

        for event in rows:
            _need(event.get("candidate_occurrence_key") == occurrence_key,
                  "SDE_JOURNAL_OCCURRENCE_GROUP_MISMATCH")
            _need(event.get("decision_candle_id") == decision_candle_id
                  and event.get("evaluation_ordinal") == ordinal,
                  "SDE_JOURNAL_OCCURRENCE_FIELDS_MISMATCH")
            _need(event.get("evaluation_selection_manifest_sha256") == selection_sha,
                  "SDE_JOURNAL_SELECTION_HASH_GROUP_MISMATCH")
            _need(event.get("gate_trace") == first.get("gate_trace"),
                  "SDE_JOURNAL_GATE_TRACE_GROUP_MISMATCH")
            _need(event.get("split_id") == first.get("split_id") == expected_split_id,
                  "SDE_JOURNAL_SPLIT_GROUP_MISMATCH")

        trace = first.get("gate_trace")
        _need(isinstance(trace, list) and len(trace) == len(SDE_JOURNAL_GATE_MANIFEST_V1),
              "SDE_JOURNAL_GATE_TRACE_INCOMPLETE")
        _need([g.get("gate_id") for g in trace] ==
              [g["gate_id"] for g in SDE_JOURNAL_GATE_MANIFEST_V1],
              "SDE_JOURNAL_GATE_TRACE_ORDER_INVALID")

        event_types = [event.get("event_type") for event in rows]
        decision_events = [e for e in rows if e.get("event_type") in {"NO_TRADE", "REJECTED", "CANDIDATE"}]
        _need(len(decision_events) == 1, "SDE_JOURNAL_DECISION_EVENT_CARDINALITY")
        decision = decision_events[0]
        decision_time = _epoch_ms(decision.get("event_time"), "SDE_JOURNAL_DECISION_TIME_INVALID")

        common_source = {
            "adapter_id": "sde_wave02_v2",
            "adapter_version": "sde_wave02_v2",
            "decision_candle_id": decision_candle_id,
            "evaluation_ordinal": ordinal,
            "candidate_occurrence_key": occurrence_key,
            "evaluation_selection_manifest_sha256": selection_sha,
            "source_timestamp_unit": "epoch_seconds",
            "source_timeframe": "4h",
            "legacy_candidate_event_id": decision.get("candidate_event_id"),
        }
        observed = {
            "decision_candle_id": decision_candle_id,
            "evaluation_ordinal": ordinal,
            "market_regime": decision.get("market_regime"),
            "hypothesis_id": decision.get("hypothesis_id"),
            "direction": decision.get("direction"),
            "decision_window_sha256": decision.get("decision_window_sha256"),
            "legacy_event_type": decision.get("event_type"),
        }
        source_ref = {
            **common_source,
            "legacy_event_types": event_types,
        }
        decision_ref = {
            "legacy_event_type": decision.get("event_type"),
            "legacy_reason_code": decision.get("reason_code"),
            "hypothesis_id": decision.get("hypothesis_id"),
        }
        gates = [
            {
                "gate_id": row["gate_id"], "status": row["status"],
                "reason_codes": list(row.get("reason_codes", [])),
                "evidence_refs": list(row.get("evidence_refs", [])),
                **({"not_evaluated_reason": row["not_evaluated_reason"]}
                   if row.get("status") == "NOT_EVALUATED" else {}),
            }
            for row in trace
        ]

        if decision["event_type"] in {"NO_TRADE", "REJECTED"}:
            _need(len(rows) == 1, "SDE_JOURNAL_NON_ENTRY_EVENT_HAS_EXTRA_ROWS")
            disposition = "NO_TRADE" if decision["event_type"] == "NO_TRADE" else "REJECTED"
            terminal_type = "CLOSED_NO_ENTRY"
            terminal_payload = {
                "reason_codes": [str(decision.get("reason_code") or "SDE_NO_TRADE")],
                "legacy_event_type": decision["event_type"],
            }
            summary[disposition] += 1
            entry = None
        else:
            candidates = [e for e in rows if e.get("event_type") == "CANDIDATE"]
            entries = [e for e in rows if e.get("event_type") == "ENTRY"]
            resolved = [e for e in rows if e.get("event_type") == "RESOLVED"]
            censored = [e for e in rows if e.get("event_type") == "CENSORED"]
            _need(len(candidates) == 1 and len(entries) == 1,
                  "SDE_JOURNAL_ENTRY_LIFECYCLE_CARDINALITY")
            _need(len(resolved) + len(censored) == 1,
                  "SDE_JOURNAL_TERMINAL_CARDINALITY")
            entry_event = entries[0]
            entry = {
                "entry_time_ms": _epoch_ms(entry_event.get("event_time"),
                                           "SDE_JOURNAL_ENTRY_TIME_INVALID"),
                "record": {
                    "source_event_type": "ENTRY",
                    "source_timestamp_value": entry_event.get("event_time"),
                    "source_timestamp_unit": "epoch_seconds",
                    "entry_price_float": entry_event.get("entry_price"),
                    "stop_loss_float": entry_event.get("stop_loss"),
                    "take_profit_float": entry_event.get("take_profit"),
                    "numeric_source_representation": "BINARY_FLOAT; RAW_DECIMAL_LEXEME_UNAVAILABLE",
                },
            }
            disposition = "ENTRY_AUTHORIZED"
            summary["ENTERED"] += 1
            if resolved:
                terminal = resolved[0]
                terminal_type = "EXIT_RESOLVED"
                terminal_payload = {
                    "event_time_ms": _epoch_ms(terminal.get("event_time"),
                                               "SDE_JOURNAL_EXIT_OPEN_TIME_INVALID"),
                    "split_id": terminal.get("split_id"),
                    "exit_close_time_ms": _epoch_ms(terminal.get("exit_time"),
                                                    "SDE_JOURNAL_EXIT_CLOSE_TIME_INVALID"),
                    "exit_reason": terminal.get("exit_reason"),
                    "exit_price_float": terminal.get("exit_price"),
                    "gross_r": terminal.get("gross_r"),
                    "costs_verified": terminal.get("costs_verified", False),
                }
                summary["RESOLVED"] += 1
            else:
                terminal = censored[0]
                terminal_type = "CENSORED"
                terminal_payload = {
                    "event_time_ms": _epoch_ms(terminal.get("event_time"),
                                               "SDE_JOURNAL_CENSOR_TIME_INVALID"),
                    "reason_code": "OTHER",
                    "legacy_reason_code": terminal.get("reason_code"),
                    "legacy_censor_cause": "SPLIT_OR_DATA_END_CONFLATED",
                }
                summary["CENSORED"] += 1
                completion_event_times.append(terminal["event_time"])

        writer.record_candidate(
            candidate_event_id=f"occ:v1:{occurrence_key}",
            event_time_ms=decision_time,
            observed_facts=observed,
            disposition=disposition,
            gates=gates,
            terminal_type=terminal_type,
            terminal_payload=terminal_payload,
            market_ref=market_ref,
            source_ref=source_ref,
            decision_ref=decision_ref,
            provenance={
                "source_timestamp_value": int(decision_candle_id),
                "source_timestamp_unit": "epoch_seconds",
                "source_timeframe": "4h",
                "raw_decimal_lexemes_available": False,
            },
            entry=entry,
        )

    _need(sorted(ordinals) == list(range(expected_selected_count)),
          "SDE_JOURNAL_ORDINAL_COVERAGE_INVALID")
    return {
        "selected_decisions": len(grouped),
        "no_trade": summary["NO_TRADE"],
        "rejected": summary["REJECTED"],
        "entered": summary["ENTERED"],
        "resolved": summary["RESOLVED"],
        "censored": summary["CENSORED"],
    }
