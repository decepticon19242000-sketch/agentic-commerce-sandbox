"""Shared business logic for the Agentic Commerce Protection Plan Sandbox.

Called by both FastMCP tools, Poppy-style REST endpoints, and the local Ollama CLI.
All public tool functions accept only flat primitive parameters (str, float, int, bool).
"""

import json
from pathlib import Path
import uuid

from db import get_connection, init_db, utc_now_iso

PLANS_PATH = Path(__file__).resolve().parent / "mock_plans.json"

CATEGORY_ALIASES = {
    "phone": "smartphone",
    "smartphone": "smartphone",
    "smartphones": "smartphone",
    "mobile": "smartphone",
    "iphone": "smartphone",
    "macbook": "laptop",
    "notebook": "laptop",
    "laptop": "laptop",
    "laptops": "laptop",
    "watch": "wearable",
    "smartwatch": "wearable",
    "wearable": "wearable",
    "ps5": "gaming_audio",
    "console": "gaming_audio",
    "headphones": "gaming_audio",
    "audio": "gaming_audio",
    "gaming_audio": "gaming_audio",
    "fridge": "appliance",
    "washer": "appliance",
    "appliance": "appliance",
    "appliances": "appliance",
    "ipad": "tablet",
    "tablet": "tablet",
    "tablets": "tablet",
    "tv": "tv",
    "television": "tv",
}


def _load_catalog() -> dict:
    """Load mock_plans.json from the project root."""
    with PLANS_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _normalize_category(category: str) -> str:
    """Normalize device category aliases into canonical catalog categories."""
    key = category.strip().lower()
    return CATEGORY_ALIASES.get(key, key)


def _require_session(session_token: str) -> dict | None:
    """Validate a verified session_token and return its otp_sessions row as a dict."""
    if not session_token:
        return None
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT sign_in_id, email, token, verified FROM otp_sessions "
            "WHERE token = ? AND verified = 1",
            (session_token,),
        ).fetchone()
    return dict(row) if row else None


def discover_plans(
    category: str,
    device_price: float,
    device_name: str,
    days_since_purchase: int = 5,
) -> dict:
    """Discover eligible protection plans for a device category, price, and purchase age."""
    catalog = _load_catalog()
    rules = catalog["eligibility_rules"]
    max_days = int(rules.get("purchase_window_days", 60))

    if days_since_purchase > max_days:
        return {
            "eligible": False,
            "reason": "Past 60-day window",
            "device_name": device_name,
            "days_since_purchase": days_since_purchase,
        }

    normalized_category = _normalize_category(category)
    matching_plans = [
        plan
        for plan in catalog["plans"]
        if plan["category"] == normalized_category
        and float(plan["price_band_min"]) <= float(device_price) <= float(plan["price_band_max"])
    ]

    return {
        "eligible": len(matching_plans) > 0,
        "device_name": device_name,
        "category": normalized_category,
        "device_price": float(device_price),
        "days_since_purchase": int(days_since_purchase),
        "currency": catalog.get("currency", "USD"),
        "plus_tier_note": rules["plus_tier_note"],
        "plans": matching_plans,
    }


def ask_coverage_question(question: str, sku: str = "") -> dict:
    """Answer a coverage, deductible, exclusion, or cancellation question using FAQ and optional SKU."""
    catalog = _load_catalog()
    q_lower = question.lower()

    matched_faqs = []
    for entry in catalog["coverage_faq"]:
        if any(kw.lower() in q_lower for kw in entry["keywords"]):
            matched_faqs.append({"topic": entry["topic"], "answer": entry["answer"]})

    if not matched_faqs:
        matched_faqs = [
            {"topic": entry["topic"], "answer": entry["answer"]}
            for entry in catalog["coverage_faq"]
        ]

    plan_details = None
    if sku:
        sku_upper = sku.strip().upper()
        for plan in catalog["plans"]:
            if plan["sku"].upper() == sku_upper:
                plan_details = {
                    "sku": plan["sku"],
                    "name": plan["name"],
                    "plan_price": plan["plan_price"],
                    "billing": plan["billing"],
                    "term_months": plan["term_months"],
                    "deductible": plan["deductible"],
                    "adh_covered": plan["adh_covered"],
                    "highlights": plan["highlights"],
                }
                break

    result = {
        "question": question,
        "faq_answers": matched_faqs,
        "plus_tier_note": catalog["eligibility_rules"]["plus_tier_note"],
    }
    if plan_details is not None:
        result["plan_details"] = plan_details
    elif sku:
        result["plan_error"] = f"Unknown SKU: {sku}"
    return result


def start_sign_in(email: str) -> dict:
    """Start local sandbox OTP sign-in for an email and return sign_in_id + demo_otp_hint."""
    init_db()
    clean_email = email.strip()
    if not clean_email or "@" not in clean_email:
        return {"error": "Valid email address is required."}

    sign_in_id = f"si_{uuid.uuid4().hex[:12]}"
    otp_code = f"{uuid.uuid4().int % 1_000_000:06d}"

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO otp_sessions (sign_in_id, email, otp_code, token, verified, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (sign_in_id, clean_email, otp_code, "", 0, utc_now_iso()),
        )
        conn.commit()

    return {
        "sign_in_id": sign_in_id,
        "email": clean_email,
        "demo_otp_hint": otp_code,
        "message": "OTP generated in local sandbox inbox",
    }


def verify_sign_in(sign_in_id: str, otp_code: str) -> dict:
    """Verify the 6-digit sandbox OTP code and issue a session_token."""
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT sign_in_id, email, otp_code, verified FROM otp_sessions WHERE sign_in_id = ?",
            (sign_in_id.strip(),),
        ).fetchone()

        if not row:
            return {"authenticated": False, "error": "Unknown sign_in_id"}
        if row["otp_code"] != otp_code.strip():
            return {"authenticated": False, "error": "Invalid OTP code"}

        session_token = f"st_tok_{uuid.uuid4().hex}"
        conn.execute(
            "UPDATE otp_sessions SET verified = 1, token = ? WHERE sign_in_id = ?",
            (session_token, row["sign_in_id"]),
        )
        conn.commit()

    return {
        "authenticated": True,
        "session_token": session_token,
        "email": row["email"],
    }


def list_wallet_methods(session_token: str) -> dict:
    """Return saved mock wallet payment methods for an authenticated session_token."""
    session = _require_session(session_token)
    if not session:
        return {"error": "Invalid or unverified session_token"}

    catalog = _load_catalog()
    return {
        "email": session["email"],
        "wallet_methods": catalog["mock_wallet_methods"],
    }


def propose_order(
    session_token: str,
    sku: str,
    device_name: str,
    device_price: float,
    wallet_id: str = "pm_applepay_4242",
) -> dict:
    """Create an awaiting_approval order after validating session, SKU price band, and wallet."""
    session = _require_session(session_token)
    if not session:
        return {"error": "Invalid or unverified session_token"}

    catalog = _load_catalog()
    sku_upper = sku.strip().upper()
    plan = next((p for p in catalog["plans"] if p["sku"].upper() == sku_upper), None)
    if not plan:
        return {"error": f"Unknown SKU: {sku}"}

    price_val = float(device_price)
    if not (float(plan["price_band_min"]) <= price_val <= float(plan["price_band_max"])):
        return {
            "error": (
                f"Device price ${price_val:.2f} is outside allowed band "
                f"${plan['price_band_min']:.2f}-${plan['price_band_max']:.2f} for {plan['sku']}"
            )
        }

    wallet = next(
        (w for w in catalog["mock_wallet_methods"] if w["wallet_id"] == wallet_id),
        None,
    )
    if not wallet:
        return {"error": f"Unknown wallet_id: {wallet_id}"}

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    revision = "rev_1"
    amount_cents = int(round(float(plan["plan_price"]) * 100))

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO orders (order_id, email, device_name, device_price, sku, plan_name, "
            "amount_cents, wallet_id, revision, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                order_id,
                session["email"],
                device_name,
                price_val,
                plan["sku"],
                plan["name"],
                amount_cents,
                wallet["wallet_id"],
                revision,
                "awaiting_approval",
                utc_now_iso(),
            ),
        )
        conn.commit()

    return {
        "order_id": order_id,
        "revision": revision,
        "sku": plan["sku"],
        "plan_name": plan["name"],
        "exact_total_usd": round(amount_cents / 100.0, 2),
        "amount_cents": amount_cents,
        "wallet_id": wallet["wallet_id"],
        "pay_with_label": wallet["label"],
        "requires_explicit_user_approval": True,
    }


def confirm_and_pay(
    session_token: str,
    order_id: str,
    approved_revision: str,
    user_confirmed_yes: bool,
) -> dict:
    """Confirm an awaiting_approval order, mint a single-use mock wallet token, and issue WRN-*."""
    session = _require_session(session_token)
    if not session:
        return {"error": "Invalid or unverified session_token"}

    if user_confirmed_yes is not True:
        return {"error": "Explicit user confirmation (user_confirmed_yes=True) is required."}

    init_db()
    with get_connection() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE order_id = ? AND email = ?",
            (order_id.strip(), session["email"]),
        ).fetchone()

        if not order:
            return {"error": f"Order not found for user: {order_id}"}
        if order["status"] != "awaiting_approval":
            return {"error": f"Order {order_id} is in status '{order['status']}', not 'awaiting_approval'."}
        if approved_revision != order["revision"]:
            return {
                "error": (
                    f"Revision mismatch: expected '{order['revision']}', "
                    f"got '{approved_revision}'."
                )
            }

        catalog = _load_catalog()
        plan = next((p for p in catalog["plans"] if p["sku"] == order["sku"]), None)
        if not plan:
            return {"error": f"Plan metadata missing for SKU {order['sku']}"}

        wallet_token = f"tok_wallet_{uuid.uuid4().hex[:12]}_{order['amount_cents']}"
        warranty_id = f"WRN-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now_iso()

        conn.execute(
            "INSERT INTO wallet_tokens (token, order_id, wallet_id, max_amount_cents, used, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (wallet_token, order["order_id"], order["wallet_id"], order["amount_cents"], 1, now),
        )
        conn.execute(
            "UPDATE orders SET status = ? WHERE order_id = ?",
            ("paid", order["order_id"]),
        )
        conn.execute(
            "INSERT INTO warranties (warranty_id, order_id, email, device_name, sku, plan_name, "
            "term_months, deductible, wallet_token, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                warranty_id,
                order["order_id"],
                order["email"],
                order["device_name"],
                order["sku"],
                order["plan_name"],
                int(plan["term_months"]),
                float(plan["deductible"]),
                wallet_token,
                "active",
                now,
            ),
        )
        conn.commit()

    return {
        "warranty_id": warranty_id,
        "order_id": order["order_id"],
        "wallet_token": wallet_token,
        "plan_name": order["plan_name"],
        "deductible": float(plan["deductible"]),
        "term_months": int(plan["term_months"]),
        "status": "active",
    }


def list_my_warranties(session_token: str) -> dict:
    """List all warranties belonging to the authenticated session_token's email."""
    session = _require_session(session_token)
    if not session:
        return {"error": "Invalid or unverified session_token"}

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT warranty_id, order_id, email, device_name, sku, plan_name, "
            "term_months, deductible, wallet_token, status, created_at "
            "FROM warranties WHERE email = ? ORDER BY created_at DESC",
            (session["email"],),
        ).fetchall()

    return {
        "email": session["email"],
        "warranties": [dict(r) for r in rows],
    }
