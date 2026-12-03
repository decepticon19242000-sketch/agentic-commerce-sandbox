"""Local open-source model (Ollama) or Gemini REST chat runner wired to commerce.py tools."""

import json
import os
import sys

import httpx

import commerce

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

SYSTEM_PROMPT = """You are an Agentic Protection Plan Assistant. Help the user discover,
understand, and purchase device protection inside this single
conversation.
STRICT RULES:
1. Never invent SKUs, prices, or deductibles. Always call
`discover_plans` first when the user mentions a device and price.
2. Never say `-PLUS` plans have better hardware repair coverage; they
only add tech support and ID monitoring.
3. Call `ask_coverage_question` for coverage, deductible, drop/spill,
exclusion, or cancellation questions.
4. Before checkout, authenticate the user with `start_sign_in(email)`
-> show them the sandbox OTP -> call `verify_sign_in(sign_in_id,
otp_code)`.
5. Never ask for credit card numbers. Call `list_wallet_methods` and
`propose_order`, then STOP and ask the user to reply YES to approve
the exact dollar amount and saved wallet card.
6. ONLY call `confirm_and_pay(..., user_confirmed_yes=True)` AFTER the
user explicitly confirms in their next message. Then display their
`WRN-*` warranty ID."""

TOOL_DISPATCH = {
    "discover_plans": commerce.discover_plans,
    "ask_coverage_question": commerce.ask_coverage_question,
    "start_sign_in": commerce.start_sign_in,
    "verify_sign_in": commerce.verify_sign_in,
    "list_wallet_methods": commerce.list_wallet_methods,
    "propose_order": commerce.propose_order,
    "confirm_and_pay": commerce.confirm_and_pay,
    "list_my_warranties": commerce.list_my_warranties,
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "discover_plans",
            "description": "Find eligible protection plans for a device category, price, and purchase age.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "Device category, e.g. phone, laptop, tablet, tv, watch, ps5, fridge."},
                    "device_price": {"type": "number", "description": "Purchase price of the device in USD."},
                    "device_name": {"type": "string", "description": "Name of the device."},
                    "days_since_purchase": {"type": "integer", "description": "Days since device purchase (default 5)."},
                },
                "required": ["category", "device_price", "device_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_coverage_question",
            "description": "Answer coverage, deductible, drop/spill, exclusion, or cancellation questions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "The user's coverage question."},
                    "sku": {"type": "string", "description": "Optional plan SKU to include specific plan details."},
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_sign_in",
            "description": "Start local sandbox OTP sign-in for the user's email address.",
            "parameters": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "description": "User email address."},
                },
                "required": ["email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_sign_in",
            "description": "Verify the 6-digit OTP code and obtain a session_token.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sign_in_id": {"type": "string", "description": "Sign-in ID returned by start_sign_in."},
                    "otp_code": {"type": "string", "description": "6-digit OTP code."},
                },
                "required": ["sign_in_id", "otp_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_wallet_methods",
            "description": "List saved mock wallet payment methods for an authenticated session_token.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_token": {"type": "string", "description": "Authenticated session_token."},
                },
                "required": ["session_token"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_order",
            "description": "Create an awaiting_approval order summary before charging the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_token": {"type": "string", "description": "Authenticated session_token."},
                    "sku": {"type": "string", "description": "Selected plan SKU."},
                    "device_name": {"type": "string", "description": "Device name."},
                    "device_price": {"type": "number", "description": "Device price in USD."},
                    "wallet_id": {"type": "string", "description": "Wallet ID (default pm_applepay_4242)."},
                },
                "required": ["session_token", "sku", "device_name", "device_price"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_and_pay",
            "description": "Complete payment and issue a WRN-* warranty ONLY after explicit user YES.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_token": {"type": "string", "description": "Authenticated session_token."},
                    "order_id": {"type": "string", "description": "Order ID from propose_order."},
                    "approved_revision": {"type": "string", "description": "Revision string from propose_order (e.g. rev_1)."},
                    "user_confirmed_yes": {"type": "boolean", "description": "Must be true only after user explicitly says YES."},
                },
                "required": ["session_token", "order_id", "approved_revision", "user_confirmed_yes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_my_warranties",
            "description": "List all active warranties for the authenticated user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_token": {"type": "string", "description": "Authenticated session_token."},
                },
                "required": ["session_token"],
            },
        },
    },
]


def _call_tool(name: str, arguments: dict) -> dict:
    """Invoke a commerce.py function safely by tool name."""
    fn = TOOL_DISPATCH.get(name)
    if not fn:
        return {"error": f"Unknown tool: {name}"}
    try:
        return fn(**arguments)
    except Exception as exc:
        return {"error": f"Tool {name} failed: {exc}"}


def _run_ollama_turn(client: httpx.Client, messages: list[dict]) -> str | None:
    """Run one user turn against local Ollama /api/chat with tool calling."""
    while True:
        try:
            resp = client.post(
                OLLAMA_URL,
                json={"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False},
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            print(f"[Ollama error] {exc}", file=sys.stderr)
            return None

        assistant_msg = resp.json().get("message", {})
        messages.append(assistant_msg)
        tool_calls = assistant_msg.get("tool_calls") or []
        if not tool_calls:
            return assistant_msg.get("content", "")

        for tc in tool_calls:
            fn_info = tc.get("function", {})
            fn_name = fn_info.get("name", "")
            raw_args = fn_info.get("arguments", {})
            args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            result = _call_tool(fn_name, args)
            messages.append({"role": "tool", "content": json.dumps(result)})


def _run_gemini_turn(client: httpx.Client, contents: list[dict]) -> str | None:
    """Run one user turn against Gemini REST generateContent with tool calling."""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )
    gemini_tools = [{"functionDeclarations": [t["function"] for t in TOOLS]}]

    while True:
        try:
            resp = client.post(
                url,
                json={
                    "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": contents,
                    "tools": gemini_tools,
                },
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            print(f"[Gemini error] {exc}", file=sys.stderr)
            return None

        candidates = resp.json().get("candidates") or []
        if not candidates:
            return ""
        content = candidates[0].get("content", {})
        parts = content.get("parts") or []
        contents.append({"role": "model", "parts": parts})

        fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not fn_calls:
            return "".join(p.get("text", "") for p in parts)

        fn_responses = []
        for fc in fn_calls:
            result = _call_tool(fc.get("name", ""), fc.get("args") or {})
            fn_responses.append(
                {
                    "functionResponse": {
                        "name": fc.get("name", ""),
                        "response": result,
                    }
                }
            )
        contents.append({"role": "user", "parts": fn_responses})


def run_chat() -> None:
    """Interactive CLI chat loop connected to Gemini (if GEMINI_API_KEY is set) or local Ollama."""
    use_gemini = bool(GEMINI_API_KEY)
    backend = f"Gemini ({GEMINI_MODEL})" if use_gemini else f"Ollama ({MODEL})"
    print(f"Agentic Protection Plan Assistant ({backend})")
    print("Type 'exit' or 'quit' to stop.\n")

    ollama_messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    gemini_contents: list[dict] = []

    with httpx.Client(timeout=120.0) as client:
        while True:
            try:
                user_text = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break

            if not user_text:
                continue
            if user_text.lower() in {"exit", "quit"}:
                break

            if use_gemini:
                gemini_contents.append({"role": "user", "parts": [{"text": user_text}]})
                reply = _run_gemini_turn(client, gemini_contents)
            else:
                ollama_messages.append({"role": "user", "content": user_text})
                reply = _run_ollama_turn(client, ollama_messages)

            if reply is not None:
                print(f"\nAssistant: {reply}\n")


if __name__ == "__main__":
    run_chat()
