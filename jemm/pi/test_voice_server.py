"""
Pi voice server integration tests.
No real audio hardware, no whisper model, no Pi required.
Run from repo root: python -m pytest jemm/pi/test_voice_server.py -v
"""
import io
import os
import sys
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Provide a minimal stub so the import succeeds without installing whisper.
_whisper_stub = types.SimpleNamespace(load_model=MagicMock())
sys.modules.setdefault("whisper", _whisper_stub)

from fastapi.testclient import TestClient
from jemm.pi.voice_server import app, _validate_wav, _build_response


def fixture_wav(rate=16000, channels=1, width=2, frames=8000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00" * frames * channels * width)
    return buf.getvalue()


def engine_result(**overrides):
    base = {
        "request_id": "test-1",
        "mode": "demo",
        "source": "simulated",
        "status": "completed",
        "steps": [{"target": "living_room_lights", "operation": "on",
                   "state": {"state": "on"}, "confirmed": True}],
        "replayed": False,
        "reply": "Simulation. Living room lights is on.",
    }
    base.update(overrides)
    return base


class ValidateWavTests(unittest.TestCase):
    def test_valid_wav_passes(self):
        _validate_wav(fixture_wav())

    def test_wrong_rate_rejected(self):
        with self.assertRaises(ValueError):
            _validate_wav(fixture_wav(rate=48000))

    def test_stereo_rejected(self):
        with self.assertRaises(ValueError):
            _validate_wav(fixture_wav(channels=2))

    def test_8bit_rejected(self):
        with self.assertRaises(ValueError):
            _validate_wav(fixture_wav(width=1))

    def test_empty_rejected(self):
        with self.assertRaises(ValueError):
            _validate_wav(b"")

    def test_not_wav_rejected(self):
        with self.assertRaises(ValueError):
            _validate_wav(b"not a wav file")

    def test_zero_frames_rejected(self):
        with self.assertRaises(ValueError):
            _validate_wav(fixture_wav(frames=0))

    def test_too_long_rejected(self):
        # 240001 frames > 15 s at 16 kHz
        with self.assertRaises(ValueError):
            _validate_wav(fixture_wav(frames=240001))


class BuildResponseTests(unittest.TestCase):
    def test_fields_present(self):
        result = _build_response(engine_result(), "turn on the light", "test-1")
        for key in ("request_id", "transcript", "response", "source", "status", "action"):
            self.assertIn(key, result)

    def test_request_id_echoed(self):
        result = _build_response(engine_result(request_id="abc"), "hello", "abc")
        self.assertEqual(result["request_id"], "abc")

    def test_no_steps_gives_null_action(self):
        result = _build_response(engine_result(steps=[]), "hello", "x")
        self.assertIsNone(result["action"])

    def test_simulated_source_preserved(self):
        result = _build_response(engine_result(), "turn on the light", "x")
        self.assertEqual(result["source"], "simulated")

    def test_replayed_flag_forwarded(self):
        result = _build_response(engine_result(replayed=True), "turn on the light", "x")
        self.assertTrue(result["replayed"])


class PingEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_ping_returns_alive_and_service_name(self):
        with patch("jemm.pi.voice_server._engine", MagicMock(config=MagicMock(devices={}))):
            r = self.client.get("/ping")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "alive")
        self.assertEqual(body["service"], "jemm-voice-server")
        self.assertIn("asr", body)
        self.assertIn("ts", body)


class CommandEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def _mock_engine(self, result=None):
        engine = MagicMock()
        engine.handle = AsyncMock(return_value=result or engine_result())
        engine.config.devices = {"living_room_lights": MagicMock()}
        engine.store = MagicMock()
        return engine

    def test_text_command_routes_to_engine(self):
        engine = self._mock_engine()
        with patch("jemm.pi.voice_server._engine", engine):
            r = self.client.post("/command", json={"text": "turn on the light"},
                                 headers={"X-Request-ID": "demo-1"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["request_id"], "demo-1")
        self.assertEqual(body["transcript"], "turn on the light")
        engine.handle.assert_awaited_once_with("turn on the light", "demo-1")

    def test_empty_text_returns_400(self):
        with patch("jemm.pi.voice_server._engine", self._mock_engine()):
            r = self.client.post("/command", json={"text": ""})
        self.assertEqual(r.status_code, 400)

    def test_engine_value_error_returns_422(self):
        engine = self._mock_engine()
        engine.handle = AsyncMock(side_effect=ValueError("Unknown device"))
        with patch("jemm.pi.voice_server._engine", engine):
            r = self.client.post("/command", json={"text": "activate warp drive"})
        self.assertEqual(r.status_code, 422)

    def test_request_id_required_chars_enforced(self):
        with patch("jemm.pi.voice_server._engine", self._mock_engine()):
            r = self.client.post("/command", json={"text": "hello"},
                                 headers={"X-Request-ID": "bad id!"})
        self.assertEqual(r.status_code, 400)

    def test_token_auth_rejects_missing_token(self):
        with patch.dict(os.environ, {"HOME_BRAIN_VOICE_TOKEN": "secret"}):
            with patch("jemm.pi.voice_server._engine", self._mock_engine()):
                r = self.client.post("/command", json={"text": "hello"})
        self.assertEqual(r.status_code, 401)

    def test_token_auth_accepts_correct_token(self):
        with patch.dict(os.environ, {"HOME_BRAIN_VOICE_TOKEN": "secret"}):
            with patch("jemm.pi.voice_server._engine", self._mock_engine()):
                r = self.client.post("/command", json={"text": "hello"},
                                     headers={"Authorization": "Bearer secret",
                                              "X-Request-ID": "t1"})
        self.assertEqual(r.status_code, 200)


class TranscribeEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def _mock_engine(self):
        engine = MagicMock()
        engine.handle = AsyncMock(return_value=engine_result())
        engine.config.devices = {}
        return engine

    def test_returns_503_when_asr_unavailable(self):
        with patch("jemm.pi.voice_server._asr_available", False):
            with patch("jemm.pi.voice_server._engine", self._mock_engine()):
                r = self.client.post("/transcribe",
                                     files={"file": ("audio.wav", fixture_wav(), "audio/wav")})
        self.assertEqual(r.status_code, 503)

    def test_bad_wav_returns_400(self):
        with patch("jemm.pi.voice_server._asr_available", True):
            with patch("jemm.pi.voice_server._engine", self._mock_engine()):
                r = self.client.post("/transcribe",
                                     files={"file": ("audio.wav", b"not a wav", "audio/wav")})
        self.assertEqual(r.status_code, 400)

    def test_valid_wav_routes_through_engine_when_asr_available(self):
        engine = self._mock_engine()
        with patch("jemm.pi.voice_server._asr_available", True), \
             patch("jemm.pi.voice_server._transcribe", AsyncMock(return_value="turn on the light")), \
             patch("jemm.pi.voice_server._engine", engine):
            r = self.client.post("/transcribe",
                                 files={"file": ("audio.wav", fixture_wav(), "audio/wav")},
                                 headers={"X-Request-ID": "asr-1"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["transcript"], "turn on the light")
        self.assertEqual(body["request_id"], "asr-1")

    def test_diagnostic_placeholder_never_returned_as_transcript(self):
        # If _transcribe raises, server must return 503/422 not a placeholder string.
        engine = self._mock_engine()
        with patch("jemm.pi.voice_server._asr_available", True), \
             patch("jemm.pi.voice_server._transcribe", AsyncMock(side_effect=RuntimeError("ASR unavailable"))), \
             patch("jemm.pi.voice_server._engine", engine):
            r = self.client.post("/transcribe",
                                 files={"file": ("audio.wav", fixture_wav(), "audio/wav")})
        self.assertIn(r.status_code, (503, 422))
        body = r.json()
        # The transcript field must not appear with a diagnostic string.
        transcript = body.get("transcript", "")
        self.assertFalse(transcript.startswith("[whisper"))


if __name__ == "__main__":
    unittest.main()
