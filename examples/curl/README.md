# curl

[`chat.sh`](chat.sh) lists the models, then sends one chat completion and one
streamed completion.

```sh
KAIROS_OPENAI_API_KEY=choose-a-long-secret MODEL=localrouter:my-model sh examples/curl/chat.sh
```

`KAIROS_BASE_URL` overrides the default `http://127.0.0.1:9201/v1`.
`chat.sh` needs a POSIX `sh` (on Windows: Git Bash or WSL). In PowerShell,
use the [OpenAI SDK example](../openai-sdk/), or list the models with:

```powershell
curl.exe -sS -H "Authorization: Bearer $env:KAIROS_OPENAI_API_KEY" http://127.0.0.1:9201/v1/models
```

## Verified

Run on 23/12/2026 against the engine in front of the [stub backend](../README.md)
(`MODEL=localrouter:stub-model`), exit status 0. Output, ids shortened:

```text
{"object":"list","data":[{"id":"localrouter:stub-model","object":"model","created":0,"owned_by":"localrouter"}]}
{"id":"chatcmpl-…","created":…,"model":"localrouter:stub-model","object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":"stub reply (137 chars received)"},"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2,"prompt_tokens_details":{"cached_tokens":0}}}
data: {"id": "chatcmpl-…", …, "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": null}]}

data: {"id": "chatcmpl-…", …, "choices": [{"index": 0, "delta": {"content": "stub reply (137 chars received)"}, "finish_reason": null}]}

data: {"id": "chatcmpl-…", …, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}

data: [DONE]
```

A wrong key returns HTTP 401. The stub received 137 characters for "Hello":
the engine wraps the message in its prompt layers before forwarding it.
