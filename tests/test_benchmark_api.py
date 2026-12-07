"""Unit tests for scripts/benchmark_api.py (Issue #9)."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import benchmark_api  # noqa: E402

PAYLOAD_PATH = REPO_ROOT / "tests" / "data" / "payment_892157_request.json"


@contextmanager
def run_mock_server(
    responder: Callable[[int, dict[str, Any], dict[str, str]], tuple[int, bytes, float]],
):
    """Run an ephemeral ThreadingHTTPServer on 127.0.0.1:0 for testing."""
    lock = threading.Lock()
    state: dict[str, Any] = {
        "count": 0,
        "headers": [],
        "bodies": [],
    }

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            parsed_body = json.loads(raw_body.decode("utf-8"))
            req_headers = {k.lower(): v for k, v in self.headers.items()}

            with lock:
                state["count"] += 1
                call_index = state["count"]
                state["headers"].append(req_headers)
                state["bodies"].append(parsed_body)

            status, resp_bytes, delay_s = responder(call_index, parsed_body, req_headers)
            if delay_s > 0:
                time.sleep(delay_s)

            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.end_headers()
            try:
                self.wfile.write(resp_bytes)
            except BrokenPipeError:
                pass

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}/score", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


class BenchmarkApiTests(unittest.TestCase):
    def test_smart_mode_isolates_cold_start_and_warmup(self) -> None:
        """SMART mode sends 1+50+1000 requests and excludes cold start and warmup from metrics."""
        def timed_responder(call_index: int, _body: dict[str, Any], _headers: dict[str, str]):
            if call_index == 1:
                return 500, b'{"error": "cold-start-boom"}', 0.05
            if 2 <= call_index <= 51:
                delay = 0.02 if call_index <= 11 else 0.0
                return 200, b"not-json", delay
            return 200, b'{"score": 0.15803144, "model_version": "sha256-test"}', 0.0

        with run_mock_server(timed_responder) as (url, state):
            report = benchmark_api.run_benchmark(
                url=url,
                payload_path=PAYLOAD_PATH,
                mode="smart",
                clock=time.perf_counter,
                sleep=lambda _: None,
            )

        self.assertEqual(state["count"], 1051)
        self.assertIsNotNone(report["cold_start"])
        self.assertFalse(report["cold_start"]["success"])
        self.assertEqual(report["cold_start"]["error_category"], "http_error")
        self.assertEqual(report["cold_start"]["http_status"], 500)
        self.assertGreaterEqual(report["cold_start"]["latency_ms"], 45.0)

        self.assertEqual(report["warmup_requests_excluded"], 50)
        self.assertEqual(report["measured_requests"], 1000)
        self.assertEqual(report["successful_requests"], 1000)
        self.assertEqual(report["failed_requests"], 0)
        self.assertEqual(
            report["errors"],
            {
                "http_errors": 0,
                "invalid_responses": 0,
                "timeouts": 0,
                "network_errors": 0,
            },
        )
        self.assertEqual(report["error_rate"], 0.0)
        self.assertIsNotNone(report["p95_ms"])
        self.assertLess(report["p95_ms"], 50.0)
        self.assertTrue(report["smart_passed"])
        self.assertEqual(report["smart_verdict"], "PASS")

    def test_http_errors_are_counted_and_p95_is_none_on_zero_success(self) -> None:
        def responder(_idx: int, _body: dict[str, Any], _headers: dict[str, str]):
            return 503, b'{"detail": "unavailable"}', 0.0

        with run_mock_server(responder) as (url, _state):
            report = benchmark_api.run_benchmark(
                url=url,
                payload_path=PAYLOAD_PATH,
                mode="custom",
                cold_start=False,
                warmup=0,
                requests=4,
                rate=0.0,
                sleep=lambda _: None,
            )

        self.assertEqual(report["measured_requests"], 4)
        self.assertEqual(report["successful_requests"], 0)
        self.assertEqual(report["errors"]["http_errors"], 4)
        self.assertEqual(report["error_rate"], 1.0)
        self.assertIsNone(report["p95_ms"])
        self.assertFalse(report["smart_passed"])
        self.assertEqual(report["smart_verdict"], "FAIL")

    def test_invalid_json_is_counted_as_invalid_response(self) -> None:
        def responder(_idx: int, _body: dict[str, Any], _headers: dict[str, str]):
            return 200, b"{bad json", 0.0

        with run_mock_server(responder) as (url, _state):
            report = benchmark_api.run_benchmark(
                url=url,
                payload_path=PAYLOAD_PATH,
                mode="custom",
                cold_start=False,
                warmup=0,
                requests=3,
                rate=0.0,
            )

        self.assertEqual(report["errors"]["invalid_responses"], 3)
        self.assertEqual(report["successful_requests"], 0)
        self.assertIsNone(report["p95_ms"])

    def test_invalid_schema_variants_are_rejected(self) -> None:
        invalid_payloads = [
            b'{"score": 1.2, "model_version": "v1"}',
            b'{"score": -0.1, "model_version": "v1"}',
            b'{"score": true, "model_version": "v1"}',
            b'{"score": ' + b"1" + b"0" * 400 + b', "model_version": "v1"}',
            b'{"score": 0.5}',
            b'{"score": 0.5, "model_version": "   "}',
            b'["not-an-object"]',
        ]

        def responder(idx: int, _body: dict[str, Any], _headers: dict[str, str]):
            return 200, invalid_payloads[idx - 1], 0.0

        with run_mock_server(responder) as (url, _state):
            report = benchmark_api.run_benchmark(
                url=url,
                payload_path=PAYLOAD_PATH,
                mode="custom",
                cold_start=False,
                warmup=0,
                requests=len(invalid_payloads),
                rate=0.0,
            )

        self.assertEqual(report["errors"]["invalid_responses"], len(invalid_payloads))
        self.assertEqual(report["successful_requests"], 0)
        self.assertIsNone(report["p95_ms"])

    def test_timeout_is_counted_as_timeout(self) -> None:
        def responder(_idx: int, _body: dict[str, Any], _headers: dict[str, str]):
            return 200, b'{"score": 0.2, "model_version": "v1"}', 0.25

        with run_mock_server(responder) as (url, _state):
            report = benchmark_api.run_benchmark(
                url=url,
                payload_path=PAYLOAD_PATH,
                mode="custom",
                cold_start=False,
                warmup=0,
                requests=2,
                rate=0.0,
                timeout=0.05,
            )

        self.assertEqual(report["errors"]["timeouts"], 2)
        self.assertEqual(report["successful_requests"], 0)
        self.assertIsNone(report["p95_ms"])

    def test_network_error_on_unreachable_port(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            unused_port = sock.getsockname()[1]

        report = benchmark_api.run_benchmark(
            url=f"http://127.0.0.1:{unused_port}/score",
            payload_path=PAYLOAD_PATH,
            mode="custom",
            cold_start=False,
            warmup=0,
            requests=2,
            rate=0.0,
            timeout=1.0,
        )

        self.assertEqual(report["errors"]["network_errors"], 2)
        self.assertEqual(report["successful_requests"], 0)

    def test_auth_env_header_sent_and_secret_never_leaked(self) -> None:
        secret_value = "super-secret-token-xyz-987"
        env_name = "TEST_BENCHMARK_AUTH_TOKEN"

        def responder(_idx: int, _body: dict[str, Any], _headers: dict[str, str]):
            return 200, b'{"score": 0.15, "model_version": "v1"}', 0.0

        with run_mock_server(responder) as (url, state):
            with patch.dict(os.environ, {env_name: secret_value}, clear=False):
                stdout_buf = io.StringIO()
                stderr_buf = io.StringIO()
                with tempfile.TemporaryDirectory() as tmpdir:
                    out_json = Path(tmpdir) / "report.json"
                    with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                        exit_code = benchmark_api.main(
                            [
                                "--url",
                                url,
                                "--payload",
                                str(PAYLOAD_PATH),
                                "--mode",
                                "custom",
                                "--no-cold-start",
                                "--warmup",
                                "0",
                                "--requests",
                                "2",
                                "--rate",
                                "0",
                                "--auth-env",
                                env_name,
                                "--auth-header",
                                "X-Custom-Auth",
                                "--auth-scheme",
                                "",
                                "--output-json",
                                str(out_json),
                            ]
                        )
                    json_text = out_json.read_text(encoding="utf-8")

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(state["headers"]), 2)
        for req_headers in state["headers"]:
            self.assertEqual(req_headers.get("x-custom-auth"), secret_value)

        self.assertNotIn(secret_value, stdout_buf.getvalue())
        self.assertNotIn(secret_value, stderr_buf.getvalue())
        self.assertNotIn(secret_value, json_text)

    def test_cli_execution_with_subprocess_and_output_json(self) -> None:
        def responder(_idx: int, _body: dict[str, Any], _headers: dict[str, str]):
            return 200, b'{"score": 0.15803144, "model_version": "abc123"}', 0.0

        with run_mock_server(responder) as (url, state):
            with tempfile.TemporaryDirectory() as tmpdir:
                out_json = Path(tmpdir) / "cli_report.json"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(REPO_ROOT / "scripts" / "benchmark_api.py"),
                        "--url",
                        url,
                        "--payload",
                        str(PAYLOAD_PATH),
                        "--mode",
                        "custom",
                        "--warmup",
                        "2",
                        "--requests",
                        "3",
                        "--rate",
                        "0",
                        "--output-json",
                        str(out_json),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                report = json.loads(out_json.read_text(encoding="utf-8"))

        # 1 cold start + 2 warmup + 3 measured = 6 total requests
        self.assertEqual(state["count"], 6)
        self.assertEqual(report["warmup_requests_excluded"], 2)
        self.assertEqual(report["measured_requests"], 3)
        self.assertEqual(report["successful_requests"], 3)
        self.assertEqual(report["smart_verdict"], "PASS")
        self.assertIn("SMART verdict", proc.stdout)


    def test_non_finite_timeout_or_rate_rejected(self) -> None:
        for bad_timeout in (float("nan"), float("inf"), float("-inf"), 0.0, -1.0):
            with self.subTest(timeout=bad_timeout), self.assertRaises(ValueError):
                benchmark_api.run_benchmark(
                    url="http://127.0.0.1:8080/score",
                    payload_path=PAYLOAD_PATH,
                    mode="custom",
                    timeout=bad_timeout,
                )

        for bad_rate in (float("nan"), float("inf"), float("-inf"), -0.5):
            with self.subTest(rate=bad_rate), self.assertRaises(ValueError):
                benchmark_api.run_benchmark(
                    url="http://127.0.0.1:8080/score",
                    payload_path=PAYLOAD_PATH,
                    mode="custom",
                    rate=bad_rate,
                )


if __name__ == "__main__":
    unittest.main()
