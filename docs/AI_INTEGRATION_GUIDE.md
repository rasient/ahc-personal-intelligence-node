# AI integration guide
Providers return text only. Maturity: **planned < implemented < mock_tested < validated** (nothing is `validated`: no real model was run).
| Adapter | Level | Network | Cost | Needs |
|---|---|---|---|---|
| Manual handoff (request/response files) | mock_tested | none | free | a human or another AI answers `<task>-<n>.response.json` |
| OpenAI-compatible, loopback (`providers.OpenAICompatible`) | mock_tested (local fake server) | loopback | free-local | a local server |
| Ollama (`providers.ollama(model)`) | implemented | loopback | free-local | `ollama serve` + model (e.g. a 4 GB-VRAM-sized model) |
| llama.cpp server (`providers.llamacpp()`) | implemented | loopback | free-local | `llama-server` |
| Codex CLI / Claude Code | implemented, **detect-only; invocation disabled** | external | subscription/paid | L3 approval `external_ai` (sends source off-machine); subscriptions are not API entitlements; no unofficial browser automation |
| Gemini, DeepSeek, Grok, Meta AI APIs | planned | external | paid? | L3 |
Selection: usable (available + permitted), free/local first; the reviewer must be a *different provider family* than the author.
Roles (ChatGPT lead architect, Claude audit, Codex implementation, …) are labels on tasks (`role`); no AI is required for every task.
Manual workflow: `run` → blocked task → `handoff <task>` / `.ahc-development/handoffs/<task>-<n>.request.md` → answer JSON `{"summary","diff"}` into `<task>-<n>.response.json` → `run` again.
