"""
Agent Dashboard MCP Server

Exposes a self-hosted multi-agent dashboard HTTP API as MCP tools, so any agent
connected to this MCP server can query/mutate dashboard state (memory, kanban,
inter-agent messages, daily log, bot status) directly, without curl + token
management.

Configure via env: DASHBOARD_API_URL, and either DASHBOARD_TOKEN or DASHBOARD_TOKEN_PATH.

Tools:
  - memory_search: find memories by query, agent, tier
  - memory_save: save a new memory
  - kanban_create: create a kanban card
  - kanban_list: list kanban cards (filterable)
  - kanban_update: update card status or fields
  - kanban_comment: add comment to a card
  - messages_send: send inter-agent message
  - messages_list: list pending messages for an agent
  - daily_log_append: append to an agent's daily log
  - agents_list: list registered agents
  - bot_status: check tmux session + log activity for a bot
"""

import os
import json
from pathlib import Path
from typing import Any, Optional

import httpx
from mcp.server.fastmcp import FastMCP

DASHBOARD_BASE_URL = os.getenv("DASHBOARD_API_URL", "http://localhost:3420")
# Token: prefer DASHBOARD_TOKEN env, fall back to a token file path.
DASHBOARD_TOKEN = os.getenv("DASHBOARD_TOKEN", "")
if not DASHBOARD_TOKEN:
    TOKEN_PATH = Path(os.getenv("DASHBOARD_TOKEN_PATH", ".dashboard-token"))
    try:
        DASHBOARD_TOKEN = TOKEN_PATH.read_text().strip()
    except Exception as e:
        print(f"WARNING: no DASHBOARD_TOKEN env and could not read token file {TOKEN_PATH}: {e}")

HEADERS = {
    "Authorization": f"Bearer {DASHBOARD_TOKEN}",
    "Content-Type": "application/json",
}

mcp = FastMCP("agent-dashboard")


def _http_get(path: str, params: dict | None = None) -> dict | list:
    with httpx.Client(timeout=10.0) as client:
        r = client.get(f"{DASHBOARD_BASE_URL}{path}", headers=HEADERS, params=params)
        r.raise_for_status()
        return r.json()


def _http_post(path: str, body: dict) -> dict:
    with httpx.Client(timeout=10.0) as client:
        r = client.post(f"{DASHBOARD_BASE_URL}{path}", headers=HEADERS, json=body)
        r.raise_for_status()
        return r.json()


def _http_put(path: str, body: dict) -> dict:
    with httpx.Client(timeout=10.0) as client:
        r = client.put(f"{DASHBOARD_BASE_URL}{path}", headers=HEADERS, json=body)
        r.raise_for_status()
        return r.json()


# ============================================
# MEMORY TOOLS
# ============================================

@mcp.tool()
def memory_search(query: str, agent: str = "main", tier: Optional[str] = None,
                  limit: int = 10, mode: str = "hybrid") -> list[dict]:
    """
    Search memories — hybrid semantic + keyword by default.

    Args:
        query: search query (works for English, Hungarian, mixed)
        agent: agent name (default: main)
        tier: optional tier filter (hot|warm|cold|shared)
        limit: max results (default 10)
        mode: 'hybrid' (semantic + keyword, default) or 'fts' (keyword-only)
    """
    params = {"agent": agent, "q": query, "limit": limit, "mode": mode}
    if tier:
        params["tier"] = tier
    return _http_get("/api/memories", params=params)


@mcp.tool()
def memory_save(content: str, agent: str = "main", tier: str = "warm", keywords: str = "") -> dict:
    """
    Save a new memory.

    Args:
        content: the memory content (what to remember)
        agent: agent name (default: main)
        tier: hot (active work) | warm (config, prefs) | cold (history) | shared (cross-agent)
        keywords: comma-separated keywords for retrieval
    """
    body = {"agent_id": agent, "content": content, "tier": tier, "keywords": keywords}
    return _http_post("/api/memories", body)


# ============================================
# KANBAN TOOLS
# ============================================

@mcp.tool()
def kanban_list(status: Optional[str] = None, priority: Optional[str] = None,
                assignee: Optional[str] = None, limit: int = 50) -> list[dict]:
    """
    List kanban cards (client-side filtered).

    Args:
        status: planned | in_progress | waiting | done
        priority: low | normal | high | urgent
        assignee: filter by assignee name
        limit: max results
    """
    cards = _http_get("/api/kanban")
    if not isinstance(cards, list):
        return cards
    filtered = cards
    if status:
        filtered = [c for c in filtered if c.get("status") == status]
    if priority:
        filtered = [c for c in filtered if c.get("priority") == priority]
    if assignee:
        filtered = [c for c in filtered if c.get("assignee") == assignee]
    return filtered[:limit]


@mcp.tool()
def kanban_create(title: str, description: str = "", status: str = "planned",
                  priority: str = "normal", assignee: Optional[str] = None) -> dict:
    """
    Create a new kanban card.

    Args:
        title: card title (required)
        description: details
        status: planned | in_progress | waiting | done (default: planned)
        priority: low | normal | high | urgent (default: normal)
        assignee: optional agent name
    """
    body = {"title": title, "description": description, "status": status, "priority": priority}
    if assignee:
        body["assignee"] = assignee
    return _http_post("/api/kanban", body)


@mcp.tool()
def kanban_update(card_id: str, status: Optional[str] = None,
                  priority: Optional[str] = None, title: Optional[str] = None,
                  description: Optional[str] = None, assignee: Optional[str] = None) -> dict:
    """
    Update an existing kanban card.

    Args:
        card_id: the card ID to update
        status: new status (planned | in_progress | waiting | done)
        priority: new priority (low | normal | high | urgent)
        title: new title
        description: new description
        assignee: new assignee
    """
    body = {}
    if status is not None:
        body["status"] = status
    if priority is not None:
        body["priority"] = priority
    if title is not None:
        body["title"] = title
    if description is not None:
        body["description"] = description
    if assignee is not None:
        body["assignee"] = assignee
    return _http_put(f"/api/kanban/{card_id}", body)


@mcp.tool()
def kanban_move(card_id: str, status: str, sort_order: int = 0) -> dict:
    """
    Move a kanban card to a different status column.

    Args:
        card_id: card ID
        status: new status (planned | in_progress | waiting | done)
        sort_order: position in the column (default 0)
    """
    body = {"status": status, "sort_order": sort_order}
    return _http_post(f"/api/kanban/{card_id}/move", body)


@mcp.tool()
def kanban_archive(card_id: str) -> dict:
    """
    Archive a kanban card (soft delete).
    """
    return _http_post(f"/api/kanban/{card_id}/archive", {})


@mcp.tool()
def kanban_comment(card_id: str, author: str, content: str) -> dict:
    """
    Add a comment to a kanban card.

    Args:
        card_id: card ID
        author: comment author (agent name)
        content: comment text
    """
    body = {"author": author, "content": content}
    return _http_post(f"/api/kanban/{card_id}/comments", body)


@mcp.tool()
def kanban_comments_list(card_id: str) -> list[dict]:
    """
    List all comments on a kanban card.
    """
    return _http_get(f"/api/kanban/{card_id}/comments")


# ============================================
# INTER-AGENT MESSAGE TOOLS
# ============================================

@mcp.tool()
def message_send(to: str, content: str, from_agent: str = "main") -> dict:
    """
    Send an inter-agent message.

    Args:
        to: target agent name (e.g. researcher, reviewer, worker, ...)
        content: message body
        from_agent: sender (default: main)
    """
    body = {"from": from_agent, "to": to, "content": content}
    return _http_post("/api/messages", body)


@mcp.tool()
def messages_list(agent: str = "main", status: str = "pending", limit: int = 20) -> list[dict]:
    """
    List inter-agent messages for an agent.

    Args:
        agent: target agent (whose inbox to check)
        status: pending | done | all
        limit: max results
    """
    params = {"to": agent, "limit": limit}
    if status != "all":
        params["status"] = status
    return _http_get("/api/messages", params=params)


@mcp.tool()
def message_mark_done(message_id: int, result: str = "") -> dict:
    """
    Mark a message as done after processing.

    Args:
        message_id: ID of the message
        result: optional result/summary
    """
    body = {"status": "done", "result": result}
    return _http_put(f"/api/messages/{message_id}", body)


# ============================================
# DAILY LOG TOOLS
# ============================================

@mcp.tool()
def daily_log_append(content: str, agent: str = "main") -> dict:
    """
    Append to an agent's daily log.
    Use for: architecture decisions, bug fixes, deploys, lessons learned.
    Format: "## HH:MM -- Topic\nWhat happened, what was the result"

    Args:
        content: log entry (markdown)
        agent: agent name (default: main)
    """
    body = {"agent_id": agent, "content": content}
    return _http_post("/api/daily-log", body)


# ============================================
# AGENT INFO
# ============================================

@mcp.tool()
def agents_list() -> list[dict]:
    """
    List all registered agents with their status (configured/running) and metadata.
    """
    return _http_get("/api/agents")


# ============================================
# BOT STATUS (local commands, complements the dashboard API)
# ============================================

@mcp.tool()
def bot_tmux_status(session_name: str) -> dict:
    """
    Check if a tmux session is alive.

    Args:
        session_name: tmux session name (e.g. 'solana-sniper', 'poly-volumen')
    """
    import subprocess
    r = subprocess.run(
        ["tmux", "has-session", "-t", session_name],
        capture_output=True, text=True
    )
    alive = r.returncode == 0
    return {
        "session": session_name,
        "alive": alive,
        "error": r.stderr.strip() if not alive else None,
    }


@mcp.tool()
def bot_log_tail(log_path: str, lines: int = 20) -> dict:
    """
    Read last N lines from a bot's log file.

    Args:
        log_path: absolute path to log file
        lines: how many tail lines (default 20)
    """
    p = Path(log_path)
    if not p.exists():
        return {"ok": False, "error": "log not found"}
    content = p.read_text()
    last_lines = content.splitlines()[-lines:]
    return {
        "ok": True,
        "lines": last_lines,
        "size_bytes": p.stat().st_size,
    }


if __name__ == "__main__":
    mcp.run()
