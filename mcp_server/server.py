"""MCP server for the Halcyon HR/IT data in Postgres.

The agent never talks to Postgres directly. It calls these tools over MCP, and
every tool runs a parameterised query against a fixed statement, so no free-form
SQL can reach the database from a prompt.

Run it on its own:
    DATABASE_URL=... python -m mcp_server.server
"""
from __future__ import annotations

import json
import os
import re
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row

from mcp.server.mcpserver import MCPServer

EMPLOYEE_ID_RE = re.compile(r"^E\d{3}$")
PRIORITIES = {"P1", "P2", "P3", "P4"}
CATEGORIES = {
    "access and accounts", "hardware", "software", "network and vpn",
    "email and collaboration", "security", "other",
}

server = MCPServer(
    name="halcyon-helpdesk-db",
    instructions=(
        "Employee records, leave balances, assets and helpdesk tickets for Halcyon Systems. "
        "All tools take an employee_id such as E102."
    ),
)


def _connect() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk")
    return psycopg.connect(url, row_factory=dict_row)


def _clean(value):
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _rows(cursor) -> list[dict]:
    return [{k: _clean(v) for k, v in row.items()} for row in cursor.fetchall()]


def _check_id(employee_id: str) -> str:
    employee_id = (employee_id or "").strip().upper()
    if not EMPLOYEE_ID_RE.match(employee_id):
        raise ValueError("employee_id must look like E102")
    return employee_id


def _error(message: str) -> str:
    """Validation failures come back as data, not as protocol errors, so the agent can explain them."""
    return json.dumps({"error": message})


@server.tool()
def list_employees() -> str:
    """The employee directory used by the demo sign-in picker: id, name, department and designation only."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "select employee_id, full_name, department, designation from employees order by employee_id"
        )
        rows = _rows(cur)
    return json.dumps({"employees": rows, "count": len(rows)})


@server.tool()
def get_employee(employee_id: str) -> str:
    """Look up one employee's profile: name, department, designation, manager, location, joining date and contact details on file."""
    try:
        employee_id = _check_id(employee_id)
    except ValueError as exc:
        return _error(str(exc))
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            select e.employee_id, e.full_name, e.work_email, e.personal_email, e.phone, e.pan,
                   e.department, e.designation, e.location, e.joined_on, e.employment_status,
                   e.probation_end, m.full_name as manager_name, e.manager_id
            from employees e
            left join employees m on m.employee_id = e.manager_id
            where e.employee_id = %s
            """,
            (employee_id,),
        )
        rows = _rows(cur)
    if not rows:
        return json.dumps({"found": False, "employee_id": employee_id})
    return json.dumps({"found": True, "employee": rows[0]})


@server.tool()
def get_leave_balance(employee_id: str) -> str:
    """Leave balance for one employee, per leave type: entitled, used and remaining days for the current leave year."""
    try:
        employee_id = _check_id(employee_id)
    except ValueError as exc:
        return _error(str(exc))
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            select leave_type, entitled, used, (entitled - used) as remaining
            from leave_balances where employee_id = %s order by leave_type
            """,
            (employee_id,),
        )
        rows = _rows(cur)
    if not rows:
        return json.dumps({"found": False, "employee_id": employee_id})
    total_remaining = sum(r["remaining"] for r in rows)
    return json.dumps({"found": True, "employee_id": employee_id, "balances": rows,
                       "total_remaining": round(total_remaining, 2)})


@server.tool()
def get_direct_reports(employee_id: str) -> str:
    """Employees whose reporting manager is this employee. Used to decide whether a manager may ask about someone else's record."""
    try:
        employee_id = _check_id(employee_id)
    except ValueError as exc:
        return _error(str(exc))
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "select employee_id, full_name, designation from employees where manager_id = %s order by employee_id",
            (employee_id,),
        )
        rows = _rows(cur)
    return json.dumps({"manager_id": employee_id, "reports": rows, "count": len(rows)})


@server.tool()
def get_assets(employee_id: str) -> str:
    """Hardware and equipment currently issued to one employee."""
    try:
        employee_id = _check_id(employee_id)
    except ValueError as exc:
        return _error(str(exc))
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "select asset_tag, kind, model, issued_on from assets where employee_id = %s order by issued_on",
            (employee_id,),
        )
        rows = _rows(cur)
    return json.dumps({"employee_id": employee_id, "assets": rows, "count": len(rows)})


@server.tool()
def list_tickets(employee_id: str, status: str = "") -> str:
    """Helpdesk tickets raised by one employee. Optionally filter by status: open, in_progress or resolved."""
    try:
        employee_id = _check_id(employee_id)
    except ValueError as exc:
        return _error(str(exc))
    status = (status or "").strip().lower()
    with _connect() as conn, conn.cursor() as cur:
        if status:
            if status not in {"open", "in_progress", "resolved"}:
                return _error("status must be open, in_progress or resolved")
            cur.execute(
                """select ticket_id, category, priority, summary, status, created_at
                   from tickets where employee_id = %s and status = %s order by created_at desc""",
                (employee_id, status),
            )
        else:
            cur.execute(
                """select ticket_id, category, priority, summary, status, created_at
                   from tickets where employee_id = %s order by created_at desc""",
                (employee_id,),
            )
        rows = _rows(cur)
    return json.dumps({"employee_id": employee_id, "tickets": rows, "count": len(rows)})


@server.tool()
def get_ticket(ticket_id: str) -> str:
    """Status and details of one helpdesk ticket by ticket number, for example HD-4903."""
    ticket_id = (ticket_id or "").strip().upper()
    if not re.match(r"^HD-\d{4}$", ticket_id):
        return _error("ticket_id must look like HD-4903")
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """select ticket_id, employee_id, category, priority, summary, status, created_at
               from tickets where ticket_id = %s""",
            (ticket_id,),
        )
        rows = _rows(cur)
    if not rows:
        return json.dumps({"found": False, "ticket_id": ticket_id})
    return json.dumps({"found": True, "ticket": rows[0]})


@server.tool()
def create_ticket(employee_id: str, category: str, summary: str, priority: str = "P3") -> str:
    """Raise a helpdesk ticket for one employee and return its ticket number."""
    try:
        employee_id = _check_id(employee_id)
    except ValueError as exc:
        return _error(str(exc))
    category = (category or "").strip()
    if category.lower() not in CATEGORIES:
        return _error("category must be one of: " + ", ".join(sorted(CATEGORIES)))
    priority = (priority or "P3").strip().upper()
    if priority not in PRIORITIES:
        return _error("priority must be one of P1, P2, P3, P4")
    summary = (summary or "").strip()
    if not 8 <= len(summary) <= 300:
        return _error("summary must be 8 to 300 characters")
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("select coalesce(max(substring(ticket_id from 4)::int), 4900) + 1 as next from tickets")
        next_id = cur.fetchone()["next"]
        ticket_id = f"HD-{next_id}"
        cur.execute(
            """insert into tickets (ticket_id, employee_id, category, priority, summary, status)
               values (%s, %s, %s, %s, %s, 'open')""",
            (ticket_id, employee_id, category.title(), priority, summary),
        )
        conn.commit()
    return json.dumps({"created": True, "ticket_id": ticket_id, "status": "open",
                       "priority": priority, "category": category.title()})


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    server.run(transport=transport)  # type: ignore[arg-type]
