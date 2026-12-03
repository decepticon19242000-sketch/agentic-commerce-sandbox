# Agentic Commerce Protection Plan Sandbox

A 100% local, zero-cloud-account protection plan discovery, OTP sign-in, Poppy order-approval, and mock wallet checkout sandbox.

Works universally across **Claude Desktop, Claude Code, Antigravity, Cursor, Windsurf, VS Code, ChatGPT Custom GPTs, Gemini, and Ollama** via **MCP** (`--stdio` / `/mcp`) and **OpenAPI / Poppy REST**.

---

## 1. Base Setup (Required for All AI Clients)

```bash
git clone https://github.com/decepticon19242000-sketch/agentic-commerce-sandbox.git
cd agentic-commerce-sandbox
pip install -r requirements.txt
python smoke_test.py
```

You should see `ALL CHECKS PASSED`.

*(Optional)* Start the live web dashboard + HTTP server:
```bash
uvicorn server:app --host 127.0.0.1 --port 8080
```
Open `http://127.0.0.1:8080/sandbox` in your browser to watch OTP codes, pending orders, minted `tok_wallet_*` tokens, and `WRN-*` warranties update in real time.

---

## 2. Install on Any AI System

> Replace `/ABS/PATH/TO/agentic-commerce-sandbox` below with the full path where you cloned this repo (e.g. `C:\\Users\\YourName\\agentic-commerce-sandbox` on Windows).

### Claude Desktop
1. Open your `claude_desktop_config.json`:
   - **Windows (Standard)**: `%APPDATA%\Claude\claude_desktop_config.json`
   - **Windows (Microsoft Store / MSIX)**: `%LOCALAPPDATA%\Claude-Data\claude_pzs8sxrjxfjjc\claude_desktop_config.json`
   - **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
2. Add the `agentic-commerce` server under `mcpServers`:
   ```json
   {
     "mcpServers": {
       "agentic-commerce": {
         "command": "python",
         "args": [
           "/ABS/PATH/TO/agentic-commerce-sandbox/server.py",
           "--stdio"
         ]
       }
     }
   }
   ```
3. Fully quit Claude Desktop (system tray → **Quit** on Windows, `Cmd+Q` on macOS) and reopen it.

### Claude Code
Run directly with the bundled `.claude-plugin/` directory:
```bash
claude --plugin-dir /ABS/PATH/TO/agentic-commerce-sandbox
```
Or install from GitHub:
```bash
claude plugin install https://github.com/decepticon19242000-sketch/agentic-commerce-sandbox
```

### Antigravity / Cursor / Windsurf / VS Code
Add this to your client's MCP configuration (`mcp_config.json`, `.cursor/mcp.json`, or `.vscode/mcp.json`):
```json
{
  "mcpServers": {
    "agentic-commerce": {
      "command": "python",
      "args": [
        "/ABS/PATH/TO/agentic-commerce-sandbox/server.py",
        "--stdio"
      ]
    }
  }
}
```
*(Or start `uvicorn server:app --port 8080` and connect via Streamable HTTP at `http://127.0.0.1:8080/mcp`.)*

### Gemini (API Key)
1. Get a free API key from [Google AI Studio](https://aistudio.google.com).
2. Run the included CLI:
   ```powershell
   # PowerShell
   $env:GEMINI_API_KEY = "YOUR_GEMINI_API_KEY"
   python local_agent_cli.py
   ```
   ```bash
   # macOS / Linux
   export GEMINI_API_KEY="YOUR_GEMINI_API_KEY"
   python local_agent_cli.py
   ```

### Ollama (100% Local, No Account Needed)
1. Install & start [Ollama](https://ollama.com) and pull the default model:
   ```bash
   ollama pull qwen2.5:7b
   ```
2. Run:
   ```bash
   python local_agent_cli.py
   ```

### ChatGPT Custom GPTs / Remote OpenAPI / Poppy
1. Deploy `uvicorn server:app --host 0.0.0.0 --port 8080` to an HTTPS host (e.g. Render, Railway, Fly.io, or an ngrok tunnel for testing).
2. In **ChatGPT → Explore GPTs → Create → Configure → Actions → Import from URL**, enter:
   `https://<your-domain>/openapi.json`
3. For Poppy-compatible clients, point discovery to:
   `https://<your-domain>/.well-known/poppy.json`

---

## 3. Test Journey (Try This in Any Connected AI)

1. `"I bought a $900 iPhone 5 days ago. What protection plans are available?"`
2. `"Does the 2-year flagship plan cover cracked screens and liquid spills?"`
3. `"Sign me in with my@email.com and propose the 2-year flagship plan with Apple Pay."`
4. Reply `"YES"` when asked to confirm the exact dollar amount — you will receive a `WRN-*` warranty ID.
