"""Loopback-only dashboard preview; forwards explicit commands to a fixed Jemm API."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
DEFAULT_UPSTREAM = 'https://expanse-reprise-foyer.ngrok-free.dev'
ASSETS = {'/': ('index.html','text/html; charset=utf-8'), '/index.html': ('index.html','text/html; charset=utf-8'),
          '/styles.css': ('styles.css','text/css; charset=utf-8'), '/app.mjs': ('app.mjs','text/javascript; charset=utf-8'),
          '/api.mjs': ('api.mjs','text/javascript; charset=utf-8')}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def handler_for(upstream):
    context = ssl.create_default_context()
    # python.org macOS builds may have no OpenSSL CA bundle installed. Add the
    # existing OS trust bundle; certificate and hostname verification stay on.
    system_bundle = Path('/etc/ssl/cert.pem')
    if system_bundle.is_file():
        context.load_verify_locations(cafile=str(system_bundle))
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect())

    class DashboardHandler(BaseHTTPRequestHandler):
        def reply(self, code, data, content_type='application/json; charset=utf-8', head=False):
            if not isinstance(data, bytes):
                data = json.dumps(data).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            if not head:
                self.wfile.write(data)

        def local_host(self):
            allowed = {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}
            return self.headers.get('Host','') in allowed

        def do_GET(self):
            if not self.local_host():
                return self.reply(403, {'error':'Invalid host'})
            path = urlsplit(self.path).path
            if path in ASSETS:
                name, kind = ASSETS[path]
                return self.reply(200, (HERE/name).read_bytes(), kind)
            if path == '/_dashboard/config':
                return self.reply(200, {'endpoint':upstream + '/command'})
            if path == '/_dashboard/health':
                request = Request(upstream+'/', headers={'ngrok-skip-browser-warning':'true'})
                try:
                    with opener.open(request, timeout=5) as response:
                        return self.reply(200, {'reachable':response.status == 200, 'scope':'web_service'})
                except (HTTPError, URLError, TimeoutError, OSError):
                    return self.reply(502, {'reachable':False, 'scope':'web_service'})
            return self.reply(404, {'error':'Not found'})

        def do_POST(self):
            if not self.local_host():
                return self.reply(403, {'error':'Invalid host'})
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers.get('Host',''):
                return self.reply(403, {'error':'Cross-origin commands are not allowed'})
            if self.path != '/command':
                return self.reply(404, {'error':'Not found'})
            if self.headers.get('Content-Type','').split(';')[0].strip().lower() != 'application/json':
                return self.reply(415, {'error':'JSON commands required'})
            try:
                size = int(self.headers.get('Content-Length','0'))
            except ValueError:
                return self.reply(400, {'error':'Invalid content length'})
            if not 1 <= size <= 8192:
                return self.reply(413, {'error':'Command too large or empty'})
            self.connection.settimeout(12)
            try:
                value = json.loads(self.rfile.read(size))
            except (ValueError, UnicodeError, OSError):
                return self.reply(400, {'error':'Invalid JSON command'})
            if (not isinstance(value,dict) or set(value) != {'text'} or not isinstance(value['text'],str)
                    or not 1 <= len(value['text'].strip()) <= 1000):
                return self.reply(400, {'error':'Command must contain text of 1 to 1000 characters'})
            request = Request(upstream+'/command', data=json.dumps(value).encode('utf-8'),
                              headers={'Content-Type':'application/json', 'ngrok-skip-browser-warning':'true'}, method='POST')
            try:
                with opener.open(request,timeout=10) as response:
                    data = response.read(65537)
                    if len(data) > 65536:
                        return self.reply(502, {'error':'Upstream reply too large; outcome unknown'})
                    return self.reply(response.status,data)
            except HTTPError as exc:
                return self.reply(exc.code if 400 <= exc.code < 600 else 502, {'error':'Upstream rejected request; do not automatically retry'})
            except (URLError, TimeoutError, OSError):
                return self.reply(502, {'error':'Upstream connection failed; command outcome may be unknown'})

        def log_message(self, fmt, *args):
            # Do not put command text or payloads in console logs.
            print('[dashboard] ' + fmt % args, flush=True)

    return DashboardHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=18766)
    parser.add_argument('--upstream',default=DEFAULT_UPSTREAM,help='Fixed Jemm service origin; never selected by an incoming request')
    args = parser.parse_args()
    parsed = urlsplit(args.upstream)
    if (parsed.scheme not in {'https','http'} or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in {'','/'} or parsed.query or parsed.fragment):
        parser.error('--upstream must be a service origin without credentials or path')
    if parsed.scheme == 'http' and parsed.hostname not in {'localhost','127.0.0.1'}:
        parser.error('Non-loopback upstreams require HTTPS')
    upstream = args.upstream.rstrip('/')
    server = ThreadingHTTPServer(('127.0.0.1',args.port),handler_for(upstream))
    print(f'Dashboard: http://127.0.0.1:{server.server_port}',flush=True)
    print(f'Command service: {upstream}/command — no startup command is sent.',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
