"""Client contracts and failure handling; never uses real audio hardware or AI."""
import contextlib
import io
import json
import struct
import sys
import types
import unittest
from unittest.mock import Mock, patch
import wave

import httpx
from jemm.windows import audio_client as audio


def fixture_wav(rate=16000, channels=1, width=2, frames=8000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((channels, width, rate, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00" * frames * channels * width)
    return buffer.getvalue()


def reply(**extra):
    return {"transcript": "turn on the light", "response": "The light is on.",
            "source": "simulated", "action": {"status": "simulated"}, **extra}


class WindowsClientTests(unittest.TestCase):
    def test_endpoint_rejects_cloud_credentials_and_redirect_parameters(self):
        for value in ["https://example.com", "http://8.8.8.8", "file:///tmp/a", "http://u:p@localhost",
                      "http://localhost?secret=1", "http://localhost/x", "http://localhost:0"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                audio.local_endpoint(value)
        self.assertEqual(audio.local_endpoint("http://192.168.4.8:8765/"), "http://192.168.4.8:8765")
        self.assertEqual(audio.local_endpoint("http://[::1]:8765"), "http://[::1]:8765")

    def test_audio_format_duration_and_truncation_validated_before_upload(self):
        self.assertEqual(audio.validate_wav(fixture_wav()), fixture_wav())
        bad = [b"not wav", fixture_wav(rate=48000), fixture_wav(channels=2),
               fixture_wav(width=1), fixture_wav(frames=0), fixture_wav(frames=240001), fixture_wav()[:-2]]
        for value in bad:
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                audio.validate_wav(value)
        # A tiny payload claiming a huge frame count must not allocate that count.
        forged = bytearray(fixture_wav())
        struct.pack_into("<I", forged, 40, 0x7ffffffe)
        with self.assertRaises(ValueError):
            audio.validate_wav(bytes(forged))

    def test_capture_has_correct_format_and_overflow_discards_recording(self):
        stream = Mock()
        stream.__enter__ = Mock(return_value=stream)
        stream.__exit__ = Mock(return_value=False)
        stream.read.side_effect = lambda frames: (b"\x00\x00" * frames, False)
        sd = types.SimpleNamespace(RawInputStream=Mock(return_value=stream))
        with patch.dict(sys.modules, sounddevice=sd), contextlib.redirect_stdout(io.StringIO()):
            result = audio.record(.5, device=7)
        audio.validate_wav(result)
        self.assertEqual(len(result), 16044)
        self.assertEqual(sd.RawInputStream.call_args.kwargs["device"], 7)
        stream.read.side_effect = lambda frames: (b"\x00\x00" * frames, True)
        with patch.dict(sys.modules, sounddevice=sd), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
            audio.record(.5)

    def test_replay_reports_output_underflow(self):
        stream = Mock()
        stream.__enter__ = Mock(return_value=stream)
        stream.__exit__ = Mock(return_value=False)
        stream.write.return_value = True
        sd = types.SimpleNamespace(RawOutputStream=Mock(return_value=stream))
        with patch.dict(sys.modules, sounddevice=sd), self.assertRaises(RuntimeError):
            audio.play_recording(fixture_wav(), device=8)

    def test_multipart_upload_carries_wav_and_request_identity(self):
        requests = []
        def respond(request):
            requests.append(request)
            return httpx.Response(200, json=reply())
        with httpx.Client(base_url=audio.PI_DEFAULT, transport=httpx.MockTransport(respond)) as client:
            result = audio.send_audio(client, fixture_wav(), "demo-1")
        request = requests[0]
        self.assertEqual(request.url.path, "/transcribe")
        self.assertEqual(request.headers["X-Request-ID"], "demo-1")
        self.assertIn("multipart/form-data", request.headers["content-type"])
        self.assertIn(b'name="file"; filename="audio.wav"', request.content)
        self.assertIn(fixture_wav(), request.content)
        self.assertTrue(audio.spoken_reply(result).startswith("Simulation."))

    def test_http_failure_redirect_and_oversized_response_never_look_successful(self):
        for response in [httpx.Response(503, json={"detail":"ASR unavailable"}),
                         httpx.Response(302, headers={"Location":"https://example.com"}),
                         httpx.Response(200, content=b"x" * 65537),
                         httpx.Response(200, json=[]), httpx.Response(200, content=b"bad json")]:
            seen = []
            def respond(request):
                seen.append(request)
                return response
            with self.subTest(status=response.status_code), httpx.Client(
                    base_url=audio.PI_DEFAULT, transport=httpx.MockTransport(respond), follow_redirects=False) as client:
                with self.assertRaises((ValueError, httpx.HTTPStatusError)):
                    audio.request_json(client, "GET", "/ping")
            self.assertEqual(len(seen), 1)

    def test_timeout_is_not_retried(self):
        seen = []
        def respond(request):
            seen.append(request)
            raise httpx.ReadTimeout("fixture timeout")
        with httpx.Client(base_url=audio.PI_DEFAULT, transport=httpx.MockTransport(respond)) as client:
            with self.assertRaises(httpx.ReadTimeout):
                audio.send_text(client, "turn on the light", "demo-2")
        self.assertEqual(len(seen), 1)

    def test_asr_diagnostics_unconfirmed_actions_and_unlabeled_devices_are_rejected(self):
        for value in [reply(transcript="[whisper not installed — text mode only]"),
                      reply(transcript="[transcription error: fixture]"), reply(transcript=""),
                      reply(status="unconfirmed"), reply(source=None, action={"status":"sent"})]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                audio.spoken_reply(value)
        # Legacy server labels actions internally; prefix is still spoken.
        self.assertTrue(audio.spoken_reply(reply(source=None)).startswith("Simulation."))

    def test_tts_treats_server_text_as_stdin_not_powershell_code(self):
        text = 'Hello "); Start-Process calc; # $(whoami) — Venu'
        with patch.object(audio.sys, "platform", "win32"), patch.object(audio.subprocess, "run") as run:
            audio.speak(text)
        args, kwargs = run.call_args
        self.assertEqual(kwargs["input"], text.encode("utf-8"))
        self.assertNotIn(text, " ".join(args[0]))
        self.assertTrue(kwargs["check"])
        self.assertEqual(kwargs["timeout"], 60)
        self.assertNotIn("shell", kwargs)

    def test_mic_failure_does_not_fall_back_to_typed_command(self):
        def respond(request):
            return httpx.Response(200, json={"status":"alive", "service":"jemm-voice-server"})
        client = httpx.Client(base_url=audio.PI_DEFAULT, transport=httpx.MockTransport(respond))
        with patch.object(audio.httpx, "Client", return_value=client), patch("builtins.input", return_value=""), \
                patch.object(audio, "record", side_effect=RuntimeError("Mic missing")), \
                patch.object(audio, "send_text") as text, patch.object(audio, "speak") as speak, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(audio.main([]), 1)
        text.assert_not_called()
        speak.assert_not_called()

    def test_explicit_text_software_check_bypasses_audio_and_preserves_id(self):
        seen = []
        def respond(request):
            seen.append(request)
            if request.url.path == "/ping":
                return httpx.Response(200, json={"status":"alive", "service":"jemm-voice-server"})
            return httpx.Response(200, json=reply(request_id="test-4"))
        client = httpx.Client(base_url=audio.PI_DEFAULT, transport=httpx.MockTransport(respond))
        with patch.object(audio.httpx, "Client", return_value=client), patch.object(audio, "record") as mic, \
                patch.object(audio, "speak") as speak, contextlib.redirect_stdout(io.StringIO()) as output:
            result = audio.main(["--text", "turn on the light", "--no-speak", "--request-id", "test-4"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(seen[1].content), {"text":"turn on the light"})
        self.assertEqual(seen[1].headers["X-Request-ID"], "test-4")
        self.assertIn("TEXT TEST", output.getvalue())
        mic.assert_not_called()
        speak.assert_not_called()

    def test_wrong_service_or_mismatched_id_is_not_spoken(self):
        for health, result in [({"status":"alive", "service":"other-service"}, reply()),
                               ({"status":"alive", "service":"jemm-voice-server"}, reply(request_id="wrong"))]:
            def respond(request):
                return httpx.Response(200, json=health if request.url.path == "/ping" else result)
            client = httpx.Client(base_url=audio.PI_DEFAULT, transport=httpx.MockTransport(respond))
            with patch.object(audio.httpx, "Client", return_value=client), patch.object(audio, "speak") as speak, \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(audio.main(["--text", "hello", "--request-id", "id-5"]), 1)
            speak.assert_not_called()


if __name__ == "__main__":
    unittest.main()
