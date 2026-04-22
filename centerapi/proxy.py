from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Callable, Dict, Optional
from urllib.parse import urljoin, urlsplit

import requests

from .store import ApiKeyStore


LogFn = Callable[[str], None]


class ProxyRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _handle_proxy(self) -> None:
        server = self.server  # type: ignore[assignment]
        store: ApiKeyStore = server.store  # type: ignore[attr-defined]
        log: LogFn = server.log_fn  # type: ignore[attr-defined]

        parsed = urlsplit(self.path)
        clean_path = parsed.path.lstrip("/")
        if not clean_path:
            self._json_response(400, '{"error":"Use /<name>/<optional-path>"}')
            return

        parts = clean_path.split("/", 1)
        entry_name = parts[0]
        extra_path = parts[1] if len(parts) > 1 else ""

        entry = store.get_by_name(entry_name)
        if entry is None:
            self._json_response(404, '{"error":"Entry not found"}')
            return

        target = entry.endpoint.rstrip("/") + "/"
        if extra_path:
            target = urljoin(target, extra_path)

        body = None
        if self.command in {"POST", "PUT", "PATCH"}:
            body_len = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(body_len) if body_len > 0 else None

        headers = self._forward_headers()
        headers["Authorization"] = f"Bearer {entry.api_key}"

        try:
            upstream = requests.request(
                method=self.command,
                url=target,
                headers=headers,
                data=body,
                params=self._query_params(parsed.query),
                timeout=30,
            )
        except requests.RequestException as exc:
            self._json_response(502, f'{{"error":"{str(exc)}"}}')
            log(f"{self.command} {self.path} -> ERROR {exc}")
            return

        self.send_response(upstream.status_code)
        for k, v in upstream.headers.items():
            if k.lower() in {"content-encoding", "transfer-encoding", "connection"}:
                continue
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(upstream.content)))
        self.end_headers()
        self.wfile.write(upstream.content)
        log(f"{self.command} /{entry_name} -> {target} [{upstream.status_code}]")

    def _forward_headers(self) -> Dict[str, str]:
        return {
            k: v
            for k, v in self.headers.items()
            if k.lower() not in {"host", "content-length"}
        }

    def _query_params(self, raw_query: str) -> Dict[str, str]:
        if not raw_query:
            return {}
        params: Dict[str, str] = {}
        for pair in raw_query.split("&"):
            if not pair:
                continue
            if "=" in pair:
                key, value = pair.split("=", 1)
            else:
                key, value = pair, ""
            params[key] = value
        return params

    def _json_response(self, status: int, payload: str) -> None:
        data = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._handle_proxy()

    def do_POST(self) -> None:
        self._handle_proxy()

    def do_PUT(self) -> None:
        self._handle_proxy()

    def do_PATCH(self) -> None:
        self._handle_proxy()

    def do_DELETE(self) -> None:
        self._handle_proxy()

    def log_message(self, fmt: str, *args: object) -> None:
        return


class ProxyController:
    def __init__(self, store: ApiKeyStore, log_fn: LogFn) -> None:
        self._store = store
        self._log_fn = log_fn
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[Thread] = None
        self.port: Optional[int] = None

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self, port: int) -> None:
        if self._server is not None:
            raise RuntimeError("Proxy is already running.")
        server = ThreadingHTTPServer(("127.0.0.1", port), ProxyRequestHandler)
        server.store = self._store  # type: ignore[attr-defined]
        server.log_fn = self._log_fn  # type: ignore[attr-defined]
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self._server = server
        self._thread = thread
        self.port = port
        self._log_fn(f"Proxy started on http://127.0.0.1:{port}")

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._server = None
        self._thread = None
        self._log_fn("Proxy stopped")
        self.port = None
