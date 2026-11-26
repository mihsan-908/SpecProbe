"""
SpecProbe OpenAPI 3.0 / 3.1 Parser & Recursive $ref Resolver
Normalizes OpenAPI specs (JSON or YAML) into EndpointSpec models.
"""

from __future__ import annotations
import json
import logging
import textwrap
from typing import Any
import httpx
import yaml
from app.schemas import EndpointSpec

logger = logging.getLogger("specprobe.parser")


class OpenAPIParseError(Exception):
    """Raised when parsing OpenAPI document fails."""
    pass


class OpenAPIParser:
    """Parses and normalizes OpenAPI 3.0/3.1 and Swagger 2.0 documents."""

    def __init__(self, raw_doc: dict[str, Any]):
        self.doc = raw_doc
        self._ref_cache: dict[str, Any] = {}

    @classmethod
    def from_text(cls, content: str) -> OpenAPIParser:
        """Parse raw JSON or YAML text."""
        cleaned = textwrap.dedent(content).strip()
        if not cleaned:
            raise OpenAPIParseError("OpenAPI specification text is empty.")

        # Try JSON first
        if cleaned.startswith("{") or cleaned.startswith("["):
            try:
                data = json.loads(cleaned)
                if isinstance(data, dict):
                    return cls(data)
            except json.JSONDecodeError:
                pass

        # Fallback to YAML
        try:
            data = yaml.safe_load(cleaned)
            if not isinstance(data, dict):
                raise OpenAPIParseError("Parsed YAML is not an object/dictionary.")
            return cls(data)
        except Exception as e:
            raise OpenAPIParseError(f"Failed to parse specification as JSON or YAML: {e}")

    @classmethod
    async def from_url(cls, url: str, timeout: float = 15.0) -> OpenAPIParser:
        """Fetch and parse OpenAPI specification from remote URL."""
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return cls.from_text(resp.text)

    def resolve_ref(self, ref: str, visited: set[str] | None = None) -> Any:
        """
        Recursively resolves local JSON pointers like '#/components/schemas/Pet'
        with cycle detection.
        """
        if visited is None:
            visited = set()

        if ref in visited:
            # Prevent infinite recursion on recursive models
            return {"type": "object", "description": f"Recursive reference to {ref}"}

        if ref in self._ref_cache:
            return self._ref_cache[ref]

        if not ref.startswith("#/"):
            # External or non-standard refs returned as-is
            return {"$ref": ref}

        parts = ref[2:].split("/")
        current: Any = self.doc
        for part in parts:
            # Handle encoded characters in JSON pointer: ~1 for '/', ~0 for '~'
            part = part.replace("~1", "/").replace("~0", "~")
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                logger.warning(f"Failed to resolve ref {ref} at component '{part}'")
                return {"$ref": ref}

        new_visited = visited | {ref}
        resolved = self.deep_resolve(current, new_visited)
        self._ref_cache[ref] = resolved
        return resolved

    def deep_resolve(self, obj: Any, visited: set[str] | None = None) -> Any:
        """Recursively traverses dictionary/list structures to resolve nested $refs."""
        if visited is None:
            visited = set()

        if isinstance(obj, dict):
            if "$ref" in obj and isinstance(obj["$ref"], str):
                ref_str = obj["$ref"]
                resolved = self.resolve_ref(ref_str, visited)
                # If there are sibling keys in OpenAPI 3.1, merge them
                if isinstance(resolved, dict):
                    merged = dict(resolved)
                    for k, v in obj.items():
                        if k != "$ref":
                            merged[k] = self.deep_resolve(v, visited)
                    return merged
                return resolved

            return {k: self.deep_resolve(v, visited) for k, v in obj.items()}

        elif isinstance(obj, list):
            return [self.deep_resolve(item, visited) for item in obj]

        return obj

    def get_server_urls(self) -> list[str]:
        """Extract base server URLs defined in the spec."""
        servers = self.doc.get("servers", [])
        urls: list[str] = []
        if isinstance(servers, list):
            for s in servers:
                if isinstance(s, dict) and "url" in s:
                    urls.append(str(s["url"]))

        # Check swagger 2.0 basePath/host
        if not urls and ("host" in self.doc or "basePath" in self.doc):
            schemes = self.doc.get("schemes", ["http"])
            scheme = schemes[0] if schemes else "http"
            host = self.doc.get("host", "127.0.0.1:8000")
            base_path = self.doc.get("basePath", "")
            urls.append(f"{scheme}://{host}{base_path}".rstrip("/"))

        return urls

    def extract_endpoints(self) -> list[EndpointSpec]:
        """Extracts and normalizes all operations across all paths."""
        endpoints: list[EndpointSpec] = []
        paths = self.doc.get("paths", {})
        if not isinstance(paths, dict):
            return endpoints

        for raw_path, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue

            # Path-level parameters
            path_level_params = path_item.get("parameters", [])
            resolved_path_params = self.deep_resolve(path_level_params) if isinstance(path_level_params, list) else []

            for method_name in ["get", "post", "put", "delete", "patch", "head", "options"]:
                if method_name not in path_item:
                    continue

                operation = path_item[method_name]
                if not isinstance(operation, dict):
                    continue

                summary = operation.get("summary") or operation.get("description") or f"{method_name.upper()} {raw_path}"

                # Operation-level parameters merged with path parameters
                op_params = operation.get("parameters", [])
                resolved_op_params = self.deep_resolve(op_params) if isinstance(op_params, list) else []

                # Merge by (name, in) unique identifier
                combined_params: list[dict[str, Any]] = []
                param_keys: set[tuple[str, str]] = set()

                for p in resolved_op_params + resolved_path_params:
                    if isinstance(p, dict) and "name" in p:
                        key = (str(p.get("name")), str(p.get("in", "query")))
                        if key not in param_keys:
                            param_keys.add(key)
                            combined_params.append(p)

                # Request body extraction (OpenAPI 3.x)
                request_body_schema: dict[str, Any] | None = None
                if "requestBody" in operation and isinstance(operation["requestBody"], dict):
                    resolved_req_body = self.deep_resolve(operation["requestBody"])
                    content = resolved_req_body.get("content", {})
                    # Prefer application/json, then application/x-www-form-urlencoded, or any first
                    if isinstance(content, dict):
                        for media_type in ["application/json", "application/x-www-form-urlencoded", "multipart/form-data"]:
                            if media_type in content and isinstance(content[media_type], dict):
                                request_body_schema = content[media_type].get("schema")
                                break
                        if not request_body_schema and content:
                            first_val = next(iter(content.values()))
                            if isinstance(first_val, dict):
                                request_body_schema = first_val.get("schema")

                # Swagger 2.0 body parameter fallback
                if not request_body_schema:
                    for p in combined_params:
                        if p.get("in") == "body" and "schema" in p:
                            request_body_schema = p.get("schema")
                            break

                # Responses
                expected_responses: dict[str, Any] = {}
                raw_responses = operation.get("responses", {})
                if isinstance(raw_responses, dict):
                    expected_responses = self.deep_resolve(raw_responses)

                # Security schemes
                op_security = operation.get("security", self.doc.get("security", []))
                resolved_security = self.deep_resolve(op_security) if isinstance(op_security, list) else []

                endpoints.append(
                    EndpointSpec(
                        method=method_name.upper(),
                        path=raw_path,
                        summary=str(summary),
                        parameters=combined_params,
                        request_body_schema=request_body_schema,
                        expected_responses=expected_responses,
                        security=resolved_security,
                    )
                )

        return endpoints
