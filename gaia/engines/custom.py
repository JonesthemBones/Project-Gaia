"""OpenAI-compatible inference for user-configured custom providers."""

import json
import time
import uuid
from typing import Any, AsyncIterator, Dict, List

import httpx


async def stream_custom_chat(
    model: str,
    messages: List[Dict[str, Any]],
    endpoint: str,
    api_key: str = "",
    stream: bool = True,
    **kwargs,
) -> AsyncIterator[Dict[str, Any]]:
    """Call a custom OpenAI-compatible chat-completions endpoint."""
    internal_params = {
        "artifacts", "cadence_smoothing", "gaia_thinking_override", "simulate",
        "smooth", "thinking_budget",
    }
    provider_kwargs = {
        key: value for key, value in kwargs.items()
        if key not in internal_params and not key.startswith("gaia_")
    }
    payload = {"model": model, "messages": messages, "stream": stream, **provider_kwargs}
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(timeout=120.0) as client:
        if stream:
            async with client.stream("POST", endpoint, json=payload, headers=headers) as response:
                if response.status_code >= 400:
                    raise RuntimeError(f"Custom provider returned HTTP {response.status_code}.")
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError as exc:
                        raise RuntimeError("Custom provider returned an invalid streaming response.") from exc
                    if not isinstance(chunk, dict):
                        raise RuntimeError("Custom provider returned an invalid streaming response.")
                    yield chunk
            return

        response = await client.post(
            endpoint,
            json={**payload, "stream": False},
            headers=headers,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"Custom provider returned HTTP {response.status_code}.")
        data = response.json()

    choices = data.get("choices") if isinstance(data, dict) else None
    if not choices or not isinstance(choices[0], dict):
        raise RuntimeError("Custom provider returned an invalid chat completion.")
    message = choices[0].get("message") or {}
    delta = {key: message[key] for key in ("content", "reasoning_content") if key in message}
    yield {
        "id": data.get("id") or f"chatcmpl-custom-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion.chunk",
        "created": data.get("created") or int(time.time()),
        "model": model,
        "choices": [{
            "index": 0,
            "delta": delta,
            "finish_reason": choices[0].get("finish_reason") or "stop",
        }],
    }
