import numpy as np
from fastapi.testclient import TestClient

from backend.main import app
from backend.voice import FeedbackCandidate, FeedbackResult, quoted_feedback
from backend.voice_turns import TurnDetector


def test_detector_emits_turn_after_silence():
    detector = TurnDetector()
    quiet = bytes(640)
    speech = np.full(320, 4500, dtype="<i2").tobytes()
    assert all(detector.push(quiet) is None for _ in range(50))
    assert all(detector.push(speech) is None for _ in range(35))
    turns = [turn for _ in range(45) if (turn := detector.push(quiet)) is not None]
    assert len(turns) == 1 and speech in turns[0]
    assert detector.push(quiet) is None


def test_detector_ignores_short_click_and_limits_continuous_input():
    detector = TurnDetector()
    signal = np.full(320, 4500, dtype="<i2").tobytes()
    assert detector.push(signal) is None
    assert all(detector.push(bytes(640)) is None for _ in range(40))
    turn = next(result for _ in range(750) if (result := detector.push(signal)) is not None)
    assert len(turn) <= 2 * 16_000 * 14 + 640


def test_voice_is_opt_in_and_requires_operator(monkeypatch):
    import hashlib
    import json

    monkeypatch.delenv("VOICE_ENABLED", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("CHURN_API_KEYS", json.dumps({
        hashlib.sha256(key.encode()).hexdigest(): {"tenant": "t", "user": role, "role": role}
        for key, role in (("voice-operator", "operator"), ("voice-viewer", "viewer"))
    }))
    with TestClient(app) as client:
        assert client.post("/api/v1/voice/sessions").status_code == 401
        assert client.post("/api/v1/voice/sessions", headers={"Authorization": "Bearer voice-viewer"}).status_code == 403
        assert client.post("/api/v1/voice/sessions", headers={"Authorization": "Bearer voice-operator"}).status_code == 503


def test_voice_feedback_keeps_verbatim_unique_quotes_only():
    found = FeedbackCandidate(category="price_concern", quote="The monthly bill is too expensive.")
    invented = FeedbackCandidate(category="service_concern", quote="My service stopped working.")
    unrelated = FeedbackCandidate(category="service_concern", quote="What is my favorite color?")
    result = quoted_feedback(FeedbackResult(candidates=[found, invented, unrelated, found]), [found.quote, unrelated.quote])
    assert result.candidates == [found]
