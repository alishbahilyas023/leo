"""Test the private listener and the actual Opus codec without a WhatsApp account."""

import http.client
import json
import unittest
import wave
from io import BytesIO
from threading import Thread
from unittest.mock import Mock, patch

from integrations.whatsapp.audio import decode_note, encode_opus
from integrations.whatsapp.webhook import WhatsAppAssistant, make_server
from voice.microphone import VoiceError


class WhatsAppTests(unittest.TestCase):
    def test_real_opus_round_trip(self):
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(32_000))
        opus = encode_opus(buffer.getvalue())
        self.assertTrue(opus.startswith(b"OggS"))
        self.assertEqual(len(decode_note(opus)), 32_000)
        with self.assertRaises(VoiceError):
            decode_note(b"invalid audio")

    def test_voice_uses_english_whisper_and_returns_audio(self):
        service = WhatsAppAssistant(Mock())
        service.assistant = Mock(**{"ask.return_value": "This is the answer."})
        service.transcriber = Mock(**{"transcribe_pcm.return_value": "Hello"})
        with (
            patch("integrations.whatsapp.webhook.decode_note", return_value=b"pcm"),
            patch("integrations.whatsapp.webhook.synthesize_note", return_value=b"OggSreply") as tts,
        ):
            self.assertEqual(service.voice(b"note"), b"OggSreply")
        service.transcriber.transcribe_pcm.assert_called_once_with(b"pcm", "en", endpointed=True)
        tts.assert_called_once_with("This is the answer.")

    def test_webhook_requires_token_and_returns_matched_content_type(self):
        service = Mock(**{"text.return_value": "Hello", "voice.return_value": b"OggSreply"})
        with make_server("test-token", service) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                def send(path, media, body, token="test-token"):
                    request = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    try:
                        request.request("POST", path, body, {
                            "Authorization": f"Bearer {token}", "Content-Type": media,
                        })
                        with request.getresponse() as response:
                            return response.status, response.getheader("Content-Type"), response.read()
                    finally:
                        request.close()

                self.assertEqual(send("/v1/prompt", "application/json", b"{}", "bad")[0], 401)
                self.assertEqual(send("/v1/voice", "text/plain", b"voice")[0], 415)
                self.assertEqual(send("/v1/prompt", "application/json", b'{"prompt": ""}')[0], 400)
                status, media, body = send("/v1/prompt", "application/json", b'{"prompt": "Hi"}')
                self.assertEqual((status, media, json.loads(body)), (200, "application/json", {"reply": "Hello"}))
                self.assertEqual(send("/v1/voice", "audio/ogg", b"OggS"), (200, "audio/ogg; codecs=opus", b"OggSreply"))
            finally:
                server.shutdown()
                worker.join(timeout=3)
        service.text.assert_called_once_with("Hi")
        service.voice.assert_called_once_with(b"OggS")
