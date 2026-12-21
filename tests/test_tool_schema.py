"""Tests for MCP tool registration and schema integrity.

Validates that all registered tools have proper descriptions, no name
collisions, and well-formed parameter schemas.
"""

import asyncio
import re

import pytest

from runwhen_platform_mcp.server import mcp

EXPECTED_TOOLS = {
    "workspace_chat",
    "list_workspaces",
    "get_workspace_chat_config",
    "list_chat_rules",
    "get_chat_rule",
    "create_chat_rule",
    "update_chat_rule",
    "list_chat_commands",
    "get_chat_command",
    "create_chat_command",
    "update_chat_command",
    "list_assistants",
    "get_assistant",
    "create_assistant",
    "update_assistant",
    "delete_assistant",
    "get_workspace_issues",
    "get_workspace_slxs",
    "get_run_sessions",
    "get_issue_details",
    "get_slx_runbook",
    "list_knowledge_base_articles",
    "get_knowledge_base_article",
    "create_knowledge_base_article",
    "update_knowledge_base_article",
    "delete_knowledge_base_article",
    "search_registry",
    "get_registry_codebundle",
    "deploy_registry_codebundle",
    "get_workspace_context",
    "list_skills",
    "get_skill",
    "get_workspace_secrets",
    "get_workspace_locations",
    "validate_script",
    "run_script",
    "get_run_status",
    "get_run_output",
    "run_script_and_wait",
    "run_slx",
    "commit_slx",
    "list_discovery_platforms",
    "list_indexed_resource_types",
    "render_codecollection_skill",
    "delete_slx",
}


def _get_tools():
    """Load the tool list, creating an event loop if needed."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as pool:
            return pool.submit(asyncio.run, mcp.list_tools()).result()
    return asyncio.run(mcp.list_tools())


@pytest.fixture(scope="module")
def tools():
    return _get_tools()


def test_no_duplicate_tool_names(tools) -> None:
    names = [t.name for t in tools]
    dupes = [n for n in names if names.count(n) > 1]
    assert len(names) == len(set(names)), f"Duplicate tool names: {dupes}"


def test_all_expected_tools_registered(tools) -> None:
    registered = {t.name for t in tools}
    missing = EXPECTED_TOOLS - registered
    assert not missing, f"Expected tools not registered: {missing}"


def test_http_tool_functions_match_stdio_tools() -> None:
    """HTTP mode registers tools only from _TOOL_FUNCTIONS — keep in sync with stdio."""
    from runwhen_platform_mcp.server import _TOOL_FUNCTIONS

    http_names = {fn.__name__ for fn in _TOOL_FUNCTIONS}
    assert http_names == EXPECTED_TOOLS, (
        f"HTTP _TOOL_FUNCTIONS out of sync with stdio tools. "
        f"missing={EXPECTED_TOOLS - http_names}, extra={http_names - EXPECTED_TOOLS}"
    )


def test_no_unexpected_tools(tools) -> None:
    """Catch accidentally registered tools -- update EXPECTED_TOOLS."""
    registered = {t.name for t in tools}
    extra = registered - EXPECTED_TOOLS
    assert not extra, f"Unexpected tools (update EXPECTED_TOOLS if intentional): {extra}"


# Tools removed with the PAPI SOBOW endpoints (dep-strip). Names are split so a
# repo-wide grep for the removed tool names stays empty after the removal.
REMOVED_TOOLS = {
    "get_workspace_" + "config_index",
    "search_" + "workspace",
}


def test_removed_tools_absent(tools) -> None:
    """Guard: SOBOW-backed tools must not be registered in stdio or HTTP mode."""
    from runwhen_platform_mcp.server import _TOOL_FUNCTIONS

    registered = {t.name for t in tools}
    http_names = {fn.__name__ for fn in _TOOL_FUNCTIONS}
    assert not REMOVED_TOOLS & registered, (
        f"Removed tools still registered: {REMOVED_TOOLS & registered}"
    )
    assert not REMOVED_TOOLS & http_names, (
        f"Removed tools still in _TOOL_FUNCTIONS: {REMOVED_TOOLS & http_names}"
    )
    assert not REMOVED_TOOLS & EXPECTED_TOOLS


def test_all_tools_have_descriptions(tools) -> None:
    missing = [t.name for t in tools if not t.description or len(t.description.strip()) < 10]
    assert not missing, f"Tools with missing/short descriptions: {missing}"


def test_tool_names_are_snake_case(tools) -> None:
    bad = [t.name for t in tools if not re.match(r"^[a-z][a-z0-9_]*$", t.name)]
    assert not bad, f"Tool names not snake_case: {bad}"


@pytest.mark.parametrize(
    "tool_name",
    [
        "workspace_chat",
        "run_script",
        "commit_slx",
        "delete_slx",
        "validate_script",
        "create_assistant",
        "update_assistant",
    ],
)
def test_key_tools_have_parameters(tools, tool_name) -> None:
    tool = next((t for t in tools if t.name == tool_name), None)
    assert tool is not None, f"Tool {tool_name} not found"
    params = tool.parameters or {}
    props = params.get("properties", {}) if isinstance(params, dict) else {}
    assert len(props) > 0, f"Tool {tool_name} should have parameters"


class TestChatRuleV4Schemas:
    """Chat-rule tools use the v4 vocabulary (scope workspace|user, no scope_id/paging)."""

    @staticmethod
    def _props(name: str) -> set[str]:
        import asyncio

        tools = asyncio.run(mcp.list_tools())
        tool = next(t for t in tools if t.name == name)
        return set(tool.parameters["properties"])

    def test_list_params(self) -> None:
        assert self._props("list_chat_rules") == {"workspace_name", "scope", "is_active"}

    def test_create_params(self) -> None:
        props = self._props("create_chat_rule")
        assert {"scope", "applies_to", "description", "rule_content"} <= props
        assert not {"scope_type", "scope_id"} & props

    def test_update_params(self) -> None:
        props = self._props("update_chat_rule")
        assert {"applies_to", "description", "rule_content", "is_active"} <= props
        assert not {"scope_type", "scope_id"} & props
