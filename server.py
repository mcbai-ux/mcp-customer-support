#!/usr/bin/env python3
"""
MCP Server for Customer Support - Zendesk, Freshdesk, and Intercom Integration
Provides unified interface for managing support tickets across multiple platforms.
"""

import os
import json
import httpx
from datetime import datetime
from enum import Enum
from typing import Optional, Any, Dict, List
from urllib.parse import urlencode

from pydantic import BaseModel, Field, ConfigDict
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
server = FastMCP(name="support_mcp", version="1.0.0")


# ============================================================================
# Enums and Models
# ============================================================================

class ResponseFormat(str, Enum):
    """Response format options for read tools."""
    MARKDOWN = "markdown"
    JSON = "json"


class ZendeskTicket(BaseModel):
    """Zendesk ticket model."""
    model_config = ConfigDict(extra="allow")

    id: int
    subject: str
    description: str
    status: str
    priority: str
    created_at: str
    updated_at: str
    requester_id: Optional[int] = None
    assignee_id: Optional[int] = None
    comments: Optional[List[Dict[str, Any]]] = None


class FreshdeskTicket(BaseModel):
    """Freshdesk ticket model."""
    model_config = ConfigDict(extra="allow")

    id: int
    subject: str
    description: str
    status: int
    priority: int
    created_at: str
    updated_at: str
    requester_id: Optional[int] = None
    responder_id: Optional[int] = None


class IntercomConversation(BaseModel):
    """Intercom conversation model."""
    model_config = ConfigDict(extra="allow")

    id: str
    created_at: int
    updated_at: int
    state: str
    participants: Optional[List[Dict[str, Any]]] = None
    conversation_parts: Optional[Dict[str, Any]] = None


# ============================================================================
# Shared Utilities
# ============================================================================

def _get_env(key: str, platform: str = "") -> str:
    """Get and validate environment variable."""
    env_key = f"{platform}_{key}" if platform else key
    value = os.getenv(env_key)
    if not value:
        raise ValueError(f"Missing environment variable: {env_key}")
    return value


async def _api_request(
    method: str,
    url: str,
    headers: Dict[str, str],
    json_data: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Make async HTTP request with error handling."""
    async with httpx.AsyncClient() as client:
        try:
            response = await client.request(
                method=method,
                url=url,
                headers=headers,
                json=json_data,
                params=params,
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            raise ValueError(f"API error ({e.response.status_code}): {e.response.text}")
        except httpx.RequestError as e:
            raise ValueError(f"Request failed: {str(e)}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON response: {str(e)}")


def _handle_error(error: Exception) -> Dict[str, str]:
    """Format error response."""
    error_msg = str(error)
    return {
        "error": error_msg,
        "type": type(error).__name__,
    }


def _format_ts(timestamp: str) -> str:
    """Format timestamp to readable format."""
    try:
        dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (ValueError, AttributeError):
        return timestamp


def _truncate(text: str, max_length: int = 500) -> str:
    """Truncate text to max length."""
    if len(text) > max_length:
        return text[:max_length] + "..."
    return text


# ============================================================================
# Zendesk Auth Helpers
# ============================================================================

def _zendesk_get_headers() -> Dict[str, str]:
    """Get Zendesk API headers."""
    subdomain = _get_env("SUBDOMAIN", "ZENDESK")
    api_token = _get_env("API_TOKEN", "ZENDESK")

    import base64
    credentials = base64.b64encode(f"help@example.com/token:{api_token}".encode()).decode()

    return {
        "Authorization": f"Basic {credentials}",
        "Content-Type": "application/json",
    }


def _zendesk_get_url(endpoint: str) -> str:
    """Get Zendesk API URL."""
    subdomain = _get_env("SUBDOMAIN", "ZENDESK")
    return f"https://{subdomain}.zendesk.com/api/v2{endpoint}"


# ============================================================================
# Freshdesk Auth Helpers
# ============================================================================

def _freshdesk_get_headers() -> Dict[str, str]:
    """Get Freshdesk API headers."""
    api_key = _get_env("API_KEY", "FRESHDESK")

    import base64
    credentials = base64.b64encode(f"{api_key}:X".encode()).decode()

    return {
        "Authorization": f"Basic {credentials}",
        "Content-Type": "application/json",
    }


def _freshdesk_get_url(endpoint: str) -> str:
    """Get Freshdesk API URL."""
    domain = _get_env("DOMAIN", "FRESHDESK")
    return f"https://{domain}/api/v2{endpoint}"


# ============================================================================
# Intercom Auth Helpers
# ============================================================================

def _intercom_get_headers() -> Dict[str, str]:
    """Get Intercom API headers."""
    access_token = _get_env("ACCESS_TOKEN", "INTERCOM")

    return {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Intercom-Version": "2.10",
    }


def _intercom_get_url(endpoint: str) -> str:
    """Get Intercom API URL."""
    return f"https://api.intercom.io{endpoint}"


# ============================================================================
# Zendesk Tools
# ============================================================================

@server.list_resource(
    "/zendesk/tickets",
    name="zendesk_list_tickets",
    description="List Zendesk support tickets with optional status filter",
    readOnlyHint=True,
)
async def zendesk_list_tickets(
    status: Optional[str] = Field(
        default="open",
        description="Filter by status: open, pending, solved, closed (default: open)",
    ),
    limit: int = Field(
        default=25,
        description="Maximum number of tickets to return (1-100)",
    ),
) -> Dict[str, Any]:
    """List Zendesk tickets."""
    try:
        limit = max(1, min(limit, 100))

        headers = _zendesk_get_headers()
        params = {
            "status": status,
            "sort_by": "updated_at",
            "sort_order": "desc",
            "per_page": str(limit),
        }

        data = await _api_request(
            "GET",
            _zendesk_get_url("/tickets.json"),
            headers,
            params=params,
        )

        tickets = []
        for ticket in data.get("tickets", []):
            tickets.append({
                "id": ticket["id"],
                "subject": ticket["subject"],
                "status": ticket["status"],
                "priority": ticket.get("priority", "normal"),
                "created_at": _format_ts(ticket["created_at"]),
                "updated_at": _format_ts(ticket["updated_at"]),
                "requester_id": ticket.get("requester_id"),
            })

        return {
            "platform": "zendesk",
            "count": len(tickets),
            "tickets": tickets,
        }
    except Exception as e:
        return _handle_error(e)


@server.read_resource(
    "/zendesk/ticket/{ticket_id}",
    name="zendesk_get_ticket",
    description="Get detailed Zendesk ticket information including comments",
    readOnlyHint=True,
)
async def zendesk_get_ticket(
    ticket_id: int = Field(description="Zendesk ticket ID"),
    format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: markdown or json",
    ),
) -> Dict[str, Any]:
    """Get Zendesk ticket details."""
    try:
        headers = _zendesk_get_headers()

        data = await _api_request(
            "GET",
            _zendesk_get_url(f"/tickets/{ticket_id}.json?include=comments"),
            headers,
        )

        ticket = data["ticket"]
        comments = []
        if "comments" in data:
            for comment in data["comments"]:
                comments.append({
                    "author": comment.get("author_id"),
                    "body": _truncate(comment.get("body", "")),
                    "created_at": _format_ts(comment["created_at"]),
                    "public": comment.get("public", True),
                })

        result = {
            "platform": "zendesk",
            "ticket": {
                "id": ticket["id"],
                "subject": ticket["subject"],
                "description": ticket["description"],
                "status": ticket["status"],
                "priority": ticket.get("priority", "normal"),
                "created_at": _format_ts(ticket["created_at"]),
                "updated_at": _format_ts(ticket["updated_at"]),
                "requester_id": ticket.get("requester_id"),
                "assignee_id": ticket.get("assignee_id"),
            },
            "comments": comments,
        }

        if format == ResponseFormat.JSON:
            return result

        # Markdown format
        markdown = f"""# Ticket #{ticket['id']}: {ticket['subject']}

**Status:** {ticket['status']} | **Priority:** {ticket.get('priority', 'normal')}

**Created:** {_format_ts(ticket['created_at'])}
**Updated:** {_format_ts(ticket['updated_at'])}

## Description
{_truncate(ticket['description'], 1000)}

## Comments ({len(comments)})
"""
        for i, comment in enumerate(comments, 1):
            markdown += f"\n### Comment {i}\n**By:** User {comment['author']}\n**Date:** {comment['created_at']}\n\n{_truncate(comment['body'], 500)}\n"

        return {
            "platform": "zendesk",
            "format": format.value,
            "content": markdown,
        }
    except Exception as e:
        return _handle_error(e)


@server.list_resource(
    "/zendesk/search",
    name="zendesk_search_tickets",
    description="Search Zendesk tickets by keyword or query",
    readOnlyHint=True,
)
async def zendesk_search_tickets(
    query: str = Field(description="Search query (subject, description, etc.)"),
    limit: int = Field(default=25, description="Maximum results to return"),
) -> Dict[str, Any]:
    """Search Zendesk tickets."""
    try:
        headers = _zendesk_get_headers()
        search_query = f'text:"{query}"'

        params = {
            "query": search_query,
            "per_page": str(max(1, min(limit, 100))),
        }

        data = await _api_request(
            "GET",
            _zendesk_get_url("/search.json"),
            headers,
            params=params,
        )

        tickets = []
        for result in data.get("results", []):
            if result.get("result_type") == "ticket":
                tickets.append({
                    "id": result["id"],
                    "subject": result.get("subject"),
                    "status": result.get("status"),
                    "updated_at": _format_ts(result.get("updated_at", "")),
                })

        return {
            "platform": "zendesk",
            "query": query,
            "count": len(tickets),
            "tickets": tickets,
        }
    except Exception as e:
        return _handle_error(e)


@server.call_tool(
    name="zendesk_create_ticket",
    description="Create a new Zendesk support ticket",
    destructiveHint=True,
)
async def zendesk_create_ticket(
    subject: str = Field(description="Ticket subject"),
    description: str = Field(description="Ticket description"),
    priority: str = Field(
        default="normal",
        description="Priority: low, normal, high, urgent",
    ),
    requester_email: Optional[str] = Field(
        default=None,
        description="Requester email address",
    ),
) -> Dict[str, Any]:
    """Create a Zendesk ticket."""
    try:
        headers = _zendesk_get_headers()

        ticket_data = {
            "ticket": {
                "subject": subject,
                "description": description,
                "priority": priority,
            }
        }

        if requester_email:
            ticket_data["ticket"]["requester"] = {"email": requester_email}

        data = await _api_request(
            "POST",
            _zendesk_get_url("/tickets.json"),
            headers,
            json_data=ticket_data,
        )

        ticket = data["ticket"]
        return {
            "platform": "zendesk",
            "success": True,
            "ticket_id": ticket["id"],
            "subject": ticket["subject"],
            "status": ticket["status"],
            "created_at": _format_ts(ticket["created_at"]),
        }
    except Exception as e:
        return _handle_error(e)


# ============================================================================
# Freshdesk Tools
# ============================================================================

@server.list_resource(
    "/freshdesk/tickets",
    name="freshdesk_list_tickets",
    description="List Freshdesk support tickets with optional status filter",
    readOnlyHint=True,
)
async def freshdesk_list_tickets(
    status: Optional[int] = Field(
        default=2,
        description="Filter by status: 2=open, 3=pending, 4=resolved, 5=closed (default: 2)",
    ),
    limit: int = Field(
        default=25,
        description="Maximum number of tickets to return (1-100)",
    ),
) -> Dict[str, Any]:
    """List Freshdesk tickets."""
    try:
        limit = max(1, min(limit, 100))

        headers = _freshdesk_get_headers()
        params = {
            "status": str(status),
            "order_by": "updated_at",
            "order_type": "desc",
            "page": "1",
            "per_page": str(limit),
        }

        data = await _api_request(
            "GET",
            _freshdesk_get_url("/tickets"),
            headers,
            params=params,
        )

        status_map = {2: "open", 3: "pending", 4: "resolved", 5: "closed"}
        priority_map = {1: "low", 2: "medium", 3: "high", 4: "urgent"}

        tickets = []
        for ticket in data.get("tickets", []):
            tickets.append({
                "id": ticket["id"],
                "subject": ticket["subject"],
                "status": status_map.get(ticket.get("status"), "unknown"),
                "priority": priority_map.get(ticket.get("priority"), "medium"),
                "created_at": _format_ts(ticket["created_at"]),
                "updated_at": _format_ts(ticket["updated_at"]),
                "requester_id": ticket.get("requester_id"),
            })

        return {
            "platform": "freshdesk",
            "count": len(tickets),
            "tickets": tickets,
        }
    except Exception as e:
        return _handle_error(e)


@server.read_resource(
    "/freshdesk/ticket/{ticket_id}",
    name="freshdesk_get_ticket",
    description="Get detailed Freshdesk ticket information",
    readOnlyHint=True,
)
async def freshdesk_get_ticket(
    ticket_id: int = Field(description="Freshdesk ticket ID"),
    format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: markdown or json",
    ),
) -> Dict[str, Any]:
    """Get Freshdesk ticket details."""
    try:
        headers = _freshdesk_get_headers()

        data = await _api_request(
            "GET",
            _freshdesk_get_url(f"/tickets/{ticket_id}"),
            headers,
        )

        ticket = data["ticket"]
        status_map = {2: "open", 3: "pending", 4: "resolved", 5: "closed"}
        priority_map = {1: "low", 2: "medium", 3: "high", 4: "urgent"}

        result = {
            "platform": "freshdesk",
            "ticket": {
                "id": ticket["id"],
                "subject": ticket["subject"],
                "description": ticket.get("description", ""),
                "status": status_map.get(ticket.get("status"), "unknown"),
                "priority": priority_map.get(ticket.get("priority"), "medium"),
                "created_at": _format_ts(ticket["created_at"]),
                "updated_at": _format_ts(ticket["updated_at"]),
                "requester_id": ticket.get("requester_id"),
                "responder_id": ticket.get("responder_id"),
            },
        }

        if format == ResponseFormat.JSON:
            return result

        # Markdown format
        markdown = f"""# Ticket #{ticket['id']}: {ticket['subject']}

**Status:** {status_map.get(ticket.get('status'), 'unknown')} | **Priority:** {priority_map.get(ticket.get('priority'), 'medium')}

**Created:** {_format_ts(ticket['created_at'])}
**Updated:** {_format_ts(ticket['updated_at'])}

## Description
{_truncate(ticket.get('description', ''), 1000)}
"""

        return {
            "platform": "freshdesk",
            "format": format.value,
            "content": markdown,
        }
    except Exception as e:
        return _handle_error(e)


@server.list_resource(
    "/freshdesk/search",
    name="freshdesk_search_tickets",
    description="Search Freshdesk tickets by keyword",
    readOnlyHint=True,
)
async def freshdesk_search_tickets(
    query: str = Field(description="Search keyword"),
    limit: int = Field(default=25, description="Maximum results to return"),
) -> Dict[str, Any]:
    """Search Freshdesk tickets."""
    try:
        headers = _freshdesk_get_headers()

        params = {
            "query": f'subject:"{query}" OR description:"{query}"',
            "per_page": str(max(1, min(limit, 100))),
        }

        data = await _api_request(
            "GET",
            _freshdesk_get_url("/tickets"),
            headers,
            params=params,
        )

        status_map = {2: "open", 3: "pending", 4: "resolved", 5: "closed"}

        tickets = []
        for ticket in data.get("tickets", []):
            tickets.append({
                "id": ticket["id"],
                "subject": ticket["subject"],
                "status": status_map.get(ticket.get("status"), "unknown"),
                "updated_at": _format_ts(ticket.get("updated_at", "")),
            })

        return {
            "platform": "freshdesk",
            "query": query,
            "count": len(tickets),
            "tickets": tickets,
        }
    except Exception as e:
        return _handle_error(e)


@server.call_tool(
    name="freshdesk_create_ticket",
    description="Create a new Freshdesk support ticket",
    destructiveHint=True,
)
async def freshdesk_create_ticket(
    subject: str = Field(description="Ticket subject"),
    description: str = Field(description="Ticket description"),
    priority: int = Field(
        default=2,
        description="Priority: 1=low, 2=medium, 3=high, 4=urgent",
    ),
    requester_email: Optional[str] = Field(
        default=None,
        description="Requester email address",
    ),
) -> Dict[str, Any]:
    """Create a Freshdesk ticket."""
    try:
        headers = _freshdesk_get_headers()

        ticket_data = {
            "subject": subject,
            "description": description,
            "priority": priority,
            "status": 2,
        }

        if requester_email:
            ticket_data["email"] = requester_email

        data = await _api_request(
            "POST",
            _freshdesk_get_url("/tickets"),
            headers,
            json_data=ticket_data,
        )

        ticket = data["ticket"]
        priority_map = {1: "low", 2: "medium", 3: "high", 4: "urgent"}

        return {
            "platform": "freshdesk",
            "success": True,
            "ticket_id": ticket["id"],
            "subject": ticket["subject"],
            "priority": priority_map.get(priority, "medium"),
            "created_at": _format_ts(ticket["created_at"]),
        }
    except Exception as e:
        return _handle_error(e)


# ============================================================================
# Intercom Tools
# ============================================================================

@server.list_resource(
    "/intercom/conversations",
    name="intercom_list_conversations",
    description="List recent Intercom conversations",
    readOnlyHint=True,
)
async def intercom_list_conversations(
    limit: int = Field(
        default=25,
        description="Maximum number of conversations to return (1-100)",
    ),
) -> Dict[str, Any]:
    """List Intercom conversations."""
    try:
        limit = max(1, min(limit, 100))

        headers = _intercom_get_headers()

        data = await _api_request(
            "GET",
            _intercom_get_url("/conversations"),
            headers,
            params={"per_page": str(limit), "sort": "waiting_since"},
        )

        conversations = []
        for conv in data.get("conversations", []):
            conversations.append({
                "id": conv["id"],
                "state": conv.get("state", "unknown"),
                "created_at": datetime.fromtimestamp(conv["created_at"]).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "updated_at": datetime.fromtimestamp(conv["updated_at"]).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "participant_count": len(conv.get("participants", {}).get("data", [])),
            })

        return {
            "platform": "intercom",
            "count": len(conversations),
            "conversations": conversations,
        }
    except Exception as e:
        return _handle_error(e)


@server.read_resource(
    "/intercom/conversation/{conversation_id}",
    name="intercom_get_conversation",
    description="Get detailed Intercom conversation information",
    readOnlyHint=True,
)
async def intercom_get_conversation(
    conversation_id: str = Field(description="Intercom conversation ID"),
    format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: markdown or json",
    ),
) -> Dict[str, Any]:
    """Get Intercom conversation details."""
    try:
        headers = _intercom_get_headers()

        data = await _api_request(
            "GET",
            _intercom_get_url(f"/conversations/{conversation_id}"),
            headers,
        )

        conversation = data

        result = {
            "platform": "intercom",
            "conversation": {
                "id": conversation["id"],
                "state": conversation.get("state", "unknown"),
                "created_at": datetime.fromtimestamp(conversation["created_at"]).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "updated_at": datetime.fromtimestamp(conversation["updated_at"]).strftime("%Y-%m-%d %H:%M:%S UTC"),
            },
        }

        if format == ResponseFormat.JSON:
            return result

        # Markdown format
        markdown = f"""# Conversation {conversation['id']}

**State:** {conversation.get('state', 'unknown')}

**Created:** {datetime.fromtimestamp(conversation['created_at']).strftime('%Y-%m-%d %H:%M:%S UTC')}
**Updated:** {datetime.fromtimestamp(conversation['updated_at']).strftime('%Y-%m-%d %H:%M:%S UTC')}

## Participants
"""

        for participant in conversation.get("participants", {}).get("data", []):
            participant_type = participant.get("type", "unknown")
            markdown += f"\n- **{participant_type}**: {participant.get('name', 'Unknown')}"

        markdown += "\n\n## Conversation Parts\n"

        for part in conversation.get("conversation_parts", {}).get("data", []):
            markdown += f"\n### {part.get('part_type', 'message')}\n"
            markdown += f"**By:** {part.get('author', {}).get('name', 'Unknown')}\n"
            markdown += f"**At:** {datetime.fromtimestamp(part.get('created_at', 0)).strftime('%Y-%m-%d %H:%M:%S UTC')}\n\n"
            markdown += f"{_truncate(part.get('body', ''), 500)}\n"

        return {
            "platform": "intercom",
            "format": format.value,
            "content": markdown,
        }
    except Exception as e:
        return _handle_error(e)


@server.list_resource(
    "/intercom/search_contacts",
    name="intercom_search_contacts",
    description="Search Intercom contacts/users by email or name",
    readOnlyHint=True,
)
async def intercom_search_contacts(
    query: str = Field(description="Search query (email or name)"),
    limit: int = Field(default=10, description="Maximum results to return"),
) -> Dict[str, Any]:
    """Search Intercom contacts."""
    try:
        headers = _intercom_get_headers()

        search_data = {
            "query": {
                "field": "email",
                "operator": "~",
                "value": query,
            }
        }

        data = await _api_request(
            "POST",
            _intercom_get_url("/contacts/search"),
            headers,
            json_data=search_data,
        )

        contacts = []
        for contact in data.get("data", [])[:limit]:
            contacts.append({
                "id": contact["id"],
                "name": contact.get("name", "Unknown"),
                "email": contact.get("email"),
                "created_at": datetime.fromtimestamp(contact.get("created_at", 0)).strftime("%Y-%m-%d %H:%M:%S UTC"),
            })

        return {
            "platform": "intercom",
            "query": query,
            "count": len(contacts),
            "contacts": contacts,
        }
    except Exception as e:
        return _handle_error(e)


@server.call_tool(
    name="intercom_reply_conversation",
    description="Reply to an Intercom conversation",
    destructiveHint=True,
)
async def intercom_reply_conversation(
    conversation_id: str = Field(description="Conversation ID to reply to"),
    message_body: str = Field(description="Reply message body"),
) -> Dict[str, Any]:
    """Reply to an Intercom conversation."""
    try:
        headers = _intercom_get_headers()

        reply_data = {
            "conversation_id": conversation_id,
            "type": "admin",
            "admin_id": "default",
            "body": message_body,
        }

        data = await _api_request(
            "POST",
            _intercom_get_url("/conversations/reply"),
            headers,
            json_data=reply_data,
        )

        return {
            "platform": "intercom",
            "success": True,
            "conversation_id": conversation_id,
            "message": "Reply sent successfully",
            "updated_at": datetime.fromtimestamp(data.get("updated_at", 0)).strftime("%Y-%m-%d %H:%M:%S UTC"),
        }
    except Exception as e:
        return _handle_error(e)


# ============================================================================
# Cross-Platform Tools
# ============================================================================

@server.list_resource(
    "/support/open_tickets",
    name="support_open_tickets",
    description="Get open/pending tickets across all support platforms",
    readOnlyHint=True,
    openWorldHint=True,
)
async def support_open_tickets(
    limit: int = Field(
        default=10,
        description="Maximum tickets per platform",
    ),
) -> Dict[str, Any]:
    """Get open tickets from all platforms."""
    results = {
        "zendesk": {"count": 0, "tickets": [], "error": None},
        "freshdesk": {"count": 0, "tickets": [], "error": None},
        "intercom": {"count": 0, "conversations": [], "error": None},
    }

    # Try Zendesk
    try:
        zd_result = await zendesk_list_tickets(status="open", limit=limit)
        if "error" not in zd_result:
            results["zendesk"]["count"] = zd_result.get("count", 0)
            results["zendesk"]["tickets"] = zd_result.get("tickets", [])
    except Exception as e:
        results["zendesk"]["error"] = str(e)

    # Try Freshdesk
    try:
        fd_result = await freshdesk_list_tickets(status=2, limit=limit)
        if "error" not in fd_result:
            results["freshdesk"]["count"] = fd_result.get("count", 0)
            results["freshdesk"]["tickets"] = fd_result.get("tickets", [])
    except Exception as e:
        results["freshdesk"]["error"] = str(e)

    # Try Intercom
    try:
        ic_result = await intercom_list_conversations(limit=limit)
        if "error" not in ic_result:
            results["intercom"]["count"] = ic_result.get("count", 0)
            results["intercom"]["conversations"] = ic_result.get("conversations", [])
    except Exception as e:
        results["intercom"]["error"] = str(e)

    total = (
        results["zendesk"]["count"]
        + results["freshdesk"]["count"]
        + results["intercom"]["count"]
    )

    return {
        "total_open": total,
        "by_platform": results,
    }


if __name__ == "__main__":
    server.run()
