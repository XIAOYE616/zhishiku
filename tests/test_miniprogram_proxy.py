import http.client
import importlib.util
from pathlib import Path
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

spec = importlib.util.spec_from_file_location("miniprogram_proxy", Path(__file__).parents[1] / "scripts/miniprogram_proxy.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_gateway_preserves_auth_upload_and_stream_chunks():
    observed = {}

    class Backend(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            observed["auth"] = self.headers.get("Authorization")
            observed["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("X-Knowledge-Sources", "W10=")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for data in ["中文".encode(), "回答".encode()]:
                self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *args):
            pass

    backend = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
    gateway_handler = type("TestGateway", (module.DemoGateway,), {"backend_port": backend.server_port})
    gateway = ThreadingHTTPServer(("127.0.0.1", 0), gateway_handler)
    for server in (backend, gateway):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", gateway.server_port, timeout=5)
        body = b'--demo\r\nContent-Disposition: form-data; name="filename"\r\n\r\nsample.txt\r\n--demo--\r\n'
        conn.request("POST", "/api/knowledge/upload", body, {"Authorization": "Bearer demo", "Content-Type": "multipart/form-data; boundary=demo"})
        response = conn.getresponse()
        assert response.status == 200
        assert response.getheader("X-Knowledge-Sources") == "W10="
        assert response.read().decode() == "中文回答"
        assert observed == {"auth": "Bearer demo", "body": body}
        conn.close()
        conn = http.client.HTTPConnection("127.0.0.1", gateway.server_port, timeout=5)
        conn.request("POST", "/api/agent/stream", b"{}")
        response = conn.getresponse()
        assert response.status == 404
        response.read()
        conn.close()
    finally:
        for server in (gateway, backend):
            server.shutdown()
            server.server_close()
