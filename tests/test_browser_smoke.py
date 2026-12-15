"""Optional real Chromium smoke test against a local fixture, with no external requests."""

from __future__ import annotations

import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from gc_lead_engine.models import CandidatePage
from gc_lead_engine.tools.http_fetch import render_page_with_playwright


@pytest.mark.skipif(os.environ.get("GC_LEAD_TEST_BROWSER") != "1", reason="opt-in Chromium test")
def test_chromium_renders_javascript() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"""<html><head><title>Test University</title></head><body>
            <script>document.body.append('International Office: global@example.edu');</script>
            </body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = render_page_with_playwright(
                CandidatePage(
                    institution_id="test",
                    source="smoke-test",
                    url=f"http://127.0.0.1:{server.server_port}/",
                )
            )
            assert result.success, result.failure_reason
            assert "global@example.edu" in result.text
            assert result.title == "Test University"
        finally:
            server.shutdown()
            thread.join(timeout=5)
