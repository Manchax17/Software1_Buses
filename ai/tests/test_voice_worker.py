import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from ai import voice_worker as module


class VoiceWorkerTests(unittest.TestCase):
    def setUp(self):
        self.lab = module.serve(0, 'a'*64, Path('unused'), 'small', 'es_MX-ald-medium')
        self.thread = threading.Thread(target=self.lab.serve_forever)
        self.thread.start()
        self.addCleanup(self.close)
        self.auth = {'Authorization':'Bearer '+'a'*64}

    def close(self):
        self.lab.shutdown()
        self.lab.server_close()
        self.thread.join()

    def call(self, method, path, body=None, headers=None):
        connection = HTTPConnection('127.0.0.1', self.lab.server_port, timeout=3)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_auth_before_route_and_only_fixed_readiness_metadata(self):
        self.assertEqual(self.call('GET','/health')[0], 401)
        status, headers, body = self.call('GET','/health',headers=self.auth)
        self.assertEqual(status,200)
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertEqual(json.loads(body), {'stt':'small','tts':'es_MX-ald-medium'})

    @patch.object(module,'recognize')
    def test_stt_rejects_format_size_and_saturation_before_inference(self, stt):
        good = self.auth | {'Content-Type':'audio/webm;codecs=opus'}
        self.assertEqual(self.call('POST','/stt',b'bad',self.auth)[0],415)
        self.assertEqual(self.call('POST','/stt',b'bad',good | {'Content-Length':str(module.MAX_AUDIO+1)})[0],413)
        with self.lab.slot:
            self.assertEqual(self.call('POST','/stt',b'busy',good)[0],429)
        stt.assert_not_called()
        stt.return_value = {'texto':'Viajes', 'modelo':'small', 'ms':4, 'carga_ms':2, 'duracion_s':3}
        status, _, body = self.call('POST','/stt',b'bytes',good)
        self.assertEqual((status,json.loads(body)['texto']), (200,'Viajes'))
        stt.assert_called_once_with(Path('unused'), 'small', b'bytes')

    @patch.object(module,'synthesize',return_value=(b'WAV proof',27))
    def test_tts_validates_payload_and_returns_only_configured_voice(self, tts):
        headers = self.auth | {'Content-Type':'application/json'}
        self.assertEqual(self.call('POST','/tts',b'{"texto":"x","voz":"overridden"}',headers)[0],422)
        tts.assert_not_called()
        status, h, audio = self.call('POST','/tts',b'{"texto":"respuesta verificada"}',headers)
        self.assertEqual((status,h['Content-Type'],h['X-Voice-Model'],h['X-Voice-Ms'],audio),
                         (200,'audio/wav','es_MX-ald-medium','27',b'WAV proof'))

    def test_decode_is_bounded_by_decoded_duration(self):
        with self.assertRaises(module.InputRejected):
            module.decode(b'not webm')
        buffer = module.BoundedWave()
        with self.assertRaises(module.InputRejected):
            buffer.write(b'x'*(module.MAX_WAV+1))
