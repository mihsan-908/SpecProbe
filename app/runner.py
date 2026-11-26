"""
SpecProbe Safe Async HTTP Probe Runner & SSRF Firewall
Executes edge-case tests against target APIs with strict IP filtering,
safe-mode destructive method interception, and latency tracking.
"""

from __future__ import annotations
import asyncio
import ipaddress
import logging
import socket
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.schemas import (
    EdgeCaseTest,
    ProbeExecutionResult,
    ReliabilityScorecard,
)

logger = logging.getLogger("specprobe.runner")


class SSRFProtectionError(Exception):
    """Raised when a user target URL points to a blocked private/loopback address."""
    pass


def is_ip_private_or_loopback(ip_str: str) -> bool:
    """Check if an IP string belongs to private, loopback, or link-local ranges."""
    try:
        ip = ipaddress.ip_address(ip_str)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return True


def validate_target_url(url: str, is_demo_api: bool = False) -> None:
    """
    SSRF Guard: Verify that URL does not resolve to private/loopback/cloud metadata ranges,
    EXCEPT when explicitly targeting this server's own /demo-api routes.
    """
    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        raise SSRFProtectionError(f"Invalid target URL: missing hostname in '{url}'")

    path = parsed.path or ""

    # Allow local demo API
    if is_demo_api or path.startswith("/demo-api"):
        if hostname in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
            return

    # Check for direct localhost strings
    if hostname.lower() in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise SSRFProtectionError(
            f"SSRF Blocked: direct access to loopback host '{hostname}' is not permitted for external targets."
        )

    # Resolve DNS to check resolved IPs
    try:
        addr_info = socket.getaddrinfo(hostname, None)
        resolved_ips = {item[4][0] for item in addr_info}
    except Exception as e:
        raise SSRFProtectionError(f"DNS resolution failed for '{hostname}': {e}")

    for resolved_ip in resolved_ips:
        if is_ip_private_or_loopback(resolved_ip):
            raise SSRFProtectionError(
                f"SSRF Blocked: Host '{hostname}' resolves to private/loopback IP '{resolved_ip}'."
            )


class ProbeRunner:
    """Safely executes a suite of EdgeCaseTests against a target base URL."""

    def __init__(
        self,
        target_base_url: str = "http://127.0.0.1:8000",
        safe_mode: bool = True,
        timeout_seconds: float = 10.0,
        is_demo_api: bool = False,
    ):
        self.target_base_url = target_base_url.rstrip("/")
        self.safe_mode = safe_mode
        self.timeout_seconds = timeout_seconds

        # Check if targeting demo API
        self.is_demo_api = is_demo_api or ("/demo-api" in self.target_base_url)

        # Initial SSRF validation of base URL
        validate_target_url(self.target_base_url, is_demo_api=self.is_demo_api)

    async def execute_test(
        self, test: EdgeCaseTest, client: httpx.AsyncClient | None = None
    ) -> ProbeExecutionResult:
        """Executes a single edge case test safely."""
        full_url = f"{self.target_base_url}{test.endpoint_path}"
        method = test.method.upper()

        # Re-verify full URL for SSRF
        validate_target_url(full_url, is_demo_api=self.is_demo_api)

        # Safe mode dry-run for destructive methods
        if self.safe_mode and method in ("PUT", "PATCH", "DELETE"):
            return ProbeExecutionResult(
                test_id=test.test_id,
                endpoint_path=test.endpoint_path,
                method=test.method,
                category=test.category,
                description=test.description,
                actual_status_code=0,
                latency_ms=0.0,
                passed=True,
                request_payload={
                    "url": full_url,
                    "method": method,
                    "headers": test.headers,
                    "query_params": test.query_params,
                    "json_body": test.json_body,
                    "dry_run": True,
                },
                response_snippet="Skipped live execution (Safe Mode active — included in pytest export)",
                failure_reason=None,
                is_dry_run=True,
                is_critical_500=False,
            )

        start_time = time.perf_counter()
        own_client = False
        if client is None:
            client = httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=False)
            own_client = True

        actual_status_code: int | None = None
        latency_ms = 0.0
        response_snippet = ""
        passed = False
        is_critical_500 = False
        failure_reason: str | None = None

        try:
            formatted_url = full_url
            if "{" in formatted_url and "}" in formatted_url:
                formatted_url = formatted_url.replace("{product_id}", "1").replace("{id}", "1")

            headers = dict(test.headers)
            headers.setdefault("User-Agent", "SpecProbe-Reliability-Auditor/1.0")

            req_kwargs: dict[str, Any] = {
                "headers": headers,
                "params": test.query_params or None,
            }

            if test.json_body is not None:
                req_kwargs["json"] = test.json_body

            resp = await client.request(method, formatted_url, **req_kwargs)
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            actual_status_code = resp.status_code

            raw_text = resp.text
            response_snippet = raw_text[:500] if raw_text else f"[Empty response body with HTTP {actual_status_code}]"

            if actual_status_code >= 500:
                passed = False
                is_critical_500 = True
                failure_reason = (
                    f"CRITICAL 500: Server crashed with HTTP {actual_status_code} "
                    f"on edge-case payload without graceful error handling."
                )
            elif actual_status_code in test.expected_status_codes or actual_status_code in (400, 401, 403, 404, 422):
                passed = True
                failure_reason = None
            elif actual_status_code in (200, 201, 204):
                passed = False
                failure_reason = (
                    f"Validation Gap: Server returned HTTP {actual_status_code} Success "
                    f"instead of rejecting invalid edge-case input."
                )
            else:
                passed = False
                failure_reason = f"Unexpected response status HTTP {actual_status_code} (expected {test.expected_status_codes})."

        except httpx.TimeoutException:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            passed = False
            failure_reason = f"Request timed out after {self.timeout_seconds}s."
            response_snippet = "[Timeout Exception]"
        except httpx.ConnectError as e:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            passed = False
            failure_reason = f"Connection error: {e}"
            response_snippet = "[Connection Error]"
        except Exception as e:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            passed = False
            failure_reason = f"Execution error: {type(e).__name__}: {e}"
            response_snippet = f"[Exception: {e}]"
        finally:
            if own_client:
                await client.aclose()

        return ProbeExecutionResult(
            test_id=test.test_id,
            endpoint_path=test.endpoint_path,
            method=test.method,
            category=test.category,
            description=test.description,
            actual_status_code=actual_status_code,
            latency_ms=latency_ms,
            passed=passed,
            request_payload={
                "url": full_url,
                "method": method,
                "headers": test.headers,
                "query_params": test.query_params,
                "json_body": test.json_body,
                "dry_run": False,
            },
            response_snippet=response_snippet,
            failure_reason=failure_reason,
            is_dry_run=False,
            is_critical_500=is_critical_500,
        )

    async def run_suite(
        self,
        tests: list[EdgeCaseTest],
        concurrency: int = 4,
    ) -> ReliabilityScorecard:
        """Executes all tests with bounded concurrency and compiles the ReliabilityScorecard."""
        if not tests:
            return ReliabilityScorecard(
                overall_score=100,
                total_tests=0,
                passed_count=0,
                failed_count=0,
                dry_run_count=0,
                critical_findings=[],
                results=[],
            )

        semaphore = asyncio.Semaphore(concurrency)
        async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=False) as client:
            async def bounded_exec(t: EdgeCaseTest) -> ProbeExecutionResult:
                async with semaphore:
                    return await self.execute_test(t, client=client)

            results: list[ProbeExecutionResult] = await asyncio.gather(
                *(bounded_exec(t) for t in tests)
            )

        total = len(results)
        passed = sum(1 for r in results if r.passed and not r.is_dry_run)
        dry_runs = sum(1 for r in results if r.is_dry_run)
        failed = sum(1 for r in results if not r.passed and not r.is_dry_run)
        critical_500s = [r for r in results if r.is_critical_500]

        critical_findings: list[str] = [
            f"[{c.method.upper()} {c.endpoint_path}] {c.category}: {c.description} -> Triggered HTTP 500 crash"
            for c in critical_500s
        ]

        executed_count = total - dry_runs
        if executed_count > 0:
            base_score = (passed / executed_count) * 100.0
            penalty = len(critical_500s) * 8.0
            score = max(0, min(100, int(round(base_score - penalty))))
        else:
            score = 100

        return ReliabilityScorecard(
            overall_score=score,
            total_tests=total,
            passed_count=passed,
            failed_count=failed,
            dry_run_count=dry_runs,
            critical_findings=critical_findings,
            results=results,
        )
