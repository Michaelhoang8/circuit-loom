"""Bounded loopback API and explicit static asset routes for the workbench."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import socket
import threading
from urllib.parse import urlsplit

from .contract import ROOT, canonical
from .export import liberty, measurements_csv, waveform, waveform_csv
from .service import Service
from .store import Conflict


def strict_json(raw):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("Duplicate JSON member")
            result[key] = value
        return result

    return json.loads(
        raw,
        object_pairs_hook=pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")),
    )


# The relay race is one file with its fonts, data and code inside. It loads nothing.
ONE_FILE = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "font-src data:; frame-ancestors 'none'; base-uri 'none'"
)

class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, service):
        self.service = service
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(address, Handler)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def handle_one_request(self):
        def expired():
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        self.connection.settimeout(2)
        timer = threading.Timer(6, expired)
        timer.daemon = True
        timer.start()
        try:
            super().handle_one_request()
        finally:
            timer.cancel()

    def send(self, data, kind="application/json", code=200, filename=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            ONE_FILE
            if getattr(self, "whole_page", False)
            else "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def route(self):
        port = self.server.server_port
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0] not in (
            f"127.0.0.1:{port}",
            f"localhost:{port}",
        ):
            raise ValueError("Use the exact loopback host and port")
        parsed = urlsplit(self.path)
        if parsed.query or parsed.fragment:
            raise ValueError("Unexpected URL parameters")
        path = parsed.path
        service = self.server.service
        if self.command == "POST":
            lengths = self.headers.get_all("Content-Length", [])
            if (
                len(lengths) != 1
                or not re.fullmatch(r"[0-9]{1,5}", lengths[0])
                or not 1 <= int(lengths[0]) <= 16000
                or self.headers.get("Transfer-Encoding")
            ):
                raise ValueError("Expected one bounded content length")
            # Consume only the validated bounded frame before rejecting its
            # application headers. Closing a Windows socket with unread valid
            # request bytes can reset the connection before its 400 reaches the client.
            body = self.rfile.read(int(lengths[0]))
            if len(body) != int(lengths[0]):
                raise ValueError("Truncated request body")
            origins = self.headers.get_all("Origin", [])
            if origins and origins != ["http://" + hosts[0]]:
                raise ValueError("Cross-origin mutations are not accepted")
            if self.headers.get_all("X-Circuit-Request", []) != ["1"]:
                raise ValueError("Missing workbench request header")
            if self.headers.get("Content-Type") != "application/json":
                raise ValueError("Expected application/json")
            value = strict_json(body)
            if path == "/api/runs":
                if not isinstance(value, dict) or set(value) != {
                    "key",
                    "specification",
                }:
                    raise ValueError("Expected key and specification")
                ident, created = service.submit(value["key"], value["specification"])
                return self.send(
                    canonical({"id": ident, "created": created}),
                    code=201 if created else 200,
                )
            match = re.fullmatch(r"/api/runs/([0-9a-f-]{36})/cancel", path)
            if match:
                if not isinstance(value, dict) or set(value) != {"revision"}:
                    raise ValueError("Expected observed revision")
                service.cancel(match[1], value["revision"])
                return self.send(canonical({"accepted": True}))
            raise KeyError("Unknown mutation route")
        if self.command not in ("GET", "HEAD"):
            raise ValueError("Unsupported method")
        assets = {
            "/": ("web/index.html", "text/html; charset=utf-8"),
            "/assets/app.js": ("web/app.js", "text/javascript"),
            "/assets/style.css": ("web/style.css", "text/css"),
            "/relay/": ("relay/index.html", "text/html; charset=utf-8"),
            "/legacy": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
            "/core.js": ("core.js", "text/javascript"),
        }
        for font in (ROOT / "web/fonts").glob("*.woff2"):
            assets["/fonts/" + font.name] = (
                font.relative_to(ROOT).as_posix(),
                "font/woff2",
            )
        if path in assets:
            filename, kind = assets[path]
            self.whole_page = path == "/relay/"
            return self.send((ROOT / filename).read_bytes(), kind)
        if path == "/api/source":
            return self.send(
                canonical(
                    {
                        "manifest": service.catalog.manifest,
                        "sha256": service.catalog.sha256,
                        "netlists": {
                            name: raw.decode()
                            for name, raw in service.catalog.files.items()
                            if name.startswith("hd/cells/")
                        },
                    }
                )
            )
        if path == "/api/runs":
            return self.send(canonical(service.listing()))
        if path == "/api/health":
            return self.send(
                canonical(
                    {
                        "worker_alive": service.thread.is_alive(),
                        "queue_error": service.last_worker_error,
                    }
                )
            )
        match = re.fullmatch(r"/api/runs/([a-zA-Z0-9_-]{1,80})(?:/(.+))?", path)
        if not match:
            raise KeyError("Unknown asset or API route")
        ident, action = match[1], match[2]
        if action == "state" and ident not in service.retained:
            row = service.store.get(ident)
            return self.send(
                canonical(
                    {
                        key: value
                        for key, value in row.items()
                        if key not in ("token", "key")
                    }
                )
            )
        report, directory = service.report(ident)
        if action is None:
            summary = {key: value for key, value in report.items() if key != "cases"}
            summary["cases"] = [
                {key: value for key, value in row.items() if key != "display"}
                for row in report["cases"]
            ]
            return self.send(canonical(summary))
        if action == "export":
            return self.send(
                canonical(report) + b"\n", filename="circuit-loom-report.json"
            )
        if action == "measurements.csv":
            return self.send(
                measurements_csv(report),
                "text/csv",
                filename="circuit-loom-measurements.csv",
            )
        if action in ("tt.lib", "ff.lib", "ss.lib"):
            return self.send(
                liberty(report, action[:2]),
                "text/plain",
                filename="circuit-loom-" + action,
            )
        point = re.fullmatch(
            r"point/([a-zA-Z0-9_-]{1,100})(?:/(raw|csv))?", action or ""
        )
        if point:
            case = next((row for row in report["cases"] if row["id"] == point[1]), None)
            if case is None:
                raise KeyError("Unknown native point")
            if point[2] == "raw":
                return self.send(
                    waveform(directory, case),
                    "text/plain",
                    filename="circuit-loom-waveform.raw",
                )
            if point[2] == "csv":
                return self.send(
                    waveform_csv(directory, case),
                    "text/csv",
                    filename="circuit-loom-waveform.csv",
                )
            return self.send(canonical(case))
        raise KeyError("Unknown report view")

    def dispatch(self):
        try:
            self.route()
        except KeyError as error:
            self.send(canonical({"error": str(error)}), code=404)
        except Conflict as error:
            self.send(canonical({"error": str(error)}), code=409)
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            self.send(canonical({"error": str(error)}), code=400)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:
            self.send(canonical({"error": "Unexpected server error"}), code=500)

    do_GET = dispatch
    do_HEAD = dispatch
    do_POST = dispatch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8923)
    parser.add_argument("--workspace")
    args = parser.parse_args()
    service = Service(args.workspace)
    try:
        server = Server(("127.0.0.1", args.port), service)
    except BaseException:
        service.close()
        raise
    print(f"Circuit Loom: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.close()


if __name__ == "__main__":
    main()
