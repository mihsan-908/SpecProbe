"""
SpecProbe Pydantic v2 Core Contracts and Schemas
Strict validation models for OpenAPI endpoint specs, generated edge cases, probe results, and scorecards.
"""

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

EdgeCaseCategory = Literal[
    "boundary",
    "type_mismatch",
    "missing_required",
    "injection_string",
    "auth_missing"
]


class EndpointSpec(BaseModel):
    """Normalized representation of an OpenAPI operation."""
    model_config = ConfigDict(extra="ignore")

    method: str = Field(..., description="HTTP Method (GET, POST, PUT, DELETE, PATCH, etc.)")
    path: str = Field(..., description="Endpoint path relative to base server (e.g. /products)")
    summary: str = Field(default="", description="Endpoint summary or description")
    parameters: list[dict[str, Any]] = Field(default_factory=list, description="Query/path/header parameters")
    request_body_schema: dict[str, Any] | None = Field(default=None, description="Resolved JSON schema of request body")
    expected_responses: dict[str, Any] = Field(default_factory=dict, description="Status codes and schemas defined in spec")
    security: list[dict[str, Any]] = Field(default_factory=list, description="Security schemes required by operation")


class EdgeCaseTest(BaseModel):
    """Generated test case targeting a specific edge-case or failure mode."""
    model_config = ConfigDict(extra="ignore")

    test_id: str = Field(..., description="Unique test identifier")
    endpoint_path: str = Field(..., description="Target endpoint path")
    method: str = Field(..., description="HTTP method")
    category: EdgeCaseCategory = Field(..., description="Category of edge-case test")
    description: str = Field(..., description="Explanation of what edge-case this test probes")
    headers: dict[str, str] = Field(default_factory=dict, description="HTTP request headers to send")
    query_params: dict[str, Any] = Field(default_factory=dict, description="URL query parameters to send")
    json_body: Any = Field(default=None, description="JSON body payload to send (or None)")
    expected_status_codes: list[int] = Field(
        default_factory=lambda: [400, 422],
        description="Expected status codes (e.g., 400 Bad Request, 422 Unprocessable Entity)"
    )


class EdgeCaseTestSuite(BaseModel):
    """Wrapper used for LLM generation validation."""
    model_config = ConfigDict(extra="ignore")

    tests: list[EdgeCaseTest] = Field(..., description="List of generated edge case tests")


class ProbeExecutionResult(BaseModel):
    """Result of running an EdgeCaseTest against the target API."""
    model_config = ConfigDict(extra="ignore")

    test_id: str
    endpoint_path: str
    method: str
    category: EdgeCaseCategory
    description: str
    actual_status_code: int | None = None
    latency_ms: float = 0.0
    passed: bool
    request_payload: dict[str, Any] = Field(default_factory=dict)
    response_snippet: str = ""
    failure_reason: str | None = None
    is_dry_run: bool = False
    is_critical_500: bool = False


class ReliabilityScorecard(BaseModel):
    """Comprehensive reliability assessment scorecard."""
    model_config = ConfigDict(extra="ignore")

    overall_score: int = Field(ge=0, le=100, description="Reliability score from 0 to 100")
    total_tests: int = 0
    passed_count: int = 0
    failed_count: int = 0
    dry_run_count: int = 0
    critical_findings: list[str] = Field(default_factory=list)
    results: list[ProbeExecutionResult] = Field(default_factory=list)


class AuditRequest(BaseModel):
    """Request payload for starting an audit."""
    model_config = ConfigDict(extra="ignore")

    spec_url: str | None = Field(default=None, description="Remote OpenAPI JSON/YAML URL")
    spec_content: str | None = Field(default=None, description="Pasted raw JSON/YAML spec text")
    target_base_url: str | None = Field(default=None, description="Base URL of target API to probe")
    safe_mode: bool = Field(default=True, description="When True, blocks live PUT/PATCH/DELETE on external hosts")


class SSEProgressEvent(BaseModel):
    """Progress event payload streamed over Server-Sent Events."""
    stage: Literal["parsing", "generating", "probing", "complete", "error"]
    message: str
    progress_pct: int = 0
    data: Any = None
