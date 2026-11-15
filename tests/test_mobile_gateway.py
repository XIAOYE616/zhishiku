"""Gateway contract checks using a disposable fake upstream; no real user data."""
import http.client
import importlib.util
import json
from pathlib import Path
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from mobile_gateway import MobileGateway


class Upstream(BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.end_headers()
        # Intentionally split inside UTF-8 Chinese code points.
        data='你好，手机与电脑共享一段中文回答。'.encode()
        for offset in range(0,len(data),2):
            self.wfile.write(data[offset:offset+2]); self.wfile.flush()

    def do_PATCH(self):
        body=self.rfile.read(int(self.headers['Content-Length']))
        reply=json.dumps({'body':json.loads(body),'auth':self.headers.get('Authorization')}).encode()
        self.send_response(409 if json.loads(body).get('base_revision')==1 else 200)
        self.send_header('Content-Length',str(len(reply)))
        self.end_headers();self.wfile.write(reply)


class MobileGatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream=ThreadingHTTPServer(('127.0.0.1',0),Upstream)
        MobileGateway.backend_port=cls.upstream.server_port
        cls.gateway=ThreadingHTTPServer(('127.0.0.1',0),MobileGateway)
        for server in (cls.upstream,cls.gateway):
            threading.Thread(target=server.serve_forever,daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        for server in (cls.gateway,cls.upstream):server.shutdown();server.server_close()

    def fetch(self,path,method='GET',body=None,headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.gateway.server_port,timeout=5)
        try:
            connection.request(method,path,body,headers or {})
            response=connection.getresponse();return response.status,response.read(),response.getheaders()
        finally:connection.close()

    def test_mobile_static_and_no_private_files(self):
        self.assertEqual(self.fetch('/mobile/')[0],200)
        self.assertEqual(self.fetch('/vendor/marked.min.js')[0],200)
        for path in ('/.env','/mobile/../../.env','/mobile/%2e%2e/%2e%2e/.env','/api/agent/tasks','/vendor/other.js'):
            self.assertEqual(self.fetch(path)[0],404,path)

    def test_chinese_stream_is_byte_exact(self):
        status,body,_=self.fetch('/api/conversations')
        self.assertEqual(status,200)
        self.assertEqual(body.decode(),'你好，手机与电脑共享一段中文回答。')

    def test_patch_revision_auth_and_conflict_forwarded(self):
        status,body,_=self.fetch('/api/plans/task-id','PATCH',json.dumps({'base_revision':1,'completed':True}),{'Authorization':'Bearer test-only','Content-Type':'application/json'})
        self.assertEqual(status,409)
        data=json.loads(body);self.assertEqual(data['body']['completed'],True)
        self.assertEqual(data['auth'],'Bearer test-only')

    def test_oversize_upload_rejected_before_reading_body(self):
        self.assertEqual(self.fetch('/api/knowledge/upload','POST',headers={'Content-Length':str(12*1024*1024)})[0],413)


if __name__=='__main__':unittest.main()
