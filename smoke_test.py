"""End-to-end smoke test for the Agentic Commerce Protection Plan Sandbox."""

import sqlite3

from fastapi.testclient import TestClient

import commerce
import db
import server


def main() -> None:
    db.reset_db()

    # 1. Discover $900 phone plans
    discovered = commerce.discover_plans(
        category="phone",
        device_price=900.0,
        device_name="iPhone 16 Pro",
        days_since_purchase=5,
    )
    assert discovered["eligible"] is True
    skus = [p["sku"] for p in discovered["plans"]]
    assert "MOCK-PHN-PRO-2Y-ADH" in skus
    assert "plus_tier_note" in discovered

    # 2. Coverage Q&A
    qa = commerce.ask_coverage_question(
        question="Does this cover cracked screen and liquid spill?",
        sku="MOCK-PHN-PRO-2Y-ADH",
    )
    assert qa["plan_details"]["sku"] == "MOCK-PHN-PRO-2Y-ADH"
    assert qa["plan_details"]["adh_covered"] is True
    assert len(qa["faq_answers"]) >= 1

    # 3. OTP sign-in
    sign_in = commerce.start_sign_in("decepticon19242000@gmail.com")
    assert "sign_in_id" in sign_in and "demo_otp_hint" in sign_in
    verified = commerce.verify_sign_in(sign_in["sign_in_id"], sign_in["demo_otp_hint"])
    assert verified["authenticated"] is True
    token = verified["session_token"]

    # 4. List wallet methods & propose 2Y plan
    wallets = commerce.list_wallet_methods(token)
    assert any(w["wallet_id"] == "pm_applepay_4242" for w in wallets["wallet_methods"])

    proposed = commerce.propose_order(
        session_token=token,
        sku="MOCK-PHN-PRO-2Y-ADH",
        device_name="iPhone 16 Pro",
        device_price=900.0,
        wallet_id="pm_applepay_4242",
    )
    assert proposed["order_id"].startswith("ORD-")
    assert proposed["revision"] == "rev_1"
    assert proposed["exact_total_usd"] == 149.0

    # 5. Confirm mock Apple Pay
    receipt = commerce.confirm_and_pay(
        session_token=token,
        order_id=proposed["order_id"],
        approved_revision=proposed["revision"],
        user_confirmed_yes=True,
    )
    assert receipt["warranty_id"].startswith("WRN-")
    assert receipt["wallet_token"].startswith("tok_wallet_")
    assert receipt["status"] == "active"

    # 6. Verify WRN-* exists in commerce.db
    with sqlite3.connect(db.DB_PATH) as conn:
        row = conn.execute(
            "SELECT warranty_id, email, status FROM warranties WHERE warranty_id = ?",
            (receipt["warranty_id"],),
        ).fetchone()
        assert row is not None
        assert row[0] == receipt["warranty_id"]
        assert row[1] == "decepticon19242000@gmail.com"
        assert row[2] == "active"

    # 7. Verify /api/sandbox/state returns HTTP 200 and includes the warranty
    client = TestClient(server.app)
    resp = client.get("/api/sandbox/state")
    assert resp.status_code == 200
    state = resp.json()
    assert any(w["warranty_id"] == receipt["warranty_id"] for w in state["warranties"])

    # Also verify /.well-known/poppy.json and /sandbox
    assert client.get("/.well-known/poppy.json").status_code == 200
    assert client.get("/sandbox").status_code == 200

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
