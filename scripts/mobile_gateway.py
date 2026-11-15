"""Serve the mobile UI and forward its API calls to the existing local backend."""
import argparse
import json
import mimetypes
import re
import ssl
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from miniprogram_proxy import DemoGateway, ALLOWED_PATH

ROOT = Path(__file__).resolve().parents[1] / 'frontend'


class MobileGateway(DemoGateway):
    allowed_path = re.compile('(?:' + ALLOWED_PATH.pattern + r'|/api/plans(?:/[^/]+)?|/api/speech/transcribe)')

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == '/mobile/health':
            body = json.dumps({'service': 'zhishiku-mobile', 'backend_port': self.backend_port}).encode()
            return self.serve(body, 'application/json')
        if path in ('/', '/mobile'):
            self.send_response(302)
            self.send_header('Location', '/mobile/')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if path == '/mobile/certificate.cer':
            certificate=ROOT.parent/'hardware/.tls/root-ca.cer'
            if not certificate.is_file():return self.error(404,'尚未生成局域网证书')
            return self.serve(certificate.read_bytes(),'application/x-x509-ca-cert')
        if path.startswith('/mobile/') or path in ('/vendor/marked.min.js', '/vendor/purify.min.js','/vendor/3d-force-graph.min.js','/assets/voice-input.js','/assets/graph3d.js'):
            relative = path.lstrip('/') + ('index.html' if path.endswith('/') else '')
            target = (ROOT / relative).resolve()
            allowed = (ROOT / 'mobile').resolve()
            if path.startswith('/mobile/') and not target.is_relative_to(allowed):
                return self.error(404, '页面不存在')
            if not target.is_file():
                return self.error(404, '页面不存在')
            mime = 'text/javascript' if target.suffix == '.js' else mimetypes.guess_type(str(target))[0] or 'application/octet-stream'
            return self.serve(target.read_bytes(), mime)
        return self.forward()

    def serve(self, body, mime):
        self.send_response(200)
        self.send_header('Content-Type', mime + ('; charset=utf-8' if mime.startswith(('text/', 'application/json')) else ''))
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    do_PATCH = DemoGateway.forward
    do_PUT = DemoGateway.forward


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8006)
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--backend-port', type=int, default=8002)
    parser.add_argument('--cert')
    parser.add_argument('--key')
    args = parser.parse_args()
    MobileGateway.backend_port = args.backend_port
    with ThreadingHTTPServer((args.host, args.port), MobileGateway) as server:
        if args.cert and args.key:
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version=ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(args.cert,args.key)
            server.socket=context.wrap_socket(server.socket,server_side=True)
        server.daemon_threads = True
        print(f'Zhishiku mobile ready on port {args.port}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
