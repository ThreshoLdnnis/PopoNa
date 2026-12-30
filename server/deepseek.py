"""Synchronous DeepSeek Chat Completions adapter for the PopoNa server."""

import http.client
import json
import re
from contextlib import closing

from .errors import ApiError

DEFAULT_MODEL = "deepseek-flash"
MAX_RESPONSE_BYTES = 64 * 1024


class DeepSeek:
    """Only the backend chooses the destination, key and model."""

    def __init__(self, api_key, model=DEFAULT_MODEL, timeout=18):
        if not re.fullmatch(r"[!-~]{1,512}", api_key):
            raise ValueError("Invalid DEEPSEEK_API_KEY")
        if not re.fullmatch(r"[a-zA-Z0-9._-]{1,96}", model):
            raise ValueError("Invalid DEEPSEEK_MODEL")
        self._key = api_key
        self.model = model
        self.timeout = timeout

    def complete(self, system, packet):
        # JSON mode requires an explicit JSON instruction in the messages.
        content = json.dumps(packet, ensure_ascii=False, allow_nan=False)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"},
            # Include the compact design brief in the same completion.
            "max_tokens": 960,
            "stream": False,
        }
        headers = {"Authorization": "Bearer " + self._key, "Content-Type": "application/json"}
        try:
            with closing(http.client.HTTPSConnection("api.deepseek.com", timeout=self.timeout)) as conn:
                conn.request("POST", "/chat/completions",
                             json.dumps(payload, ensure_ascii=False).encode(), headers)
                response = conn.getresponse()
                if response.status == 429:
                    raise ApiError(503, "model_busy")
                if response.status in (401, 402, 403):
                    raise ApiError(503, "model_unavailable")
                if response.status != 200:
                    raise ApiError(502, "upstream_error")
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except TimeoutError:
            raise ApiError(504, "model_timeout") from None
        except (http.client.HTTPException, OSError):
            raise ApiError(502, "model_connection") from None

        # Reject truncated output and whitespace-only JSON responses. Never pass
        # provider messages, billing details or reasoning_content on to the UI.
        try:
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError
            choice = json.loads(body)["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError
            content = choice["message"]["content"]
            if isinstance(content, str):
                content = content.strip()
                wrapper = re.fullmatch(r"\x60{3}(?:json)?\s*(\{.*\})\s*\x60{3}", content, re.S | re.I)
                if wrapper:
                    content = wrapper.group(1)
            result = json.loads(content)
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (KeyError, IndexError, TypeError, ValueError, RecursionError):
            raise ApiError(502, "invalid_design") from None
