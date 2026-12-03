# Agentic Commerce Protection Plan Sandbox

A 100% local, zero-cloud-account protection plan discovery, OTP sign-in, Poppy order-approval, and mock wallet checkout sandbox.

## Quick Start

```bash
pip install -r requirements.txt
python smoke_test.py
```

Run the live FastAPI + `/sandbox` dashboard + `/mcp` HTTP server:
```bash
uvicorn server:app --port 8080
```
Open `http://127.0.0.1:8080/sandbox` in your browser.

## Universal AI Connections

- **Claude Desktop / Claude Code (Plugin)**: Install this repo as a Claude plugin (`.claude-plugin/plugin.json` + `.mcp.json`) or run `python server.py --stdio`.
- **Antigravity / Cursor / Windsurf / VS Code**: Point your MCP client at `python server.py --stdio` (or `http://127.0.0.1:8080/mcp` when running `uvicorn`).
- **ChatGPT Custom GPTs / OpenAPI / Poppy**: Deploy `uvicorn server:app` to an HTTPS host and import `/openapi.json` or `/.well-known/poppy.json`.
- **Local Ollama / Gemini CLI**:
  - Ollama (default `qwen2.5:7b`): `python local_agent_cli.py`
  - Gemini: set `GEMINI_API_KEY` in your environment and run `python local_agent_cli.py`
