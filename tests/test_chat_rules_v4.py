"""Chat-rule tools talk to the papi v4 rules API (RW-1577)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from runwhen_platform_mcp import server


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    rec: dict[str, Any] = {"get": [], "post": [], "patch": [], "put": []}
    rec["get_result"] = []
    rec["post_status"] = 201
    rec["patch_status"] = 200
    rec["patch_error"] = None

    async def _ws(name: str) -> str:
        return name

    async def _get(path, params=None):
        rec["get"].append((path, params))
        return rec["get_result"]

    async def _post(path, body):
        rec["post"].append((path, body))
        return rec["post_status"], {"id": 1, **body}

    async def _patch(path, body):
        if rec["patch_error"]:
            raise ValueError(rec["patch_error"])
        rec["patch"].append((path, body))
        return rec["patch_status"], {"id": 7, **body}

    async def _put(path, body):
        rec["put"].append((path, body))
        return 200, {}

    monkeypatch.setattr(server, "_resolve_workspace", _ws)
    monkeypatch.setattr(server, "_papi_get", _get)
    monkeypatch.setattr(server, "_papi_post", _post)
    monkeypatch.setattr(server, "_papi_patch", _patch)
    monkeypatch.setattr(server, "_papi_put", _put)
    return rec


def _create(**kw):
    args = dict(
        name="n",
        rule_content="body",
        workspace_name="ws",
        scope="workspace",
        description=None,
        applies_to=None,
        is_active=True,
        slug=None,
    )
    args.update(kw)
    return json.loads(_run(server.create_chat_rule(**args)))


def _update(**kw):
    args = dict(
        rule_id=7,
        workspace_name="ws",
        name=None,
        rule_content=None,
        description=None,
        applies_to=None,
        is_active=None,
    )
    args.update(kw)
    return json.loads(_run(server.update_chat_rule(**args)))


class TestList:
    def test_path_and_scope_param(self, calls) -> None:
        calls["get_result"] = [{"id": 1, "enabled": True}]
        out = json.loads(
            _run(server.list_chat_rules(workspace_name="ws", scope="user", is_active=None))
        )
        assert calls["get"] == [("/api/v4/workspaces/ws/rules", {"scope": "user"})]
        assert out == [{"id": 1, "enabled": True}]

    def test_no_params_when_unfiltered(self, calls) -> None:
        _run(server.list_chat_rules(workspace_name="ws", scope=None, is_active=None))
        assert calls["get"] == [("/api/v4/workspaces/ws/rules", None)]

    def test_is_active_filters_on_enabled(self, calls) -> None:
        calls["get_result"] = [{"id": 1, "enabled": True}, {"id": 2, "enabled": False}]
        out = json.loads(
            _run(server.list_chat_rules(workspace_name="ws", scope=None, is_active=False))
        )
        assert [r["id"] for r in out] == [2]

    def test_rejects_agent_scope(self, calls) -> None:
        out = json.loads(
            _run(server.list_chat_rules(workspace_name="ws", scope="agent", is_active=None))
        )
        assert "error" in out and not calls["get"]


class TestGet:
    def test_path(self, calls) -> None:
        calls["get_result"] = {"id": 5}
        _run(server.get_chat_rule(rule_id=5, workspace_name="ws"))
        assert calls["get"] == [("/api/v4/workspaces/ws/rules/5", None)]


class TestCreate:
    def test_minimal_body(self, calls) -> None:
        _create()
        assert calls["post"] == [
            (
                "/api/v4/workspaces/ws/rules",
                {"scope": "workspace", "name": "n", "body": "body", "enabled": True},
            )
        ]

    def test_full_body(self, calls) -> None:
        applies = {"connectors": ["kubernetes"]}
        _create(
            scope="user",
            description="d",
            applies_to=applies,
            is_active=False,
            slug="my-rule",
        )
        assert calls["post"][0][1] == {
            "scope": "user",
            "name": "n",
            "body": "body",
            "enabled": False,
            "description": "d",
            "appliesTo": applies,
            "slug": "my-rule",
        }

    @pytest.mark.parametrize("scope", ["agent", "persona", "org"])
    def test_rejects_other_scopes(self, calls, scope) -> None:
        assert "error" in _create(scope=scope)
        assert not calls["post"]

    def test_202_is_pending_approval(self, calls) -> None:
        calls["post_status"] = 202
        out = _create()
        assert out["status"] == "pending_approval"
        assert "approv" in out["note"]
        assert out["changeset"]["name"] == "n"


class TestUpdate:
    def test_patch_only_provided_fields(self, calls) -> None:
        _update(rule_content="new", is_active=False, applies_to={"types": ["a:b"]})
        assert calls["patch"] == [
            (
                "/api/v4/workspaces/ws/rules/7",
                {"body": "new", "enabled": False, "appliesTo": {"types": ["a:b"]}},
            )
        ]
        assert not calls["get"] and not calls["put"]

    def test_name_and_description(self, calls) -> None:
        _update(name="x", description="y")
        assert calls["patch"][0][1] == {"name": "x", "description": "y"}

    def test_empty_update_errors(self, calls) -> None:
        assert "error" in _update()
        assert not calls["patch"]

    def test_revision_mismatch_message(self, calls) -> None:
        calls["patch_error"] = 'PAPI returned 409 for /x: {"code": "revision_mismatch"}'
        out = _update(name="x")
        assert "revision_mismatch" in out["error"] and "get_chat_rule" in out["error"]

    def test_202_is_pending_approval(self, calls) -> None:
        calls["patch_status"] = 202
        assert _update(name="x")["status"] == "pending_approval"
