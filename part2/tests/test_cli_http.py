"""Real sockets, SQLite and subprocess kill/restart against controlled HTTP data."""

import json
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from conftest import response


def test_cli_process_kill_restart_preserves_pages(tmp_path, stores, keywords) -> None:
    blocked = threading.Event()
    release = threading.Event()
    gate = [True]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def do_GET(self) -> None:
            url = urlparse(self.path)
            if url.path == "/v1/stores":
                body = {"stores": stores[:1]}
            elif url.path == "/v1/keywords":
                body = {"keywords": keywords}
            else:
                page = int(parse_qs(url.query)["page"][0])
                if page == 2 and gate[0]:
                    blocked.set()
                    release.wait(15)
                body = response(page)
            data = json.dumps(body).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    path = tmp_path / "crawl.db"
    command = [
        sys.executable,
        "-m",
        "peakfuel",
        "crawl",
        "--db",
        str(path),
        "--base-url",
        f"http://127.0.0.1:{server.server_port}",
        "--start",
        "2026-11-01",
        "--end",
        "2026-11-01",
        "--rate",
        "20",
    ]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert blocked.wait(15), "crawler did not reach page 2"
        process.kill()
        process.communicate(timeout=10)
        with sqlite3.connect(path) as conn:
            saved = conn.execute(
                "SELECT attempt_id FROM pages WHERE page=1"
            ).fetchone()[0]
            assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 8
        gate[0] = False
        release.set()
        resumed = subprocess.run(command, capture_output=True, text=True, timeout=20)
        assert resumed.returncode == 0, resumed.stderr
        assert json.loads(resumed.stdout)["coverage"] == {"complete": 1}
        with sqlite3.connect(path) as conn:
            assert (
                conn.execute("SELECT attempt_id FROM pages WHERE page=1").fetchone()[0]
                == saved
            )
            assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 10
            assert (
                conn.execute(
                    "SELECT count(*) FROM attempts WHERE outcome='interrupted'"
                ).fetchone()[0]
                == 1
            )
        status = subprocess.run(
            [sys.executable, "-m", "peakfuel", "status", "--db", str(path)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert status.returncode == 0, status.stderr
        assert json.loads(status.stdout)["pages"] == {"accepted": 2}
        assert Path(path).exists()
    finally:
        release.set()
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=10)
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
