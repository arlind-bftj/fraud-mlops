"""API latency and reliability benchmark script for POST /score (Issue #9)."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import http.client
import json
import math
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.request

DEFAULT_PAYLOAD_PATH = Path("tests/data/payment_892157_request.json")
SMART_WARMUP_REQUESTS = 50
SMART_MEASURED_REQUESTS = 1000
SMART_RATE_RPS = 1.0
SMART_P95_THRESHOLD_MS = 500.0
SMART_ERROR_RATE_THRESHOLD = 0.01


@dataclass(frozen=True)
class CallResult:
    """Outcome of a single POST /score request."""

    latency_ms: float
    success: bool
    error_category: str | None = None
    http_status: int | None = None
    error_detail: str | None = None


def load_payload(payload_path: str | Path) -> bytes:
    """Load and validate the JSON request payload from disk."""
    path = Path(payload_path)
    if not path.is_file():
        raise FileNotFoundError(f"Payload file not found: {path}")

    raw_text = path.read_text(encoding="utf-8")
    parsed = json.loads(raw_text)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("features"), dict):
        raise ValueError("Payload JSON must be an object containing a 'features' object.")

    return json.dumps(parsed).encode("utf-8")


def resolve_auth_headers(
    auth_env: str | None,
    auth_header: str = "Authorization",
    auth_scheme: str = "Bearer",
) -> dict[str, str]:
    """Build authentication headers from an environment variable without exposing secrets."""
    if not auth_env:
        return {}

    token = os.environ.get(auth_env, "")
    if not token:
        raise ValueError(f"Authentication environment variable '{auth_env}' is not set or empty.")

    header_name = auth_header.strip()
    if not header_name:
        raise ValueError("Authentication header name must not be empty.")

    scheme = auth_scheme.strip()
    header_value = f"{scheme} {token}" if scheme else token
    return {header_name: header_value}


def validate_score_response(body: bytes) -> tuple[bool, str | None]:
    """Validate that a 200 response body matches the POST /score contract."""
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return False, f"Invalid JSON response: {exc.__class__.__name__}"

    if not isinstance(data, dict):
        return False, "Response JSON must be an object."

    score = data.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return False, "Response 'score' must be a numeric value."
    try:
        score_val = float(score)
    except OverflowError:
        return False, "Response 'score' must be finite and within [0.0, 1.0]."
    if not math.isfinite(score_val) or not (0.0 <= score_val <= 1.0):
        return False, "Response 'score' must be finite and within [0.0, 1.0]."

    model_version = data.get("model_version")
    if not isinstance(model_version, str) or not model_version.strip():
        return False, "Response 'model_version' must be a non-empty string."

    return True, None


def _is_timeout_exception(exc: BaseException) -> bool:
    """Return True if an exception represents a request timeout."""
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return True
        if isinstance(reason, str) and "timed out" in reason.lower():
            return True
    return False


def execute_single_request(
    url: str,
    payload_bytes: bytes,
    headers: dict[str, str],
    timeout: float,
    clock: Callable[[], float] = time.perf_counter,
) -> CallResult:
    """Execute one POST /score call and classify its latency and outcome."""
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        **headers,
    }
    request = urllib.request.Request(
        url=url,
        data=payload_bytes,
        headers=req_headers,
        method="POST",
    )

    start = clock()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", response.getcode())
            body = response.read()
        latency_ms = (clock() - start) * 1000.0
    except urllib.error.HTTPError as exc:
        latency_ms = (clock() - start) * 1000.0
        status_code = exc.code
        exc.close()
        return CallResult(
            latency_ms=latency_ms,
            success=False,
            error_category="http_error",
            http_status=status_code,
            error_detail=f"HTTP {status_code}",
        )
    except (urllib.error.URLError, TimeoutError, socket.timeout, http.client.HTTPException, OSError) as exc:
        latency_ms = (clock() - start) * 1000.0
        category = "timeout" if _is_timeout_exception(exc) else "network_error"
        return CallResult(
            latency_ms=latency_ms,
            success=False,
            error_category=category,
            http_status=None,
            error_detail=exc.__class__.__name__,
        )

    if status != 200:
        return CallResult(
            latency_ms=latency_ms,
            success=False,
            error_category="http_error",
            http_status=status,
            error_detail=f"HTTP {status}",
        )

    valid, reason = validate_score_response(body)
    if not valid:
        return CallResult(
            latency_ms=latency_ms,
            success=False,
            error_category="invalid_response",
            http_status=status,
            error_detail=reason,
        )

    return CallResult(
        latency_ms=latency_ms,
        success=True,
        error_category=None,
        http_status=status,
        error_detail=None,
    )


def compute_percentile(values: list[float], percentile: float) -> float | None:
    """Compute linear-interpolated percentile in [0, 100]; return None when empty."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (percentile / 100.0)
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return ordered[lower]
    weight = pos - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _validate_url(url: str) -> None:
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("URL must start with 'http://' or 'https://'.")


def run_benchmark(
    url: str,
    payload_path: str | Path = DEFAULT_PAYLOAD_PATH,
    mode: str = "smart",
    cold_start: bool = True,
    warmup: int = 0,
    requests: int = 10,
    rate: float = 1.0,
    timeout: float = 10.0,
    auth_env: str | None = None,
    auth_header: str = "Authorization",
    auth_scheme: str = "Bearer",
    clock: Callable[[], float] = time.perf_counter,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run the API benchmark and return a structured report without secrets."""
    _validate_url(url)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and > 0.")

    if mode == "smart":
        effective_cold_start = True
        effective_warmup = SMART_WARMUP_REQUESTS
        effective_requests = SMART_MEASURED_REQUESTS
        effective_rate = SMART_RATE_RPS
    elif mode == "custom":
        if warmup < 0:
            raise ValueError("warmup must be >= 0.")
        if requests < 0:
            raise ValueError("requests must be >= 0.")
        if not math.isfinite(rate) or rate < 0:
            raise ValueError("rate must be finite and >= 0.")
        effective_cold_start = cold_start
        effective_warmup = warmup
        effective_requests = requests
        effective_rate = rate
    else:
        raise ValueError(f"Unsupported mode: {mode!r}. Expected 'smart' or 'custom'.")

    payload_bytes = load_payload(payload_path)
    headers = resolve_auth_headers(auth_env=auth_env, auth_header=auth_header, auth_scheme=auth_scheme)

    cold_start_result: CallResult | None = None
    if effective_cold_start:
        cold_start_result = execute_single_request(
            url=url,
            payload_bytes=payload_bytes,
            headers=headers,
            timeout=timeout,
            clock=clock,
        )

    for _ in range(effective_warmup):
        execute_single_request(
            url=url,
            payload_bytes=payload_bytes,
            headers=headers,
            timeout=timeout,
            clock=clock,
        )

    valid_latencies_ms: list[float] = []
    error_counts = {
        "http_errors": 0,
        "invalid_responses": 0,
        "timeouts": 0,
        "network_errors": 0,
    }
    category_to_key = {
        "http_error": "http_errors",
        "invalid_response": "invalid_responses",
        "timeout": "timeouts",
        "network_error": "network_errors",
    }

    interval_s = (1.0 / effective_rate) if effective_rate > 0 else 0.0
    for idx in range(effective_requests):
        iter_start = clock()
        result = execute_single_request(
            url=url,
            payload_bytes=payload_bytes,
            headers=headers,
            timeout=timeout,
            clock=clock,
        )
        if result.success:
            valid_latencies_ms.append(result.latency_ms)
        else:
            key = category_to_key[result.error_category or "network_error"]
            error_counts[key] += 1

        if interval_s > 0 and idx < effective_requests - 1:
            elapsed = clock() - iter_start
            remaining = interval_s - elapsed
            if remaining > 0:
                sleep(remaining)

    successful_requests = len(valid_latencies_ms)
    failed_requests = sum(error_counts.values())
    error_rate = (failed_requests / effective_requests) if effective_requests > 0 else 0.0
    p95_ms = compute_percentile(valid_latencies_ms, 95.0)
    smart_passed = (
        effective_requests > 0
        and p95_ms is not None
        and p95_ms < SMART_P95_THRESHOLD_MS
        and error_rate < SMART_ERROR_RATE_THRESHOLD
    )

    return {
        "url": url,
        "mode": mode,
        "rate_rps": effective_rate,
        "timeout_s": timeout,
        "auth_configured": bool(auth_env),
        "auth_header": auth_header if auth_env else None,
        "cold_start": asdict(cold_start_result) if cold_start_result is not None else None,
        "warmup_requests_excluded": effective_warmup,
        "measured_requests": effective_requests,
        "successful_requests": successful_requests,
        "failed_requests": failed_requests,
        "p95_ms": p95_ms,
        "errors": error_counts,
        "error_rate": error_rate,
        "smart_thresholds": {
            "p95_ms_lt": SMART_P95_THRESHOLD_MS,
            "error_rate_lt": SMART_ERROR_RATE_THRESHOLD,
        },
        "smart_verdict": "PASS" if smart_passed else "FAIL",
        "smart_passed": smart_passed,
    }


def format_report(report: dict[str, Any]) -> str:
    """Format a benchmark report dict into a concise human-readable summary."""
    lines = [
        f"Benchmark URL: {report['url']}",
        f"Mode: {report['mode']} (rate={report['rate_rps']} req/s, timeout={report['timeout_s']}s)",
    ]
    cold = report["cold_start"]
    if cold is None:
        lines.append("Cold start (separate): skipped")
    else:
        status = "OK" if cold["success"] else f"FAIL ({cold['error_category']})"
        lines.append(
            f"Cold start (separate): {cold['latency_ms']:.2f} ms | status={status} | http={cold['http_status']}"
        )

    p95_str = f"{report['p95_ms']:.2f} ms" if report["p95_ms"] is not None else "None"
    errs = report["errors"]
    lines.extend(
        [
            f"Warmup requests (excluded): {report['warmup_requests_excluded']}",
            f"Measured requests: {report['measured_requests']} (success={report['successful_requests']}, failed={report['failed_requests']})",
            f"p95 latency (valid measured): {p95_str}",
            (
                "Errors (measured): "
                f"http={errs['http_errors']}, invalid={errs['invalid_responses']}, "
                f"timeout={errs['timeouts']}, network={errs['network_errors']}"
            ),
            f"Error rate: {report['error_rate'] * 100.0:.2f}% ({report['error_rate']:.6f})",
            f"SMART verdict (p95 < 500 ms & error_rate < 1%): {report['smart_verdict']}",
        ]
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(description="Benchmark POST /score latency and error rate.")
    parser.add_argument("--url", required=True, help="Full URL of the POST /score endpoint.")
    parser.add_argument(
        "--payload",
        default=str(DEFAULT_PAYLOAD_PATH),
        help="Path to the JSON request payload file.",
    )
    parser.add_argument(
        "--mode",
        choices=("smart", "custom"),
        default="smart",
        help="Benchmark mode: 'smart' (1+50+1000 at 1 req/s) or 'custom'.",
    )
    parser.add_argument("--warmup", type=int, default=0, help="Warmup requests in custom mode.")
    parser.add_argument("--requests", type=int, default=10, help="Measured requests in custom mode.")
    parser.add_argument("--rate", type=float, default=1.0, help="Target request rate (req/s) in custom mode.")
    parser.add_argument(
        "--no-cold-start",
        action="store_true",
        help="Disable the separate cold-start call in custom mode.",
    )
    parser.add_argument("--timeout", type=float, default=10.0, help="Per-request timeout in seconds.")
    parser.add_argument(
        "--auth-env",
        default=None,
        help="Name of the environment variable holding the auth token (never printed).",
    )
    parser.add_argument(
        "--auth-header",
        default="Authorization",
        help="HTTP header name for authentication.",
    )
    parser.add_argument(
        "--auth-scheme",
        default="Bearer",
        help="Auth scheme prefix (e.g. 'Bearer'); pass '' for raw token value.",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Optional path to write the JSON benchmark report.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for benchmark_api."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        report = run_benchmark(
            url=args.url,
            payload_path=args.payload,
            mode=args.mode,
            cold_start=not args.no_cold_start,
            warmup=args.warmup,
            requests=args.requests,
            rate=args.rate,
            timeout=args.timeout,
            auth_env=args.auth_env,
            auth_header=args.auth_header,
            auth_scheme=args.auth_scheme,
        )
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(format_report(report))
    if args.output_json:
        output_path = Path(args.output_json)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
