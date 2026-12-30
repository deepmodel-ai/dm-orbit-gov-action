"""Unit tests for Orbit governance Action helpers."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest

from dm_orbit_gov_action import runner
from dm_orbit_gov_action.changed_files import is_likely_text_path
from dm_orbit_gov_action.config import CLIENT_VERSION, ORBIT_MCP_URL
from dm_orbit_gov_action.inputs import read_run_options, run_url_for, scan_id_for
from dm_orbit_gov_action.mcp_client import (
    extract_tool_object,
    format_mcp_failure,
    parse_sse_json_payloads,
)
from dm_orbit_gov_action.models import ChangedFilesResult


def test_orbit_mcp_url_is_hardcoded() -> None:
    assert ORBIT_MCP_URL == "https://dm-orbit-mcp-service-841766211231.us-central1.run.app/mcp"


def test_is_likely_text_path() -> None:
    assert is_likely_text_path("src/agent.py") is True
    assert is_likely_text_path("logo.png") is False


def test_parse_sse_json_payloads() -> None:
    payloads = parse_sse_json_payloads('data: {"id": 1, "result": {"ok": true}}\n\n')
    assert payloads[0]["id"] == 1


def test_extract_tool_object_from_text_content() -> None:
    result = extract_tool_object(
        {"content": [{"type": "text", "text": '{"status": "ok"}'}]}
    )
    assert result["status"] == "ok"


def test_read_run_options_requires_scanner_token(monkeypatch) -> None:
    monkeypatch.delenv("INPUT_ORBIT_SCANNER_TOKEN", raising=False)
    monkeypatch.setenv("INPUT_AGENT_SPEC_IDENTIFIER", "20ac6463-fbe5-4136-9c6e-e02a1bdb515b")
    monkeypatch.setenv("GITHUB_SHA", "abc")
    with pytest.raises(ValueError, match="ORBIT_SCANNER_TOKEN"):
        read_run_options()


def test_read_run_options_requires_identifier(monkeypatch) -> None:
    monkeypatch.setenv("INPUT_ORBIT_SCANNER_TOKEN", "orb_sc_test")
    monkeypatch.delenv("INPUT_AGENT_SPEC_IDENTIFIER", raising=False)
    monkeypatch.setenv("GITHUB_SHA", "abc")
    with pytest.raises(ValueError, match="agent_spec_identifier"):
        read_run_options()


@pytest.mark.parametrize(
    ("run_attempt", "scan_id", "url_end"),
    [
        ("1", "gha-1842-1", "/actions/runs/1842/attempts/1"),
        ("2", "gha-1842-2", "/actions/runs/1842/attempts/2"),
        (None, "gha-1842", "/actions/runs/1842"),
    ],
)
def test_every_attempt_of_a_run_has_its_own_scan_id_and_link(
    monkeypatch, run_attempt: str | None, scan_id: str, url_end: str
) -> None:
    monkeypatch.setenv("INPUT_ORBIT_SCANNER_TOKEN", "orb_sc_test")
    monkeypatch.setenv("INPUT_AGENT_SPEC_IDENTIFIER", "20ac6463-fbe5-4136-9c6e-e02a1bdb515b")
    monkeypatch.setenv("GITHUB_SHA", "abc")
    monkeypatch.setenv("GITHUB_RUN_ID", "1842")
    monkeypatch.setenv("GITHUB_REPOSITORY", "acme/agent")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.delenv("GITHUB_RUN_ATTEMPT", raising=False)
    if run_attempt is not None:
        monkeypatch.setenv("GITHUB_RUN_ATTEMPT", run_attempt)

    options = read_run_options()

    assert options.scan_id == scan_id
    assert options.run_url == f"https://github.com/acme/agent{url_end}"


def test_scan_id_and_link_are_empty_outside_github() -> None:
    assert scan_id_for("", "1") is None
    assert run_url_for("https://github.com", "acme/agent", "", "1") is None
    assert run_url_for("https://github.com", "", "1842", "1") is None


def test_run_prints_the_message_from_orbit(monkeypatch, capsys) -> None:
    """Only the message tells about a reused result, or about secrets without a control."""

    class StubMcpClient:
        def __init__(self, **options: Any) -> None:
            pass

        def __enter__(self) -> StubMcpClient:
            return self

        def __exit__(self, *error: object) -> None:
            pass

        def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return {"ok": True, "results": [], "message": "an earlier result was used"}

    monkeypatch.setenv("INPUT_ORBIT_SCANNER_TOKEN", "orb_sc_test")
    monkeypatch.setenv("INPUT_AGENT_SPEC_IDENTIFIER", "20ac6463-fbe5-4136-9c6e-e02a1bdb515b")
    monkeypatch.setenv("GITHUB_SHA", "abc")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(runner, "OrbitMcpClient", StubMcpClient)
    monkeypatch.setattr(
        runner,
        "collect_changed_files",
        lambda **options: ChangedFilesResult(base_ref="a", head_ref="b", files=[]),
    )

    runner.run()

    assert "Orbit: an earlier result was used" in capsys.readouterr().out


def test_package_and_client_versions_are_the_same() -> None:
    pyproject_path = Path(__file__).resolve().parent.parent / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == CLIENT_VERSION


def test_format_mcp_failure_surfaces_code_and_message() -> None:
    text = format_mcp_failure(
        "validate_changed_files",
        {
            "error": "orbit_api_error",
            "status_code": 409,
            "code": "GOV_TARGET_ROLE_UNAVAILABLE",
            "message": "No CANDIDATE lifecycle version is available.",
            "detail": {
                "code": "GOV_TARGET_ROLE_UNAVAILABLE",
                "message": "No CANDIDATE lifecycle version is available.",
                "available_roles": ["PRODUCTION"],
            },
        },
    )
    assert "HTTP 409" in text
    assert text.startswith("MCP tool validate_changed_files failed")
    assert "GOV_TARGET_ROLE_UNAVAILABLE: No CANDIDATE lifecycle version is available." in text


def test_format_mcp_failure_agent_spec_retired() -> None:
    text = format_mcp_failure(
        "validate_changed_files",
        {
            "error": "orbit_api_error",
            "status_code": 409,
            "code": "AGENT_SPEC_RETIRED",
            "message": "The PRODUCTION version is retired and cannot accept scanner evidence.",
            "detail": {
                "code": "AGENT_SPEC_RETIRED",
                "message": "The PRODUCTION version is retired and cannot accept scanner evidence.",
            },
        },
    )
    assert "HTTP 409" in text
    assert "AGENT_SPEC_RETIRED: The PRODUCTION version is retired and cannot accept scanner evidence." in text


def test_format_mcp_failure_reads_nested_detail_when_top_level_missing() -> None:
    text = format_mcp_failure(
        "health",
        {
            "error": "orbit_api_error",
            "status_code": 404,
            "detail": {
                "code": "GOV_SCANNER_TARGET_NOT_FOUND",
                "message": "No scanner target matched.",
            },
        },
    )
    assert "GOV_SCANNER_TARGET_NOT_FOUND: No scanner target matched." in text

