"""Small standard-library adapters for hosted and local AI model APIs."""
from __future__ import annotations
import json, os, urllib.error, urllib.parse, urllib.request
from urllib.parse import urlparse

PROVIDERS = {
    "OpenAI": {"base_url": "https://api.openai.com/v1", "models_url": "https://api.openai.com/v1/models"},
    "Anthropic": {"base_url": "https://api.anthropic.com/v1", "models_url": "https://api.anthropic.com/v1/models"},
    "Gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta", "models_url": "https://generativelanguage.googleapis.com/v1beta/models"},
    "Ollama": {"base_url": "http://localhost:11434/v1", "models_url": "http://localhost:11434/api/tags"},
    "LM Studio": {"base_url": "http://localhost:1234/v1", "models_url": "http://localhost:1234/v1/models"},
    "Local OpenAI-compatible": {"base_url": "http://localhost:8000/v1", "models_url": "http://localhost:8000/v1/models"},
}

LOCAL_PROVIDERS = {"Ollama", "LM Studio", "Local OpenAI-compatible"}

class ProviderError(RuntimeError): pass

def _request(url: str, *, api_key: str, provider: str, payload: dict | None = None, timeout: int = 45):
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if provider in {"OpenAI", "LM Studio", "Local OpenAI-compatible"}:
        if api_key: headers["Authorization"] = f"Bearer {api_key}"
    elif provider == "Anthropic":
        headers.update({"x-api-key": api_key, "anthropic-version": "2023-06-01"})
    elif provider == "Gemini":
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({"key": api_key})
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read(5_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(2500).decode("utf-8", "replace")
        raise ProviderError(f"{provider} returned HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise ProviderError(f"Could not contact {provider}: {exc}") from exc

class AIProvider:
    def __init__(self, provider: str, model: str, api_key: str, base_url: str | None = None, timeout: int = 60):
        if provider not in PROVIDERS and provider != "Local OpenAI-compatible": raise ProviderError(f"Unsupported provider: {provider}")
        self.provider, self.model, self.api_key = provider, model.strip(), api_key.strip()
        default_url = PROVIDERS.get(provider, {}).get("base_url", "http://localhost:8000/v1")
        self.base_url = (base_url or default_url).rstrip("/")
        self.timeout = max(5, min(int(timeout), 120))
        if not self.model: raise ProviderError("Choose a model first")
        parsed = urlparse(self.base_url)
        local_hosts = {"localhost", "127.0.0.1", "::1"}
        local_http = parsed.scheme == "http" and parsed.hostname in local_hosts
        if not self.api_key and not local_http: raise ProviderError("An API key is required")
        if (parsed.scheme != "https" and not local_http) or not parsed.hostname or parsed.username or parsed.password:
            raise ProviderError("Provider endpoint must be HTTPS (or HTTP on localhost for a local model)")

    @classmethod
    def discover_models(cls, provider: str, api_key: str, base_url: str | None = None) -> list[str]:
        if provider not in PROVIDERS: raise ProviderError("Select a supported provider")
        if provider not in LOCAL_PROVIDERS and not api_key.strip(): raise ProviderError("Enter the API key before finding models")
        default_url = PROVIDERS[provider]["models_url"]
        endpoint = (base_url or default_url).rstrip("/")
        parsed = urlparse(endpoint)
        if provider in LOCAL_PROVIDERS:
            local_hosts = {"localhost", "127.0.0.1", "::1"}
            local_http = parsed.scheme == "http" and parsed.hostname in local_hosts
            if (parsed.scheme != "https" and not local_http) or not parsed.hostname or parsed.username or parsed.password:
                raise ProviderError("Local endpoint must be HTTPS or HTTP on localhost")
        if provider == "Ollama":
            endpoint = endpoint.removesuffix("/v1").removesuffix("/api/tags") + "/api/tags"
        else:
            endpoint = endpoint.removesuffix("/models") + "/models"
        data = _request(endpoint, api_key=api_key.strip(), provider=provider, timeout=30)
        if provider in {"OpenAI", "LM Studio"}:
            names = [x.get("id", "") for x in data.get("data", []) if isinstance(x, dict)]
        elif provider == "Ollama":
            names = [x.get("name", "") for x in data.get("models", []) if isinstance(x, dict)]
        elif provider == "Local OpenAI-compatible":
            names = [x.get("id", "") for x in data.get("data", []) if isinstance(x, dict)]
        elif provider == "Anthropic":
            names = [x.get("id", "") for x in data.get("data", []) if isinstance(x, dict)]
        else:
            names = [x.get("name", "").removeprefix("models/") for x in data.get("models", [])
                     if isinstance(x, dict) and "generateContent" in x.get("supportedGenerationMethods", [])]
        excluded = ("embedding", "embed", "whisper", "dall-e", "tts", "audio", "transcribe", "moderation", "realtime")
        names = sorted({n for n in names if n and not any(token in n.lower() for token in excluded)}, key=str.casefold)
        if not names: raise ProviderError("The provider returned no compatible text-generation models for this key")
        return names

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        system = "\n\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
        turns = [m for m in messages if m.get("role") != "system"]
        if self.provider in {"OpenAI", "LM Studio", "Local OpenAI-compatible"}:
            payload = {"model": self.model, "messages": messages}
            if tools: payload.update({"tools": tools, "tool_choice": "auto"})
            data = _request(self.base_url + "/chat/completions", api_key=self.api_key, provider=self.provider, payload=payload, timeout=self.timeout)
            try: return data["choices"][0]["message"]
            except (KeyError, IndexError, TypeError) as exc: raise ProviderError(f"{self.provider} returned an unexpected response") from exc
        if self.provider == "Ollama":
            payload = {"model": self.model, "messages": messages, "stream": False}
            if tools: payload.update({"tools": tools})
            data = _request(self.base_url + "/chat", api_key=self.api_key, provider=self.provider, payload=payload, timeout=self.timeout)
            try: return data["message"]
            except (KeyError, TypeError) as exc: raise ProviderError("Ollama returned an unexpected response") from exc
        if self.provider == "Anthropic":
            payload = {"model": self.model, "max_tokens": 4096, "messages": [
                {"role": m.get("role", "user"), "content": m.get("content", "")} for m in turns]}
            if system: payload["system"] = system
            data = _request(self.base_url + "/messages", api_key=self.api_key, provider=self.provider, payload=payload, timeout=self.timeout)
            content = "\n".join(x.get("text", "") for x in data.get("content", []) if isinstance(x, dict))
            return {"role": "assistant", "content": content}
        contents = []
        for m in turns:
            role = "model" if m.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": str(m.get("content", ""))}]})
        payload = {"contents": contents, "generationConfig": {"maxOutputTokens": 4096}}
        if system: payload["systemInstruction"] = {"parts": [{"text": system}]}
        url = self.base_url + "/models/" + urllib.parse.quote(self.model, safe="") + ":generateContent"
        data = _request(url, api_key=self.api_key, provider=self.provider, payload=payload, timeout=self.timeout)
        try:
            content = "\n".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"] if isinstance(p, dict))
            return {"role": "assistant", "content": content}
        except (KeyError, IndexError, TypeError) as exc: raise ProviderError("Gemini returned no text response") from exc

# Backwards-compatible name for older callers.
class OpenAICompatibleProvider(AIProvider):
    def __init__(self, model: str, api_key: str = "", base_url: str = "https://api.openai.com/v1", timeout: int = 45):
        super().__init__("OpenAI", model, api_key, base_url, timeout)

def from_environment() -> AIProvider | None:
    model = os.getenv("OPENAI_MODEL")
    key = os.getenv("OPENAI_API_KEY", "")
    if not model or not key: return None
    return AIProvider("OpenAI", model, key, os.getenv("OPENAI_BASE_URL", PROVIDERS["OpenAI"]["base_url"]))
