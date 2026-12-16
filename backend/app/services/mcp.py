from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..agents.advisory import TOOL_DEFINITIONS
from ..agents.tool_runtime import ToolRuntime

SERVER_NAME = "investwise-mcp"
SERVER_VERSION = "1.0.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

JSONRPC_PARSE_ERROR = -32700
JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL_ERROR = -32603


class MCPProtocolError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def list_tools() -> list[dict]:
    tools = []
    for name, meta in TOOL_DEFINITIONS.items():
        tools.append({
            "name": name,
            "description": meta.get("description") or "",
            "inputSchema": meta.get("input_schema") or {
                "type": "object", "properties": {}, "additionalProperties": False,
            },
        })
    return tools


def server_info() -> dict:
    return {
        "name": SERVER_NAME,
        "version": SERVER_VERSION,
        "protocol": "Model Context Protocol (JSON-RPC 2.0 over HTTP)",
        "transport": "POST /api/mcp",
        "capabilities": {"tools": {"listChanged": False}},
        "tools_count": len(TOOL_DEFINITIONS),
        "authentication": "Bearer JWT (same authenticated user_id scope as the REST API)",
    }


def _validate_arguments(spec: dict, arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise MCPProtocolError(JSONRPC_INVALID_PARAMS, "Tool arguments must be an object")
    schema = spec.get("input_schema") or {}
    properties = schema.get("properties") or {}
    if schema.get("additionalProperties") is False:
        unknown = sorted(set(arguments) - set(properties))
        if unknown:
            raise MCPProtocolError(
                JSONRPC_INVALID_PARAMS,
                f"Unknown tool argument(s): {', '.join(unknown)}",
            )
    for required in schema.get("required") or []:
        if required not in arguments:
            raise MCPProtocolError(
                JSONRPC_INVALID_PARAMS,
                f"Missing required tool argument: {required}",
            )
    validated: dict[str, Any] = {}
    for key, value in arguments.items():
        prop = properties.get(key) or {}
        expected_type = prop.get("type")
        if expected_type == "string":
            if not isinstance(value, str):
                raise MCPProtocolError(JSONRPC_INVALID_PARAMS, f"Argument '{key}' must be a string")
            if prop.get("minLength") is not None and len(value) < int(prop["minLength"]):
                raise MCPProtocolError(
                    JSONRPC_INVALID_PARAMS,
                    f"Argument '{key}' is shorter than minLength",
                )
            validated[key] = value
        elif expected_type == "integer":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
                raise MCPProtocolError(JSONRPC_INVALID_PARAMS, f"Argument '{key}' must be an integer")
            integer_value = int(value)
            if prop.get("minimum") is not None and integer_value < int(prop["minimum"]):
                raise MCPProtocolError(JSONRPC_INVALID_PARAMS, f"Argument '{key}' is below minimum")
            if prop.get("maximum") is not None and integer_value > int(prop["maximum"]):
                raise MCPProtocolError(JSONRPC_INVALID_PARAMS, f"Argument '{key}' is above maximum")
            validated[key] = integer_value
        else:
            validated[key] = value
    for key, prop in properties.items():
        if key not in validated and "default" in prop:
            validated[key] = prop["default"]
    return validated


def _error_response(request_id, code: int, message: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def handle_request(conn: sqlite3.Connection, user_id: str, payload: dict) -> dict:
    if not isinstance(payload, dict):
        return _error_response(None, JSONRPC_INVALID_REQUEST, "JSON-RPC payload must be an object")
    request_id = payload.get("id")
    method = payload.get("method")
    if payload.get("jsonrpc") not in {None, "2.0"}:
        return _error_response(request_id, JSONRPC_INVALID_REQUEST, "jsonrpc must be '2.0'")
    if not isinstance(method, str) or not method:
        return _error_response(request_id, JSONRPC_INVALID_REQUEST, "method is required")
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        return _error_response(request_id, JSONRPC_INVALID_PARAMS, "params must be an object")

    if method == "initialize":
        requested = str(params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": requested or DEFAULT_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "InvestWise MCP server. All tools are scoped to the authenticated user. "
                    "The server returns research/educational data only and never executes trades."
                ),
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": list_tools()}}
    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or tool_name not in TOOL_DEFINITIONS:
            return _error_response(
                request_id, JSONRPC_INVALID_PARAMS, f"Unknown tool: {tool_name}"
            )
        spec = TOOL_DEFINITIONS[tool_name]
        try:
            arguments = _validate_arguments(spec, params.get("arguments") or {})
        except MCPProtocolError as exc:
            return _error_response(request_id, exc.code, exc.message)
        runtime = ToolRuntime(conn, user_id)
        fn = runtime.dispatch.get(tool_name)
        if fn is None:
            return _error_response(request_id, JSONRPC_INTERNAL_ERROR, "Tool is not available")
        try:
            result = fn(**arguments)
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool failed: {str(exc)[:240]}"}],
                    "isError": True,
                },
            }
        text = json.dumps(result, default=str, ensure_ascii=False)
        structured = result if isinstance(result, dict) else {"result": result}
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": [{"type": "text", "text": text}],
                "structuredContent": structured,
                "isError": False,
            },
        }
    return _error_response(request_id, JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}")
