# AI providers

Ark-Agent talks to a model over HTTPS: either an **OpenAI-compatible** chat API (streaming, tool calls) or an **Anthropic-style** one. It needs a model that supports tool calling.

## Built-in providers

| ID | Name | Kind | Default model |
|---|---|---|---|
| `anthropic` | Anthropic (Claude) | anthropic | `claude-sonnet-4-5` |
| `openai` | OpenAI | openai | `gpt-4o-mini` |
| `openrouter` | OpenRouter | openai | `openrouter/auto` |
| `huggingface` | Hugging Face | openai | `Qwen/Qwen3-Coder-30B-A3B-Instruct` |
| `groq` | Groq | openai | `llama-3.3-70b-versatile` |
| `gemini` | Google Gemini | openai | `gemini-2.5-flash` |
| `deepseek` | DeepSeek | openai | `deepseek-chat` |
| `mistral` | Mistral | openai | `mistral-medium-latest` |
| `xai` | xAI (Grok) | openai | `grok-code-fast-1` |
| `together` | Together AI | openai | `Qwen/Qwen3-Coder-480B-A35B-Instruct-FP8` |
| `cerebras` | Cerebras | openai | `qwen-3-coder-480b` |
| `fireworks` | Fireworks AI | openai | `accounts/fireworks/models/qwen3-coder-480b-a35b-instruct` |
| `nvidia` | NVIDIA NIM | openai | `meta/llama-3.3-70b-instruct` |
| `opencode` | OpenCode Zen | openai | `mimo-v2.5-free` |
| `ollama` | Ollama (local) | openai | `qwen2.5-coder` |
| `lmstudio` | LM Studio (local) | openai | `local-model` |

Model names change quickly; the defaults are only a starting point. Pick the model in the chat (the model chip lists what the provider offers) or on the Settings page.

## Setting one up

- **Settings page**: open the provider, paste the key, Save, Test.
- **CLI**: `ark providers set groq --key gsk_...`
- **Environment**: the variables in [configuration.md](configuration.md#provider-keys).

Keys saved through the page or CLI are stored in `<data>/agent/providers.json` (mode 0600). They are never returned by the API (the page only learns *whether* a key exists and where it came from), never given to the model, never written to chat transcripts (tool output is scrubbed of known keys), and no tool can read the file.

## Custom providers

Any endpoint that speaks the OpenAI chat-completions protocol (a gateway, vLLM, LiteLLM, a self-hosted model) or the Anthropic messages protocol: Settings > AI providers > *Add a custom provider*, or `ark providers set my-llm --base https://host/v1 --model name --key K`. Extra HTTP headers and extra request-body fields can be stored for gateways that need them (header values that look like secrets are masked in the API).

## A local model on the same small machine

Ollama on a 512 MB host is not realistic. Run the model elsewhere (a home PC, a GPU box) and point a custom provider at it. Ark-Agent only needs a base URL it can reach.

## Context and cost

The context meter in the chat shows how full the model's window is; at 80 % (Settings) older turns are summarised automatically (`/compact` does it on demand). `/cost` shows token use. Windows are learned from the provider's model list when it reports them, else a default is used (set `context` for a custom provider).
