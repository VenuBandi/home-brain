"""Preview proxy boundaries: uses a fake upstream, never the real Jemm service."""
import http.client
from http.server import ThreadingHTTPServer
import io
import json
import threading
import unittest
from unittest.mock import Mock, patch
from jemm.dashboard.preview import handler_for


class UpstreamResponse(io.BytesIO):
    status = 200


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.opener = Mock()
        self.opener.open.side_effect = lambda *args, **kwargs: UpstreamResponse(b'{"status":"ok"}')
        with patch('jemm.dashboard.preview.build_opener',return_value=self.opener):
            handler = handler_for('https://jemm.example')
        handler.log_message = lambda *args: None
        self.server = ThreadingHTTPServer(('127.0.0.1',0),handler)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, headers=None):
        client = http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        client.request(method,path,body=body,headers=headers or {})
        response = client.getresponse()
        status, data = response.status,response.read()
        client.close()
        return status,data

    def test_only_explicit_valid_json_command_is_forwarded_to_fixed_endpoint(self):
        status,body = self.request('POST','/command',json.dumps({'text':'open netflix'}),{'Content-Type':'application/json'})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body),{'status':'ok'})
        request = self.opener.open.call_args.args[0]
        self.assertEqual(request.full_url,'https://jemm.example/command')
        self.assertEqual(request.method,'POST')
        self.assertEqual(json.loads(request.data),{'text':'open netflix'})
        self.assertEqual(self.opener.open.call_count,1)

    def test_cross_origin_bad_types_oversized_and_other_routes_never_forward(self):
        for path,body,headers,expected in [
            ('/command','{"text":"wake"}',{'Content-Type':'application/json','Origin':'https://other.example'},403),
            ('/command','{"text":"wake"}',{'Content-Type':'text/plain'},415),
            ('/command','x'*8193,{'Content-Type':'application/json'},413),
            ('/command','{"text":42}',{'Content-Type':'application/json'},400),
            ('/command','{"text":"wake","url":"https://other.example"}',{'Content-Type':'application/json'},400),
            ('/elsewhere','{"text":"wake"}',{'Content-Type':'application/json'},404),
            ('/command','{"text":"wake"}',{'Content-Type':'application/json','Host':'attacker.example'},403)]:
            with self.subTest(path=path,expected=expected):
                self.assertEqual(self.request('POST',path,body,headers)[0],expected)
        self.opener.open.assert_not_called()

    def test_loading_ui_sends_no_command_and_health_is_get_only(self):
        self.assertEqual(self.request('GET','/')[0],200)
        self.assertEqual(self.request('GET','/_dashboard/config')[0],200)
        self.opener.open.assert_not_called()
        self.opener.open.side_effect = lambda *args, **kwargs: UpstreamResponse(b'<html>Jemm</html>')
        status,body = self.request('GET','/_dashboard/health')
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body),{'reachable':True,'scope':'web_service'})
        self.assertEqual(self.opener.open.call_args.args[0].get_method(),'GET')
        self.assertEqual(self.opener.open.call_args.args[0].full_url,'https://jemm.example/')


if __name__ == '__main__':
    unittest.main()
