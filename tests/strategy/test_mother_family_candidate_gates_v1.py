from datetime import datetime, timezone
from types import SimpleNamespace

import forward.mother_family_candidate_gates_v1 as gates


STAMP = datetime(2026, 12, 20, 8, 30, tzinfo=timezone.utc)
HASH = "a" * 64
MANIFEST = "b" * 64


class _FakeGate:
    ready = True
    status = "READY"
    reason_codes = []

    def evaluate(self, **kwargs):
        self.kwargs = kwargs
        return self

    def as_dict(self):
        return {
            "ready": self.ready,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "execution_enabled": False,
            "orders_placed": False,
        }


def _inputs():
    candidate = {
        "state": "CANDIDATE",
        "direction": "LONG",
        "result_sha256": HASH,
        "geometry": {"entry": 100.0, "stop_loss": 90.0, "take_profit": 130.0, "rr": 3.0},
    }
    batch = {
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "input_manifest_sha256": MANIFEST,
    }
    data = {
        "source": "gateio_public_spot", "symbol": "BTC_USDT",
        "timeframes": {
            tf: [{"close_time": int(STAMP.timestamp())}]
            for tf in ("15m", "1h", "4h")
        },
    }
    structure = {"status": "OBSERVED", "regime": "UPTREND"}
    precision = {"status": "READY"}
    recovery = {"status": "VERIFIED"}
    return candidate, batch, data, structure, precision, recovery


def test_family_confirmation_and_risk_are_evaluated_against_exact_candidate(monkeypatch, tmp_path):
    captured = {}
    class _Confirmation:
        state = "CONFIRMED_LONG"
        reason_codes = ()
        checks = [SimpleNamespace(name="direction", state="PASS", evidence_ref="structure:sha256:x")]
    class _Risk:
        state = "RISK_APPROVED"
        reason_codes = ()
        checks = [SimpleNamespace(name="risk", state="PASS", evidence_ref="risk:sha256:y")]
    monkeypatch.setattr(
        gates, "evaluate_confirmation_evidence",
        lambda **kw: (captured.update(proposal=kw["proposal"]) or {"confirmation": _Confirmation()}),
    )
    monkeypatch.setattr(
        gates, "evaluate_risk_evidence",
        lambda **kw: (captured.update(risk_confirmation=kw["confirmation"]) or {"risk": _Risk()}),
    )
    fake_gate = _FakeGate()
    monkeypatch.setattr(gates, "PaperExecutionGateV1", lambda: fake_gate)
    candidate, batch, data, structure, precision, recovery = _inputs()

    result = gates.evaluate_family_candidate_gates_v1(
        candidate=candidate, batch=batch, data=data, structure=structure,
        precision=precision, recovery=recovery, root=tmp_path,
        news_context={"status": "READY", "veto_flags": []}, observed_at=STAMP,
    )

    assert captured["proposal"].direction == "LONG"
    assert captured["proposal"].entry == 100.0
    assert captured["risk_confirmation"].state == "CONFIRMED_LONG"
    assert result["confirmation"]["candidate_result_sha256"] == HASH
    assert result["risk"]["candidate_result_sha256"] == HASH
    assert result["confirmation"]["input_manifest_sha256"] == MANIFEST
    assert result["risk"]["input_manifest_sha256"] == MANIFEST
    assert result["paper_execution_gate"]["ready"] is True
    assert fake_gate.kwargs["proposal_decision"] == "LONG"
    assert fake_gate.kwargs["confirmation_state"] == "CONFIRMED_LONG"
    assert fake_gate.kwargs["risk_state"] == "RISK_APPROVED"


def test_news_veto_is_applied_before_candidate_risk_evaluation(monkeypatch, tmp_path):
    class _Confirmation:
        state = "CONFIRMED_LONG"
        reason_codes = ()
        checks = []
    class _Risk:
        state = "RISK_APPROVED"
        reason_codes = ()
        checks = []
    seen = {}
    monkeypatch.setattr(
        gates, "evaluate_confirmation_evidence",
        lambda **kw: {"confirmation": _Confirmation()},
    )
    monkeypatch.setattr(
        gates, "evaluate_risk_evidence",
        lambda **kw: (seen.update(state=kw["confirmation"].state) or {"risk": _Risk()}),
    )
    monkeypatch.setattr(gates, "PaperExecutionGateV1", lambda: _FakeGate())
    candidate, batch, data, structure, precision, recovery = _inputs()

    result = gates.evaluate_family_candidate_gates_v1(
        candidate=candidate, batch=batch, data=data, structure=structure,
        precision=precision, recovery=recovery, root=tmp_path,
        news_context={"status": "READY", "veto_flags": ["HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION"]},
        observed_at=STAMP,
    )

    assert seen["state"] == "UNCONFIRMED"
    assert result["confirmation"]["upstream_state"] == "UNCONFIRMED"
    assert result["risk"]["upstream_state"] == "RISK_REJECTED"
    assert "HIGH_IMPACT_NEWS_REQUIRES_CONFIRMATION" in result["confirmation"]["reason_codes"]


def test_paper_gate_requires_candidate_direction_and_closed_market_evidence(monkeypatch, tmp_path):
    fake_gate = _FakeGate()
    fake_gate.ready = False
    fake_gate.status = "BLOCKED"
    fake_gate.reason_codes = ["RECOVERY_NOT_VERIFIED"]
    monkeypatch.setattr(gates, "PaperExecutionGateV1", lambda: fake_gate)
    candidate, batch, data, structure, precision, recovery = _inputs()

    result = gates.evaluate_paper_gate_for_direction_v1(
        root=tmp_path, data=data, structure=structure, precision=precision,
        recovery={"status": "BLOCKED"}, observed_at=STAMP, direction="SHORT",
        confirmation_state="CONFIRMED_SHORT", risk_state="RISK_APPROVED",
    )

    assert result["ready"] is False
    assert fake_gate.kwargs["proposal_decision"] == "SHORT"
    assert fake_gate.kwargs["recovery_safe"] is False
    assert fake_gate.kwargs["execution_enabled"] is False
