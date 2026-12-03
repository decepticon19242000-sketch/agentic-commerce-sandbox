"""FastAPI + FastMCP + Poppy REST + /sandbox Live Dashboard server."""

import argparse
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse
try:
    from mcp.server.mcpserver import MCPServer as FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
except ImportError:
    from mcp.server.fastmcp import FastMCP
    TransportSecuritySettings = None
from mcp.types import ToolAnnotations
from pydantic import BaseModel

import commerce
import db

mcp = FastMCP("agentic-commerce")

_READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
_MUTATING = ToolAnnotations(readOnlyHint=False, destructiveHint=False)

for _fn, _ann in (
    (commerce.discover_plans, _READ_ONLY),
    (commerce.ask_coverage_question, _READ_ONLY),
    (commerce.start_sign_in, _MUTATING),
    (commerce.verify_sign_in, _MUTATING),
    (commerce.list_wallet_methods, _READ_ONLY),
    (commerce.propose_order, _MUTATING),
    (commerce.confirm_and_pay, _MUTATING),
    (commerce.list_my_warranties, _READ_ONLY),
):
    mcp.tool(annotations=_ann)(_fn)

_mcp_http_app = None
if hasattr(mcp, "streamable_http_app"):
    _kwargs = {"streamable_http_path": "/mcp", "stateless_http": True}
    if TransportSecuritySettings is not None:
        _kwargs["transport_security"] = TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        )
    _mcp_http_app = mcp.streamable_http_app(**_kwargs)
elif hasattr(mcp, "sse_app"):
    _mcp_http_app = mcp.sse_app()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Manage FastMCP streamable HTTP session manager lifecycle."""
    if hasattr(mcp, "session_manager"):
        async with mcp.session_manager.run():
            yield
    else:
        yield


app = FastAPI(
    title="Agentic Commerce Protection Plan Sandbox",
    version="1.0.0",
    description="100% local protection plan discovery, OTP sign-in, Poppy approval, and mock wallet sandbox.",
    lifespan=_lifespan,
)


def _extract_bearer(authorization: Optional[str]) -> str:
    """Extract bearer token from Authorization header if present."""
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


class CoverageAskRequest(BaseModel):
    question: str
    sku: str = ""


class OAuthTokenRequest(BaseModel):
    email: str = ""
    sign_in_id: str = ""
    otp_code: str = ""


class ProposeOrderRequest(BaseModel):
    session_token: str = ""
    sku: str
    device_name: str
    device_price: float
    wallet_id: str = "pm_applepay_4242"
    order_id: str = ""


class PayOrderRequest(BaseModel):
    session_token: str = ""
    approved_revision: str = "rev_1"
    user_confirmed_yes: bool = True


@app.get("/.well-known/poppy.json")
def poppy_discovery() -> dict:
    """Poppy discovery document advertising OpenAPI, mediated sign-in, and operations approval."""
    return {
        "poppy_version": "0.1",
        "name": "Agentic Commerce Protection Plan Sandbox",
        "openapi": "/openapi.json",
        "auth": {
            "type": "mediated_otp",
            "token_endpoint": "/oauth/token",
        },
        "operations": {
            "approval_header": "Poppy-Approval",
            "propose_endpoint": "/api/orders/propose",
            "pay_endpoint": "/api/sandbox/orders/{order_id}/pay",
        },
        "mcp_endpoint": "/mcp",
        "sandbox_dashboard": "/sandbox",
    }


@app.get("/api/plans")
def api_plans(
    category: str = Query(...),
    device_price: float = Query(...),
    device_name: str = Query("Device"),
    days_since_purchase: int = Query(5),
) -> dict:
    """Discover eligible protection plans."""
    return commerce.discover_plans(
        category=category,
        device_price=device_price,
        device_name=device_name,
        days_since_purchase=days_since_purchase,
    )


@app.post("/api/coverage/ask")
def api_coverage_ask(body: CoverageAskRequest) -> dict:
    """Answer coverage and plan detail questions."""
    return commerce.ask_coverage_question(question=body.question, sku=body.sku)


@app.post("/oauth/token")
def api_oauth_token(body: OAuthTokenRequest) -> dict:
    """Start or verify local sandbox OTP sign-in."""
    if body.sign_in_id and body.otp_code:
        result = commerce.verify_sign_in(body.sign_in_id, body.otp_code)
        if not result.get("authenticated"):
            raise HTTPException(status_code=401, detail=result.get("error", "Invalid OTP"))
        return result
    if body.email:
        result = commerce.start_sign_in(body.email)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    raise HTTPException(
        status_code=400,
        detail="Provide 'email' to start sign-in, or 'sign_in_id' and 'otp_code' to verify.",
    )


@app.get("/api/wallet/methods")
def api_wallet_methods(
    session_token: str = Query(""),
    authorization: Optional[str] = Header(None),
) -> dict:
    """List saved mock wallet methods for an authenticated session."""
    token = session_token or _extract_bearer(authorization)
    result = commerce.list_wallet_methods(token)
    if "error" in result:
        raise HTTPException(status_code=401, detail=result["error"])
    return result


@app.post("/api/orders/propose")
def api_propose_order(
    body: ProposeOrderRequest,
    authorization: Optional[str] = Header(None),
    poppy_approval: Optional[str] = Header(None, alias="Poppy-Approval"),
):
    """Poppy-style order proposal: returns HTTP 403 approval_required unless Poppy-Approval matches rev_1."""
    token = body.session_token or _extract_bearer(authorization)

    if body.order_id and poppy_approval == "rev_1":
        with db.get_connection() as conn:
            row = conn.execute(
                "SELECT order_id, revision, amount_cents, plan_name FROM orders WHERE order_id = ?",
                (body.order_id,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Order not found")
            conn.execute(
                "UPDATE orders SET status = 'approved' WHERE order_id = ?",
                (body.order_id,),
            )
            conn.commit()
        return {
            "approved": True,
            "order_id": row["order_id"],
            "revision": row["revision"],
            "plan_name": row["plan_name"],
            "exact_total_usd": round(row["amount_cents"] / 100.0, 2),
        }

    proposed = commerce.propose_order(
        session_token=token,
        sku=body.sku,
        device_name=body.device_name,
        device_price=body.device_price,
        wallet_id=body.wallet_id,
    )
    if "error" in proposed:
        raise HTTPException(status_code=400, detail=proposed["error"])

    if not poppy_approval:
        return JSONResponse(
            status_code=403,
            content={
                "error": "approval_required",
                "order_id": proposed["order_id"],
                "revision": proposed["revision"],
                "exact_total_usd": proposed["exact_total_usd"],
                "pay_with_label": proposed["pay_with_label"],
            },
        )

    if poppy_approval == proposed["revision"]:
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE orders SET status = 'approved' WHERE order_id = ?",
                (proposed["order_id"],),
            )
            conn.commit()
        proposed["approved"] = True
        return proposed

    raise HTTPException(status_code=403, detail="Poppy-Approval header does not match order revision")


@app.post("/api/sandbox/orders/{order_id}/pay")
def api_pay_order(
    order_id: str,
    body: Optional[PayOrderRequest] = None,
    authorization: Optional[str] = Header(None),
) -> dict:
    """Mint mock wallet token and create WRN-* warranty for an awaiting_approval or approved order."""
    req = body or PayOrderRequest()
    token = req.session_token or _extract_bearer(authorization)

    with db.get_connection() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE order_id = ?", (order_id,)
        ).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail=f"Order not found: {order_id}")

        if not token:
            sess = conn.execute(
                "SELECT token FROM otp_sessions WHERE email = ? AND verified = 1 "
                "ORDER BY created_at DESC LIMIT 1",
                (order["email"],),
            ).fetchone()
            if sess:
                token = sess["token"]

        if order["status"] == "approved":
            conn.execute(
                "UPDATE orders SET status = 'awaiting_approval' WHERE order_id = ?",
                (order_id,),
            )
            conn.commit()

    result = commerce.confirm_and_pay(
        session_token=token,
        order_id=order_id,
        approved_revision=req.approved_revision,
        user_confirmed_yes=req.user_confirmed_yes,
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.get("/api/sandbox/state")
def api_sandbox_state() -> dict:
    """Return live SQLite sandbox snapshot for the /sandbox dashboard."""
    return db.get_dashboard_snapshot()


@app.post("/api/sandbox/reset")
def api_sandbox_reset() -> dict:
    """Reset all sandbox tables."""
    return db.reset_db()


SANDBOX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agentic Commerce Sandbox</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0b0f17;
      --card: #131a26;
      --border: #243044;
      --text: #e6edf7;
      --muted: #8b9bb4;
      --accent: #38bdf8;
      --green: #34d399;
      --amber: #fbbf24;
      --red: #f87171;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 24px;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
    }
    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 20px;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }
    h1 { margin: 0; font-size: 20px; }
    .meta { color: var(--muted); font-size: 13px; margin-top: 4px; }
    button {
      background: #1f2937;
      color: var(--text);
      border: 1px solid var(--border);
      padding: 8px 14px;
      border-radius: 8px;
      cursor: pointer;
      font-weight: 600;
    }
    button:hover { border-color: var(--red); color: var(--red); }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
      gap: 16px;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      overflow-x: auto;
    }
    .card h2 {
      margin: 0 0 12px 0;
      font-size: 15px;
      color: var(--accent);
    }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td {
      text-align: left;
      padding: 6px 8px;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }
    th { color: var(--muted); font-weight: 600; }
    .pill {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      background: #1e293b;
    }
    .ok { color: var(--green); }
    .warn { color: var(--amber); }
    .empty { color: var(--muted); font-style: italic; padding: 8px 0; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Agentic Commerce Protection Plan Sandbox</h1>
      <div class="meta" id="status">Refreshing every 2s...</div>
    </div>
    <button onclick="resetSandbox()">Reset Sandbox</button>
  </header>

  <div class="grid">
    <section class="card">
      <h2>Live OTP Sessions</h2>
      <div id="otp"></div>
    </section>
    <section class="card">
      <h2>Orders (Pending &amp; Paid)</h2>
      <div id="orders"></div>
    </section>
    <section class="card">
      <h2>Minted Wallet Tokens (tok_wallet_*)</h2>
      <div id="tokens"></div>
    </section>
    <section class="card">
      <h2>Active Warranties (WRN-*)</h2>
      <div id="warranties"></div>
    </section>
  </div>

  <script>
    function renderTable(elId, rows, cols) {
      const el = document.getElementById(elId);
      if (!rows || rows.length === 0) {
        el.innerHTML = '<div class="empty">No records yet</div>';
        return;
      }
      const head = cols.map(c => `<th>${c.label}</th>`).join('');
      const body = rows.map(r => '<tr>' + cols.map(c => `<td>${c.render ? c.render(r) : (r[c.key] ?? '')}</td>`).join('') + '</tr>').join('');
      el.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
    }

    async function refresh() {
      try {
        const res = await fetch('/api/sandbox/state');
        const data = await res.json();
        document.getElementById('status').textContent = `Last updated: ${data.updated_at}`;

        renderTable('otp', data.otp_sessions, [
          { key: 'email', label: 'Email' },
          { key: 'otp_code', label: 'OTP' },
          { key: 'verified', label: 'Verified', render: r => r.verified ? '<span class="pill ok">YES</span>' : '<span class="pill warn">PENDING</span>' },
          { key: 'sign_in_id', label: 'Sign-In ID' }
        ]);

        renderTable('orders', data.orders, [
          { key: 'order_id', label: 'Order ID' },
          { key: 'email', label: 'Email' },
          { key: 'sku', label: 'SKU' },
          { key: 'amount_cents', label: 'Total', render: r => '$' + (r.amount_cents / 100).toFixed(2) },
          { key: 'status', label: 'Status', render: r => `<span class="pill ${r.status === 'paid' ? 'ok' : 'warn'}">${r.status}</span>` }
        ]);

        renderTable('tokens', data.wallet_tokens, [
          { key: 'token', label: 'Token' },
          { key: 'order_id', label: 'Order ID' },
          { key: 'wallet_id', label: 'Wallet' },
          { key: 'max_amount_cents', label: 'Max', render: r => '$' + (r.max_amount_cents / 100).toFixed(2) }
        ]);

        renderTable('warranties', data.warranties, [
          { key: 'warranty_id', label: 'Warranty ID' },
          { key: 'email', label: 'Email' },
          { key: 'device_name', label: 'Device' },
          { key: 'plan_name', label: 'Plan' },
          { key: 'status', label: 'Status', render: r => `<span class="pill ok">${r.status}</span>` }
        ]);
      } catch (err) {
        document.getElementById('status').textContent = 'Error polling /api/sandbox/state';
      }
    }

    async function resetSandbox() {
      await fetch('/api/sandbox/reset', { method: 'POST' });
      await refresh();
    }

    refresh();
    setInterval(refresh, 2000);
  </script>
</body>
</html>
"""


@app.get("/sandbox", response_class=HTMLResponse)
def sandbox_dashboard() -> HTMLResponse:
    """Serve the self-contained dark-mode live sandbox dashboard."""
    return HTMLResponse(content=SANDBOX_HTML)


if _mcp_http_app is not None:
    app.mount("/", _mcp_http_app)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Agentic Commerce Sandbox Server")
    parser.add_argument("--stdio", action="store_true", help="Run FastMCP over stdio")
    args = parser.parse_args()
    if args.stdio:
        mcp.run(transport="stdio")
    else:
        import uvicorn

        uvicorn.run(app, host="127.0.0.1", port=8080)
