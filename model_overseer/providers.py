"""Minimal HTTPS adapters. No tools, redirects, file uploads, or shell calls."""
import json
import urllib.error
import urllib.request


class ProviderError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, headers, body):
    req = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers}
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=90) as response:
            payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ProviderError("Provider response exceeded size limit")
        return json.loads(payload)
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"Provider returned HTTP {exc.code}") from None
    except (OSError, ValueError):
        raise ProviderError("Provider network failure or invalid JSON") from None


class OpenAI:
    def __init__(self, model, key, transport=post):
        self.model, self.key, self.transport = model, key, transport

    def complete(self, system, prompt):
        data = self.transport(
            "https://api.openai.com/v1/responses", {"Authorization": f"Bearer {self.key}"},
            {"model": self.model, "instructions": system, "input": prompt,
             "store": False, "max_output_tokens": 8192},
        )
        try:
            if data["status"] != "completed":
                raise ProviderError("OpenAI response was not completed")
            text = "".join(
                part["text"] for item in data["output"] if item.get("type") == "message"
                for part in item["content"] if part["type"] == "output_text"
            )
        except (KeyError, AttributeError, TypeError):
            raise ProviderError("Malformed OpenAI response") from None
        if not text.strip():
            raise ProviderError("OpenAI returned no usable text")
        return text


class Anthropic:
    def __init__(self, model, key, transport=post):
        self.model, self.key, self.transport = model, key, transport

    def complete(self, system, prompt):
        data = self.transport(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": self.key, "anthropic-version": "2023-06-01"},
            {"model": self.model, "system": system, "max_tokens": 8192,
             "messages": [{"role": "user", "content": prompt}]},
        )
        try:
            if data["stop_reason"] != "end_turn":
                raise ProviderError("Claude response did not end normally")
            text = "".join(part["text"] for part in data["content"] if part["type"] == "text")
        except (KeyError, TypeError):
            raise ProviderError("Malformed Claude response") from None
        if not text.strip():
            raise ProviderError("Claude returned no usable text")
        return text
