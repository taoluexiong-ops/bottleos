import base64
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, TypeVar

from pydantic import BaseModel

from app.core.config import Settings, get_settings

T = TypeVar("T", bound=BaseModel)
ModelTier = Literal["pro", "flash"]
ProviderName = Literal["gemini", "openai", "mock"]


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    latency_ms: int


class BaseLLMProvider(ABC):
    provider_name: str

    @abstractmethod
    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        tier: ModelTier = "flash",
        image_bytes: bytes | None = None,
        image_mime_type: str = "image/jpeg",
    ) -> tuple[T, LLMResponse]:
        raise NotImplementedError


class GeminiProvider(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        tier: ModelTier = "flash",
        image_bytes: bytes | None = None,
        image_mime_type: str = "image/jpeg",
    ) -> tuple[T, LLMResponse]:
        if not self._settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self._settings.gemini_api_key)
        model_name = (
            self._settings.gemini_model_pro
            if tier == "pro"
            else self._settings.gemini_model_flash
        )

        contents: list[object] = [user_prompt]
        if image_bytes:
            contents.append(
                types.Part.from_bytes(data=image_bytes, mime_type=image_mime_type)
            )

        start = time.perf_counter()
        response = await client.aio.models.generate_content(
            model=model_name,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=0.1,
            ),
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        raw_text = response.text or "{}"
        parsed = response_schema.model_validate_json(raw_text)
        return parsed, LLMResponse(
            text=raw_text,
            provider=self.provider_name,
            model=model_name,
            latency_ms=latency_ms,
        )


class OpenAIProvider(BaseLLMProvider):
    provider_name = "openai"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        tier: ModelTier = "flash",
        image_bytes: bytes | None = None,
        image_mime_type: str = "image/jpeg",
    ) -> tuple[T, LLMResponse]:
        if not self._settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")

        from openai import AsyncOpenAI

        client_kwargs: dict[str, object] = {"api_key": self._settings.openai_api_key}
        if self._settings.openai_base_url:
            client_kwargs["base_url"] = self._settings.openai_base_url
        client = AsyncOpenAI(**client_kwargs)  # type: ignore[arg-type]
        model_name = (
            self._settings.openai_model_pro
            if tier == "pro"
            else self._settings.openai_model_flash
        )

        user_content: list[dict[str, object]] = [{"type": "text", "text": user_prompt}]
        if image_bytes:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{image_mime_type};base64,{b64}"},
                }
            )

        start = time.perf_counter()
        completion = await client.beta.chat.completions.parse(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},  # type: ignore[arg-type]
            ],
            response_format=response_schema,
            temperature=0.1,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise RuntimeError("OpenAI structured output returned None")
        raw_text = parsed.model_dump_json()
        return parsed, LLMResponse(
            text=raw_text,
            provider=self.provider_name,
            model=model_name,
            latency_ms=latency_ms,
        )


class MockLLMProvider(BaseLLMProvider):
    """Offline deterministic provider for unit tests and CI."""

    provider_name = "mock"

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        tier: ModelTier = "flash",
        image_bytes: bytes | None = None,
        image_mime_type: str = "image/jpeg",
    ) -> tuple[T, LLMResponse]:
        # Build a minimal valid instance when schema provides defaults
        parsed = response_schema.model_validate({})
        raw_text = json.dumps(parsed.model_dump(), ensure_ascii=False)
        return parsed, LLMResponse(
            text=raw_text,
            provider=self.provider_name,
            model=f"mock-{tier}",
            latency_ms=1,
        )


class LLMGateway:
    """
    Unified Model Router (PRD 4.3):
    - Stage 1: BYOK Gemini / OpenAI switchable via env or X-LLM-Provider header.
    - Stage 2: Drop-in circuit-breaker & fallback routing.
    - Stage 3: Register fine-tuned BottleOS-Parser-FT / BottleOS-Cleaner-FT here.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._providers: dict[str, BaseLLMProvider] = {
            "gemini": GeminiProvider(self._settings),
            "openai": OpenAIProvider(self._settings),
            "mock": MockLLMProvider(),
        }

    def get_provider(self, override: str | None = None) -> BaseLLMProvider:
        name = (override or self._settings.llm_default_provider).lower()
        if name not in self._providers:
            raise ValueError(f"Unsupported LLM provider: {name}")
        return self._providers[name]

    def available_providers(self) -> dict[str, bool]:
        return {
            "gemini": bool(self._settings.gemini_api_key),
            "openai": bool(self._settings.openai_api_key),
            "mock": True,
        }
