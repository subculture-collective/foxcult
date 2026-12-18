"""Loopback-only synthetic accounts for the Firefox container check."""
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer


class Account(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/login/work", "/login/personal"):
            name = self.path.split("/")[-1]
            self.send_response(302)
            self.send_header("Set-Cookie", f"omafoxx={name}; Max-Age=86400; SameSite=Lax; Path=/")
            self.send_header("Location", "/who")
            self.end_headers()
            return
        if self.path not in ("/who", "/who?link"):
            self.send_error(404)
            return

        cookie = SimpleCookie(self.headers.get("Cookie", "")).get("omafoxx")
        name = cookie.value if cookie and cookie.value in ("work", "personal") else "unassigned"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(
            f'<title>Account {name}</title><h1>{name}</h1>'
            '<a target="_blank" href="/who?link">New tab</a>'.encode()
        )


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8811), Account).serve_forever()
