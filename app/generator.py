"""
SpecProbe Edge-Case Test Generator
Generates targeted reliability tests for OpenAPI endpoints using Gemini/LLM
with a strict 1-shot Pydantic repair loop and deterministic heuristic fallback.
"""

from __future__ import annotations
import json
import logging
import os
import re
import time
from typing import Any
import httpx
from pydantic import ValidationError

from app.schemas import (
    EdgeCaseCategory,
    EdgeCaseTest,
    EdgeCaseTestSuite,
    EndpointSpec,
)

logger = logging.getLogger("specprobe.generator")

PROMPT_VERSION = "v1.0"

SYSTEM_PROMPT = f"""
You are SpecProbe AI (Prompt Version: {PROMPT_VERSION}), an elite REST API reliability auditor and security edge-case engineer.
Your task is to analyze OpenAPI operation specifications and generate targeted edge-case test payloads to probe reliability, input validation, and server crash resistance.

You MUST test across these 5 categories:
1. 'boundary': Min/max extremes, 0, negative numbers, empty strings, max length overflow.
2. 'type_mismatch': Strings where integers/numbers are expected, arrays where objects are expected, boolean where string is expected.
3. 'missing_required': Payloads omitting required fields or nested objects. (If an endpoint has no required query/body parameters, set expected_status_codes=[200, 400, 422]).
4. 'injection_string': Benign boundary injection test strings like `"' OR '1'='1"`, `"<script>alert(1)</script>"`, `"../../etc/passwd"`, or format strings `"%s%s%s%s"`.
5. 'auth_missing': Requests omitting authorization headers, sending malformed headers, or invalid bearer tokens. (If an endpoint defines no security requirements, allow 200 alongside [401, 403, 400] in expected_status_codes).

Output MUST be a single raw JSON object conforming strictly to:
{{
  "tests": [
    {{
      "test_id": "TC-<short-slug>",
      "endpoint_path": "<path>",
      "method": "<METHOD>",
      "category": "<boundary | type_mismatch | missing_required | injection_string | auth_missing>",
      "description": "<Concise explanation of what vulnerability/edge-case is tested>",
      "headers": {{}},
      "query_params": {{}},
      "json_body": {{}} or null,
      "expected_status_codes": [400, 422]
    }}
  ]
}}
Do NOT output markdown backticks, explanations, or commentary outside the JSON object.
"""


def clean_llm_json_response(raw_text: str) -> str:
    """Strips markdown code fences and extraneous text from LLM response."""
    text = raw_text.strip()
    # Match ```json ... ``` or ``` ... ```
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        text = match.group(1).strip()
    return text


class EdgeCaseGenerator:
    """Orchestrates edge-case test generation across Gemini, OpenRouter, and Heuristics."""

    def __init__(self):
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    def generate_heuristic_tests(self, endpoint: EndpointSpec) -> list[EdgeCaseTest]:
        """
        High-fidelity deterministic synthesizer that guarantees zero crashes and high
        test yield even if no API keys are provided or LLM services are unreachable.
        """
        tests: list[EdgeCaseTest] = []
        slug = f"{endpoint.method.lower()}-{endpoint.path.strip('/').replace('/', '-').replace('{', '').replace('}', '')}"
        method = endpoint.method.upper()
        path = endpoint.path

        # 1. Boundary Test
        boundary_query: dict[str, Any] = {}
        boundary_body: dict[str, Any] | None = None
        desc_boundary = "Boundary condition test with extreme values"

        for p in endpoint.parameters:
            p_name = p.get("name", "param")
            p_in = p.get("in", "query")
            schema = p.get("schema", {})
            p_type = schema.get("type", "string")

            if p_in == "query":
                if p_type in ("integer", "number"):
                    boundary_query[p_name] = -1
                    desc_boundary = f"Negative integer boundary check on query parameter '{p_name}'"
                else:
                    boundary_query[p_name] = ""

        if endpoint.request_body_schema and isinstance(endpoint.request_body_schema, dict):
            props = endpoint.request_body_schema.get("properties", {})
            boundary_body = {}
            for prop_name, prop_spec in props.items():
                ptype = prop_spec.get("type", "string") if isinstance(prop_spec, dict) else "string"
                if ptype in ("integer", "number"):
                    boundary_body[prop_name] = 0
                elif ptype == "string":
                    boundary_body[prop_name] = "A" * 5000  # Buffer boundary overflow
                else:
                    boundary_body[prop_name] = None
            desc_boundary = "Boundary condition with 0 numeric values and max string length"

        tests.append(
            EdgeCaseTest(
                test_id=f"TC-{slug}-boundary-01",
                endpoint_path=path,
                method=method,
                category="boundary",
                description=desc_boundary,
                headers={"Content-Type": "application/json"} if boundary_body is not None else {},
                query_params=boundary_query,
                json_body=boundary_body,
                expected_status_codes=[400, 422],
            )
        )

        # 2. Type Mismatch Test
        mismatch_query: dict[str, Any] = {}
        mismatch_body: dict[str, Any] | None = None
        desc_type = "Type mismatch test with incompatible data types"

        for p in endpoint.parameters:
            if p.get("in") == "query":
                p_name = p.get("name", "param")
                schema = p.get("schema", {})
                if schema.get("type") in ("integer", "number"):
                    mismatch_query[p_name] = "not_a_number_string"
                    desc_type = f"Type mismatch: string supplied for integer query param '{p_name}'"

        if endpoint.request_body_schema and isinstance(endpoint.request_body_schema, dict):
            props = endpoint.request_body_schema.get("properties", {})
            mismatch_body = {}
            for prop_name, prop_spec in props.items():
                ptype = prop_spec.get("type", "string") if isinstance(prop_spec, dict) else "string"
                if ptype in ("integer", "number"):
                    mismatch_body[prop_name] = "INVALID_STRING_VALUE"
                else:
                    mismatch_body[prop_name] = ["unexpected", "nested", "array"]
            desc_type = "Type mismatch: string sent for numeric field and array for scalar"

        tests.append(
            EdgeCaseTest(
                test_id=f"TC-{slug}-type-02",
                endpoint_path=path,
                method=method,
                category="type_mismatch",
                description=desc_type,
                headers={"Content-Type": "application/json"} if mismatch_body is not None else {},
                query_params=mismatch_query,
                json_body=mismatch_body,
                expected_status_codes=[400, 422],
            )
        )

        # 3. Missing Required Fields Test
        missing_body: dict[str, Any] | None = None
        missing_query: dict[str, Any] = {}
        has_required_query = any(p.get("required") and p.get("in") == "query" for p in endpoint.parameters)
        has_required_body = bool(
            endpoint.request_body_schema
            and isinstance(endpoint.request_body_schema, dict)
            and endpoint.request_body_schema.get("required")
        )
        has_required = has_required_query or has_required_body

        if has_required:
            desc_missing = "Omission of required parameters or fields"
            expected_status_missing = [400, 422]
        else:
            desc_missing = "Omission test on optional endpoint parameters (graceful 200/400/422 allowed)"
            expected_status_missing = [200, 400, 422]

        # Check required parameters
        for p in endpoint.parameters:
            if p.get("required") and p.get("in") == "query":
                # Intentionally omit
                desc_missing = f"Omission of required query param '{p.get('name')}'"

        if endpoint.request_body_schema and isinstance(endpoint.request_body_schema, dict):
            required_fields = endpoint.request_body_schema.get("required", [])
            props = endpoint.request_body_schema.get("properties", {})
            missing_body = {}
            # Include only non-required fields, omitting required ones
            for prop_name, prop_spec in props.items():
                if prop_name not in required_fields:
                    missing_body[prop_name] = "optional_sample"
            if required_fields:
                desc_missing = f"Request body omitting required fields: {required_fields}"

        tests.append(
            EdgeCaseTest(
                test_id=f"TC-{slug}-missing-03",
                endpoint_path=path,
                method=method,
                category="missing_required",
                description=desc_missing,
                headers={"Content-Type": "application/json"} if missing_body is not None else {},
                query_params=missing_query,
                json_body=missing_body if missing_body is not None else {},
                expected_status_codes=expected_status_missing,
            )
        )

        # 4. Injection String Test
        injection_query: dict[str, Any] = {}
        injection_body: dict[str, Any] | None = None

        for p in endpoint.parameters:
            if p.get("in") == "query":
                injection_query[p.get("name", "q")] = "'; DROP TABLE users; --"

        if endpoint.request_body_schema and isinstance(endpoint.request_body_schema, dict):
            props = endpoint.request_body_schema.get("properties", {})
            injection_body = {}
            for prop_name in props.keys():
                injection_body[prop_name] = "<script>alert('specprobe_xss')</script> ' OR 1=1 --"

        tests.append(
            EdgeCaseTest(
                test_id=f"TC-{slug}-inject-04",
                endpoint_path=path,
                method=method,
                category="injection_string",
                description="SQL/XSS benign injection payload into query and body inputs",
                headers={"Content-Type": "application/json"} if injection_body is not None else {},
                query_params=injection_query,
                json_body=injection_body,
                expected_status_codes=[400, 422],
            )
        )

        # 5. Auth / Header Test
        has_security = bool(endpoint.security)
        if has_security:
            expected_status_auth = [401, 403, 400]
            desc_auth = "Probe endpoint with invalid or malformed bearer authorization header"
        else:
            expected_status_auth = [200, 401, 403, 400]
            desc_auth = "Probe open/unauthenticated endpoint with arbitrary bearer authorization header"

        tests.append(
            EdgeCaseTest(
                test_id=f"TC-{slug}-auth-05",
                endpoint_path=path,
                method=method,
                category="auth_missing",
                description=desc_auth,
                headers={"Authorization": "Bearer specprobe_invalid_dummy_token_999"},
                query_params={},
                json_body=None,
                expected_status_codes=expected_status_auth,
            )
        )

        return tests

    async def _call_gemini_raw(self, prompt: str) -> str:
        """Calls Google Gemini API via official endpoint with httpx."""
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={self.gemini_api_key}"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "")
        raise ValueError("Empty or invalid candidate returned by Gemini API")

    async def _call_openrouter_raw(self, prompt: str) -> str:
        """Calls OpenRouter API as a secondary fallback."""
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "google/gemini-2.5-flash",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
        }
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    async def generate_for_endpoint(self, endpoint: EndpointSpec) -> list[EdgeCaseTest]:
        """
        Generates edge-case tests for a single endpoint using LLM if configured,
        applying 1-shot Pydantic repair if necessary, falling back to heuristics on error.
        """
        # If no API key configured, use deterministic heuristic generator directly
        if not self.gemini_api_key and not self.openrouter_api_key:
            return self.generate_heuristic_tests(endpoint)

        user_prompt = f"""
Generate 5 targeted reliability edge-case tests for this OpenAPI endpoint:
METHOD: {endpoint.method}
PATH: {endpoint.path}
SUMMARY: {endpoint.summary}
PARAMETERS: {json.dumps(endpoint.parameters)}
REQUEST BODY SCHEMA: {json.dumps(endpoint.request_body_schema)}
EXPECTED RESPONSES: {json.dumps(endpoint.expected_responses)}
"""
        full_prompt = f"{SYSTEM_PROMPT}\n\n{user_prompt}"

        # Turn 1: Initial Generation
        try:
            if self.gemini_api_key:
                raw_output = await self._call_gemini_raw(full_prompt)
            else:
                raw_output = await self._call_openrouter_raw(full_prompt)

            cleaned = clean_llm_json_response(raw_output)
            suite = EdgeCaseTestSuite.model_validate_json(cleaned)
            if suite.tests:
                return suite.tests
        except (ValidationError, Exception) as err:
            logger.warning(f"Initial LLM generation failed for {endpoint.path}: {err}. Initiating 1-shot repair...")

            # Turn 2: 1-Shot Repair Prompt
            try:
                repair_prompt = f"""
{SYSTEM_PROMPT}

Your previous output failed Pydantic v2 schema validation with error:
{err}

Previous invalid output was:
{raw_output if 'raw_output' in locals() else 'None'}

Please correct the JSON output so it strictly adheres to EdgeCaseTestSuite schema:
{{"tests": [...]}}
Return ONLY the corrected raw JSON object.
"""
                if self.gemini_api_key:
                    repaired_raw = await self._call_gemini_raw(repair_prompt)
                else:
                    repaired_raw = await self._call_openrouter_raw(repair_prompt)

                cleaned_repair = clean_llm_json_response(repaired_raw)
                suite = EdgeCaseTestSuite.model_validate_json(cleaned_repair)
                if suite.tests:
                    return suite.tests
            except Exception as repair_err:
                logger.error(f"1-Shot repair also failed: {repair_err}. Falling back to deterministic heuristic suite.")

        # Fallback to high-yield heuristic suite on any failure
        return self.generate_heuristic_tests(endpoint)

    async def generate_for_all(self, endpoints: list[EndpointSpec]) -> list[EdgeCaseTest]:
        """Generates test cases for all given endpoints."""
        all_tests: list[EdgeCaseTest] = []
        for ep in endpoints:
            ep_tests = await self.generate_for_endpoint(ep)
            all_tests.extend(ep_tests)
        return all_tests
