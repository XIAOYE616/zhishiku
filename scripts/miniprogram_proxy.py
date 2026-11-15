"""LAN demo gateway: reuse the running backend without loading models twice."""
import argparse
import http.client
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ALLOWED_PATH = re.compile(
    r"/api/(?:user/(?:login|register|me)|chat/(?:stream|regenerate)|"
    r"conversations(?:/\d+(?:/messages)?)?|messages/\d+|"
    r"knowledge/(?:upload|import/chat|documents(?:/\d+(?:/(?:file|collection|tags))?)?|tasks/\d+|"
    r"collections(?:/\d+)?|"
    r"graph(?:/(?:stats|entities/\d+|documents/\d+))?)"
    r"|memory(?:/\d+)?)"
)
HOP_HEADERS = {"connection", "transfer-encoding", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "upgrade"}
MAX_UPLOAD = 10 * 1024 * 1024 + 128 * 1024


class DemoGateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    backend_port = 8002
    allowed_path = ALLOWED_PATH

    def log_message(self, fmt, *args):
        return

    def error(self, code, message):
        body = json.dumps({"detail": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def forward(self):
        if not self.allowed_path.fullmatch(urlsplit(self.path).path):
            return self.error(404, "此演示入口仅提供小程序功能接口")
        if self.headers.get("Transfer-Encoding"):
            return self.error(400, "不支持分块上传，请使用标准文件上传")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.error(400, "无效的请求长度")
        if length < 0 or length > MAX_UPLOAD:
            return self.error(413, "资料不能超过 10MB")
        self.connection.settimeout(130)
        connection = http.client.HTTPConnection("127.0.0.1", self.backend_port, timeout=125)
        started = False
        try:
            body = self.rfile.read(length) if length else None
            if body is not None and len(body) != length:
                return self.error(400, "上传内容不完整")
            headers = {key: value for key, value in self.headers.items() if key.lower() not in HOP_HEADERS | {"host", "expect"}}
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            self.send_response(response.status)
            chunked = response.getheader("Content-Length") is None
            for key, value in response.getheaders():
                if key.lower() not in HOP_HEADERS | {"server", "date"}:
                    self.send_header(key, value)
            if chunked:
                self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            started = True
            while True:
                data = response.read1(8192)
                if not data:
                    break
                self.wfile.write(f"{len(data):X}\r\n".encode() + data + b"\r\n" if chunked else data)
                self.wfile.flush()
            if chunked:
                self.wfile.write(b"0\r\n\r\n")
        except (OSError, http.client.HTTPException):
            if not started:
                self.error(502, "电脑上的智识库服务暂不可用，请检查启动状态")
        finally:
            connection.close()
            self.close_connection = True

    do_GET = forward
    do_POST = forward
    do_PUT = forward
    do_PATCH = forward
    do_DELETE = forward


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8004)
    parser.add_argument("--backend-port", type=int, default=8002)
    args = parser.parse_args()
    DemoGateway.backend_port = args.backend_port
    with ThreadingHTTPServer((args.host, args.port), DemoGateway) as server:
        server.daemon_threads = True
        print(f"Mini-program demo gateway ready on port {args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
