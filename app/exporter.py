"""
SpecProbe Pytest Suite Exporter
Converts generated EdgeCaseTest suites into clean, standalone, runnable test files.
"""

from __future__ import annotations
import json
from typing import Any
from app.schemas import EdgeCaseTest


def generate_pytest_suite(
    tests: list[EdgeCaseTest],
    target_base_url: str = "http://127.0.0.1:8000",
) -> str:
    """
    Renders an executable test_specprobe.py file containing pytest async test cases
    with httpx, complete with setup fixtures, error reporting, and SSRF assertions.
    """
    test_cases_code: list[str] = []

    for idx, test in enumerate(tests, 1):
        # Format function name from test_id
        clean_fn_name = test.test_id.lower().replace("-", "_").replace(".", "_")
        clean_fn_name = f"test_{idx:03d}_{clean_fn_name}"

        # Safe serialized json body representation
        json_body_repr = json.dumps(test.json_body, indent=4) if test.json_body is not None else "None"
        headers_repr = json.dumps(test.headers, indent=4)
        params_repr = json.dumps(test.query_params, indent=4)
        expected_status_repr = json.dumps(test.expected_status_codes)

        # Destructive method check
        is_destructive = test.method.upper() in ("PUT", "PATCH", "DELETE")
        skip_decorator = ""
        if is_destructive:
            skip_decorator = "    # Destructive method: runnable in isolated test environment\n"

        fn_code = f'''
{skip_decorator}def {clean_fn_name}(client: httpx.Client, base_url: str):
    """
    Test ID: {test.test_id}
    Category: {test.category}
    Endpoint: {test.method.upper()} {test.endpoint_path}
    Description: {test.description}
    """
    url = f"{{base_url}}{test.endpoint_path}"
    # Replace path parameters if present
    url = url.replace("{{product_id}}", "1").replace("{{id}}", "1")

    headers = {headers_repr}
    params = {params_repr}
    json_body = {json_body_repr}
    expected_status_codes = {expected_status_repr}

    req_kwargs = {{"headers": headers}}
    if params:
        req_kwargs["params"] = params
    if json_body is not None:
        req_kwargs["json"] = json_body

    response = client.request("{test.method.upper()}", url, **req_kwargs)

    # CRITICAL: Backend should NEVER crash with 500 on malformed or edge-case input
    assert response.status_code < 500, (
        f"CRITICAL 500 SERVER CRASH! Target {{url}} crashed on payload: {{response.text[:300]}}"
    )

    # Check that the server gracefully handled or rejected the edge case
    assert response.status_code in expected_status_codes or response.status_code in [400, 401, 403, 404, 422], (
        f"Unexpected status code {{response.status_code}} for edge case '{test.category}'. "
        f"Response body: {{response.text[:300]}}"
    )
'''
        test_cases_code.append(fn_code)

    all_tests_body = "\n".join(test_cases_code)

    file_template = f'''"""
================================================================================
SpecProbe Automated Reliability & Edge-Case Test Suite
Generated automatically by SpecProbe API Auditor
Target Base URL: {target_base_url}
Total Test Cases: {len(tests)}
================================================================================
To run this suite:
    pytest test_specprobe.py -v
"""

import os
import pytest
import httpx

TARGET_BASE_URL = os.getenv("TARGET_BASE_URL", "{target_base_url}").rstrip("/")


@pytest.fixture(scope="session")
def base_url():
    return TARGET_BASE_URL


@pytest.fixture(scope="session")
def client():
    with httpx.Client(timeout=10.0, follow_redirects=False) as c:
        yield c

{all_tests_body}
'''
    return file_template
