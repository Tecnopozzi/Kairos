"""Call the engine with the OpenAI Python SDK: model list, one answer, one stream.

    KAIROS_OPENAI_API_KEY=... MODEL=localrouter:my-model uv run python examples/openai-sdk/chat.py
"""
from __future__ import annotations

import os

from openai import OpenAI

client = OpenAI(base_url=os.environ.get("KAIROS_BASE_URL", "http://127.0.0.1:9201/v1"),
                api_key=os.environ["KAIROS_OPENAI_API_KEY"],
                timeout=3600)  # the engine may think for minutes before it answers
model = os.environ["MODEL"]

print("models:", [m.id for m in client.models.list()])

reply = client.chat.completions.create(model=model, messages=[{"role": "user", "content": "Hello"}])
print("answer:", reply.choices[0].message.content)

stream = client.chat.completions.create(model=model, stream=True,
                                        messages=[{"role": "user", "content": "Hello"}])
print("stream:", "".join(chunk.choices[0].delta.content or "" for chunk in stream if chunk.choices))
