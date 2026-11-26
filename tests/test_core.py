"""
SpecProbe Core Test Suite
Comprehensive unit and integration tests covering:
1. OpenAPI 3.0/3.1 parsing and recursive $ref resolution
2. SSRF firewall and private IP blocking
3. Safe mode dry-run interception for destructive methods
4. Pydantic v2 contract enforcement and repair loop
5. Pytest suite code generator
6. Built-in vulnerable Demo API failure reproduction
"""

import json
import pytest
import httpx
from app.demo_api import DEMO_OPENAPI_SPEC
from app.exporter import generate_pytest_suite
from app.generator import EdgeCaseGenerator, clean_llm_json_response
from app.main import app
from app.parser import OpenAPIParser, OpenAPIParseError
from app.runner import ProbeRunner, SSRFProtectionError, is_ip_private_or_loopback, validate_target_url
from app.schemas import EdgeCaseTest, EndpointSpec


# ==============================================================================
# 1. PARSER & $REF TESTS
# ==============================================================================

def test_parser_with_demo_spec():
    """Verify parser extracts endpoints and resolves local $refs correctly."""
    parser = OpenAPIParser(DEMO_OPENAPI_SPEC)
    endpoints = parser.extract_endpoints()

    assert len(endpoints) >= 3
    paths = {ep.path for ep in endpoints}
    assert "/demo-api/products" in paths
    assert "/demo-api/orders" in paths

    # Check request body schema resolved from $ref
    order_ep = next(ep for ep in endpoints if ep.path == "/demo-api/orders" and ep.method == "POST")
    assert order_ep.request_body_schema is not None
    assert "properties" in order_ep.request_body_schema
    assert "customer" in order_ep.request_body_schema["properties"]
    # Verify nested CustomerInfo $ref was deep resolved
    customer_schema = order_ep.request_body_schema["properties"]["customer"]
    assert "properties" in customer_schema
    assert "email" in customer_schema["properties"]


def test_parser_yaml_support():
    """Verify parser seamlessly handles YAML specs."""
    yaml_content = """
    openapi: 3.0.0
    info:
      title: Simple YAML API
      version: 1.0.0
    paths:
      /status:
        get:
          summary: Get system status
          responses:
            '200':
              description: Healthy
    """
    parser = OpenAPIParser.from_text(yaml_content)
    endpoints = parser.extract_endpoints()
    assert len(endpoints) == 1
    assert endpoints[0].path == "/status"
    assert endpoints[0].method == "GET"


def test_parser_cycle_detection():
    """Verify parser handles recursive $ref without recursion crash."""
    recursive_doc = {
        "openapi": "3.0.0",
        "info": {"title": "Recursive Node API", "version": "1.0.0"},
        "paths": {
            "/tree": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/TreeNode"}
                            }
                        }
                    },
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
        "components": {
            "schemas": {
                "TreeNode": {
                    "type": "object",
                    "properties": {
                        "value": {"type": "string"},
                        "child": {"$ref": "#/components/schemas/TreeNode"},
                    },
                }
            }
        },
    }
    parser = OpenAPIParser(recursive_doc)
    endpoints = parser.extract_endpoints()
    assert len(endpoints) == 1
    schema = endpoints[0].request_body_schema
    assert schema["properties"]["child"]["type"] == "object"


# ==============================================================================
# 2. SSRF PROTECTION TESTS
# ==============================================================================

def test_ssrf_ip_checks():
    """Verify is_ip_private_or_loopback identifies restricted IP ranges."""
    assert is_ip_private_or_loopback("127.0.0.1") is True
    assert is_ip_private_or_loopback("10.0.0.5") is True
    assert is_ip_private_or_loopback("192.168.1.1") is True
    assert is_ip_private_or_loopback("172.16.0.1") is True
    assert is_ip_private_or_loopback("169.254.169.254") is True
    assert is_ip_private_or_loopback("::1") is True
    # Public IP should not be flagged as private
    assert is_ip_private_or_loopback("8.8.8.8") is False


def test_ssrf_target_validation():
    """Verify validate_target_url blocks internal targets but allows demo API."""
    # Local demo API allowed
    validate_target_url("http://127.0.0.1:8000/demo-api/products", is_demo_api=True)
    validate_target_url("http://localhost:8000/demo-api/orders", is_demo_api=False)
    validate_target_url("http://127.0.0.1:8000", is_demo_api=True)

    # External targets pointing to loopback must be blocked
    with pytest.raises(SSRFProtectionError):
        validate_target_url("http://127.0.0.1:8000/admin/secrets", is_demo_api=False)

    with pytest.raises(SSRFProtectionError):
        validate_target_url("http://localhost:9000/internal", is_demo_api=False)


def test_probe_runner_demo_api_init():
    """Verify ProbeRunner permits target_base_url with is_demo_api=True."""
    runner = ProbeRunner(target_base_url="http://127.0.0.1:8000", is_demo_api=True)
    assert runner.is_demo_api is True


# ==============================================================================
# 3. SAFE MODE & RUNNER TESTS
# ==============================================================================

@pytest.mark.asyncio
async def test_safe_mode_dry_run():
    """Verify safe_mode intercepts PUT/PATCH/DELETE on external hosts."""
    runner = ProbeRunner(target_base_url="https://api.github.com", safe_mode=True)
    delete_test = EdgeCaseTest(
        test_id="TC-delete-01",
        endpoint_path="/repos/test/repo",
        method="DELETE",
        category="boundary",
        description="Destructive deletion check",
    )
    result = await runner.execute_test(delete_test)
    assert result.is_dry_run is True
    assert result.passed is True
    assert result.actual_status_code in (0, None)
    assert "Safe Mode active" in result.response_snippet


# ==============================================================================
# 4. GENERATOR & PYDANTIC CONTRACT TESTS
# ==============================================================================

@pytest.mark.asyncio
async def test_heuristic_generator_coverage():
    """Verify heuristic generator yields all 5 required edge categories."""
    generator = EdgeCaseGenerator()
    ep = EndpointSpec(
        method="POST",
        path="/items",
        summary="Create item",
        request_body_schema={
            "type": "object",
            "required": ["name", "price"],
            "properties": {
                "name": {"type": "string"},
                "price": {"type": "number"},
            },
        },
    )
    tests = await generator.generate_for_endpoint(ep)
    assert len(tests) >= 5

    categories = {t.category for t in tests}
    assert "boundary" in categories
    assert "type_mismatch" in categories
    assert "missing_required" in categories
    assert "injection_string" in categories
    assert "auth_missing" in categories

    # Verify all generated tests strictly conform to Pydantic v2
    for t in tests:
        assert isinstance(EdgeCaseTest.model_validate(t), EdgeCaseTest)


def test_clean_llm_json():
    """Verify markdown code fences are stripped cleanly."""
    fenced = "```json\n{\"tests\": []}\n```"
    assert clean_llm_json_response(fenced) == '{"tests": []}'

    plain = '{"tests": []}'
    assert clean_llm_json_response(plain) == '{"tests": []}'


# ==============================================================================
# 5. PYTEST EXPORTER TESTS
# ==============================================================================

def test_pytest_exporter_compiles():
    """Verify generated test suite string is syntactically valid Python."""
    tests = [
        EdgeCaseTest(
            test_id="TC-test-01",
            endpoint_path="/products",
            method="POST",
            category="boundary",
            description="Boundary probe test",
            headers={"Content-Type": "application/json"},
            query_params={},
            json_body={"price": -1},
            expected_status_codes=[400, 422],
        )
    ]
    code = generate_pytest_suite(tests, target_base_url="http://127.0.0.1:8000")
    assert "def test_001_tc_test_01" in code
    assert "pytest" in code
    # Must compile without SyntaxError
    compiled = compile(code, "<string>", "exec")
    assert compiled is not None


# ==============================================================================
# 6. DEMO API VULNERABILITY REPRODUCTION
# ==============================================================================

@pytest.mark.asyncio
async def test_demo_api_catches_500_vulnerabilities():
    """Verify built-in Demo API reproduces the exact backend flaws for evaluation."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Negative offset crash
        with pytest.raises(ValueError):
            await client.get("/demo-api/products?offset=-1")

        # 2. Price <= 0 ZeroDivision crash
        with pytest.raises(ZeroDivisionError):
            await client.post("/demo-api/products", json={"name": "Widget", "price": 0})

        # 3. Missing name KeyError crash
        with pytest.raises(KeyError):
            await client.post("/demo-api/products", json={"price": 10.0})

        # 4. Zero quantity crash in orders
        with pytest.raises(ZeroDivisionError):
            await client.post(
                "/demo-api/orders",
                json={"product_id": 1, "quantity": 0, "customer": {"email": "user@test.com", "tier": "gold"}},
            )
