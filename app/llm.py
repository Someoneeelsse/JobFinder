"""Language-model backends used for profile extraction and job scoring."""
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import settings

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """A request failed for this item (bad output, timeout). Other items may still work."""


class LLMUnavailable(LLMError):
    """The backend can't be used at all right now (not running, model missing)."""


class LLMBackend(Protocol):
    name: str

    def structured(self, system: str, user: str, schema: type[T]) -> T: ...

    def check(self) -> str | None:
        """None when ready, otherwise a short explanation of what's wrong."""
        ...


class OllamaBackend:
    def __init__(self, model: str | None = None, url: str | None = None,
                 client: httpx.Client | None = None, think: bool = False, num_ctx: int | None = None):
        self.model = model or settings.ollama_model
        self.url = (url or settings.ollama_url).rstrip("/")
        self.think = think
        self.num_ctx = num_ctx or settings.ollama_num_ctx
        self.name = f"ollama:{self.model}" + (" (thinking)" if think else "")
        self._client = client or httpx.Client(timeout=settings.ollama_timeout_seconds)

    def request_body(self, system: str, user: str, schema: type[BaseModel]) -> dict:
        return {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "think": self.think,
            "format": schema.model_json_schema(),
            "options": {"num_ctx": self.num_ctx, "temperature": 0},
            "keep_alive": settings.ollama_keep_alive,
        }

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        body = self.request_body(system, user, schema)
        last_error = None
        for _attempt in range(2):
            content = self._chat(body)
            try:
                return schema.model_validate_json(content)
            except ValidationError as exc:
                last_error = exc
        raise LLMError(f"{self.name} returned output that doesn't match the expected format: "
                       f"{str(last_error).splitlines()[0]}")

    def _chat(self, body: dict) -> str:
        try:
            response = self._client.post(f"{self.url}/api/chat", json=body)
        except httpx.ConnectError as exc:
            raise LLMUnavailable(f"Ollama isn't running at {self.url}. Start the Ollama app "
                                 f"(or run `ollama serve`).") from exc
        except httpx.TimeoutException as exc:
            raise LLMError(f"{self.name} took longer than {settings.ollama_timeout_seconds:.0f} s") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Request to Ollama failed: {exc}") from exc

        if response.status_code == 404:
            raise LLMUnavailable(f"Model '{self.model}' isn't installed. Run `ollama pull {self.model}`.")
        if response.status_code >= 400:
            raise LLMError(f"Ollama returned HTTP {response.status_code}: {_error_text(response)}")
        try:
            return response.json()["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError("Ollama returned an unexpected response") from exc

    def check(self) -> str | None:
        try:
            response = self._client.get(f"{self.url}/api/tags", timeout=5)
            response.raise_for_status()
            installed = {m.get("name") for m in response.json().get("models", [])}
        except httpx.ConnectError:
            return f"Ollama isn't running at {self.url}. Start the Ollama app (or run `ollama serve`)."
        except (httpx.HTTPError, ValueError) as exc:
            return f"Couldn't reach Ollama: {exc}"
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        if wanted not in installed:
            return f"Model '{self.model}' isn't installed. Run `ollama pull {self.model}`."
        return None


def _error_text(response: httpx.Response) -> str:
    try:
        return str(response.json().get("error") or response.text)[:200]
    except ValueError:
        return response.text[:200]


_override: LLMBackend | None = None


def get_backend() -> LLMBackend:
    if _override is not None:
        return _override
    provider = settings.llm_provider.lower()
    if provider == "ollama":
        return OllamaBackend()
    raise LLMUnavailable(f"Unknown LLM_PROVIDER '{settings.llm_provider}' (supported: ollama)")


def get_review_backend() -> LLMBackend:
    """The model for the AI review: REVIEW_MODEL / REVIEW_URL when set, else the usual one."""
    if _override is not None:
        return _override
    if settings.review_model or settings.review_url:
        return OllamaBackend(model=settings.review_model or None, url=settings.review_url or None)
    return get_backend()


def set_backend(backend: LLMBackend | None) -> None:
    """Use this backend instead of the configured one (tests); None restores the default."""
    global _override
    _override = backend
