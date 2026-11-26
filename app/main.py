"""
SpecProbe Main Application Server
FastAPI backend providing real-time Server-Sent Events (SSE) audit streaming,
vulnerable demo endpoints, pytest test suite export, and developer dashboard UI.
"""

from __future__ import annotations
import asyncio
import json
import logging
import os
from typing import AsyncGenerator
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.demo_api import DEMO_OPENAPI_SPEC, demo_router
from app.exporter import generate_pytest_suite
from app.generator import EdgeCaseGenerator
from app.parser import OpenAPIParseError, OpenAPIParser
from app.runner import ProbeRunner, SSRFProtectionError
from app.schemas import (
    AuditRequest,
    EdgeCaseTest,
    ReliabilityScorecard,
    SSEProgressEvent,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("specprobe.main")

app = FastAPI(
    title="SpecProbe API",
    description="Automated OpenAPI Edge-Case Tester and Reliability Auditor",
    version="1.0.0",
)

# Enable CORS for local testing
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount vulnerable demo router
app.include_router(demo_router)

# Locate static files directory
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def serve_index():
    """Serves the single-page developer dashboard."""
    index_file = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "SpecProbe API is running. UI dashboard will be mounted shortly."}


@app.get("/health")
async def health_check():
    """Service health check."""
    return {"status": "ok", "app": "SpecProbe", "version": "1.0.0"}


async def sse_audit_generator(audit_req: AuditRequest, request: Request) -> AsyncGenerator[str, None]:
    """
    Event stream generator that yields SSE events through each stage:
    1. Parsing OpenAPI spec
    2. Generating targeted edge cases
    3. Safely executing probes with SSRF and safe-mode guards
    4. Emitting complete ReliabilityScorecard
    """
    def sse_format(event: SSEProgressEvent) -> str:
        return f"data: {event.model_dump_json()}\n\n"

    try:
        yield sse_format(
            SSEProgressEvent(stage="parsing", message="Parsing OpenAPI specification...", progress_pct=10)
        )
        await asyncio.sleep(0.05)

        parser: OpenAPIParser
        target_base = audit_req.target_base_url or "http://127.0.0.1:8000"

        if (
            (audit_req.spec_url and "/demo-api" in audit_req.spec_url)
            or (not audit_req.spec_url and not audit_req.spec_content)
        ):
            parser = OpenAPIParser(DEMO_OPENAPI_SPEC)
            target_base = "http://127.0.0.1:8000"
            yield sse_format(
                SSEProgressEvent(
                    stage="parsing",
                    message="Loaded built-in Demo API specification (3 endpoints)",
                    progress_pct=25,
                )
            )
        elif audit_req.spec_content and audit_req.spec_content.strip():
            parser = OpenAPIParser.from_text(audit_req.spec_content)
        elif audit_req.spec_url and audit_req.spec_url.strip():
            yield sse_format(
                SSEProgressEvent(
                    stage="parsing",
                    message=f"Fetching remote spec from {audit_req.spec_url}...",
                    progress_pct=15,
                )
            )
            parser = await OpenAPIParser.from_url(audit_req.spec_url)
        else:
            raise OpenAPIParseError("Neither spec_url nor spec_content was provided.")

        endpoints = parser.extract_endpoints()
        if not endpoints:
            raise OpenAPIParseError("No valid operations/endpoints found in specification.")

        if not audit_req.target_base_url:
            spec_servers = parser.get_server_urls()
            if spec_servers:
                target_base = spec_servers[0]

        yield sse_format(
            SSEProgressEvent(
                stage="parsing",
                message=f"Parsed {len(endpoints)} endpoints successfully with local $refs resolved.",
                progress_pct=30,
                data={"endpoint_count": len(endpoints), "target_base": target_base},
            )
        )
        await asyncio.sleep(0.05)

        yield sse_format(
            SSEProgressEvent(
                stage="generating",
                message=f"Generating edge cases across boundary, type mismatch, injection, missing fields, and auth...",
                progress_pct=40,
            )
        )
        await asyncio.sleep(0.05)

        generator = EdgeCaseGenerator()
        all_tests: list[EdgeCaseTest] = []

        for idx, ep in enumerate(endpoints, 1):
            if await request.is_disconnected():
                logger.info("Client disconnected during test generation.")
                return

            ep_tests = await generator.generate_for_endpoint(ep)
            all_tests.extend(ep_tests)
            pct = 40 + int((idx / len(endpoints)) * 25)
            yield sse_format(
                SSEProgressEvent(
                    stage="generating",
                    message=f"Synthesized {len(ep_tests)} edge-case tests for [{ep.method} {ep.path}] ({idx}/{len(endpoints)})",
                    progress_pct=pct,
                )
            )
            await asyncio.sleep(0.02)

        yield sse_format(
            SSEProgressEvent(
                stage="generating",
                message=f"Total {len(all_tests)} edge-case tests generated successfully.",
                progress_pct=65,
                data={"total_tests": len(all_tests)},
            )
        )
        await asyncio.sleep(0.05)

        yield sse_format(
            SSEProgressEvent(
                stage="probing",
                message=f"Safely executing probes against {target_base} (Safe Mode: {audit_req.safe_mode})...",
                progress_pct=70,
            )
        )

        is_demo = (
            any(ep.path.startswith("/demo-api") for ep in endpoints)
            or bool(audit_req.spec_url and "/demo-api" in audit_req.spec_url)
        )

        runner = ProbeRunner(
            target_base_url=target_base,
            safe_mode=audit_req.safe_mode,
            timeout_seconds=8.0,
            is_demo_api=is_demo,
        )

        scorecard = await runner.run_suite(all_tests, concurrency=4)

        yield sse_format(
            SSEProgressEvent(
                stage="probing",
                message=f"Probing complete. {scorecard.passed_count} passed, {scorecard.failed_count} failed, "
                        f"{len(scorecard.critical_findings)} critical 500 crashes caught.",
                progress_pct=95,
            )
        )
        await asyncio.sleep(0.05)

        # --- STAGE 4: COMPLETE ---
        yield sse_format(
            SSEProgressEvent(
                stage="complete",
                message=f"Reliability audit complete! Overall Score: {scorecard.overall_score}/100",
                progress_pct=100,
                data=scorecard.model_dump(),
            )
        )

    except SSRFProtectionError as ssrf_err:
        logger.warning(f"SSRF Protection triggered: {ssrf_err}")
        yield sse_format(
            SSEProgressEvent(
                stage="error",
                message=f"Security Guardrail: {ssrf_err}",
                progress_pct=100,
            )
        )
    except OpenAPIParseError as parse_err:
        logger.warning(f"OpenAPI Parse error: {parse_err}")
        yield sse_format(
            SSEProgressEvent(
                stage="error",
                message=f"Specification Error: {parse_err}",
                progress_pct=100,
            )
        )
    except Exception as e:
        logger.exception("Unexpected error during audit stream")
        yield sse_format(
            SSEProgressEvent(
                stage="error",
                message=f"Audit failed unexpectedly: {type(e).__name__}: {e}",
                progress_pct=100,
            )
        )


@app.post("/api/audit/stream")
async def audit_stream(request: Request, audit_req: AuditRequest):
    """
    Initiates an automated reliability audit and streams live progress
    via Server-Sent Events (SSE).
    """
    return StreamingResponse(
        sse_audit_generator(audit_req, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/export/pytest")
async def export_pytest(payload: dict):
    """
    Exports generated edge-case tests into a downloadable, runnable test_specprobe.py file.
    Expects JSON: { "tests": [...], "target_base_url": "..." }
    """
    raw_tests = payload.get("tests", [])
    target_base = payload.get("target_base_url", "http://127.0.0.1:8000")

    tests: list[EdgeCaseTest] = []
    for t in raw_tests:
        try:
            tests.append(EdgeCaseTest.model_validate(t))
        except Exception:
            continue

    if not tests:
        raise HTTPException(status_code=400, detail="No valid test cases provided for export.")

    code_content = generate_pytest_suite(tests, target_base_url=target_base)
    return Response(
        content=code_content,
        media_type="text/x-python",
        headers={"Content-Disposition": "attachment; filename=test_specprobe.py"},
    )
