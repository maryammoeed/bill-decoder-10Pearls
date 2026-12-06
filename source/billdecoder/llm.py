"""One small, provider-agnostic interface for a vision model with tool calling.

Every model call in the project goes through `LLM.run_tools()`:
  * the model gets a system prompt, text, and zero or more images;
  * it may call helper tools (e.g. `calculate`) as often as it needs;
  * it must finish by calling the `final_tool`, whose JSON arguments are the
    result. Forcing a tool call gives structured output on every provider.

Supported: Anthropic natively; OpenAI, Azure OpenAI and Google Gemini through the
OpenAI-compatible Chat Completions API. Only the challenge's allowed models are
accepted (see config.ALLOWED_MODELS).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

from .config import Settings
from .imaging import ImagePart
from .trajectory import log_call


class LLMError(RuntimeError):
    """A model/API problem, phrased so it can be shown to a user."""


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    handler: Callable[[dict], str] | None = None  # None = the final, result-carrying tool


class LLM:
    def __init__(self, settings: Settings):
        self.s = settings
        if settings.provider == "anthropic":
            import anthropic

            self._client = anthropic.Anthropic(
                api_key=settings.api_key, timeout=settings.request_timeout, max_retries=3
            )
        else:
            import openai

            if settings.provider == "azure":
                self._client = openai.AzureOpenAI(
                    api_key=settings.api_key, azure_endpoint=settings.base_url,
                    api_version=settings.azure_api_version,
                    timeout=settings.request_timeout, max_retries=3,
                )
            else:
                # Free tiers (e.g. Gemini) rate-limit per minute; the SDK backs off and retries on 429.
                self._client = openai.OpenAI(
                    api_key=settings.api_key, base_url=settings.base_url,
                    timeout=settings.request_timeout, max_retries=8 if settings.provider == "gemini" else 3,
                )

    # ------------------------------------------------------------------ public
    def run_tools(
        self,
        *,
        system: str,
        text: str,
        images: list[ImagePart] | None,
        tools: list[ToolSpec],
        final_tool: str,
        purpose: str,
        max_turns: int = 12,
        max_tokens: int = 8000,
    ) -> dict:
        started = time.time()
        try:
            if self.s.provider == "anthropic":
                result, transcript = self._run_anthropic(system, text, images or [], tools, final_tool, max_turns, max_tokens)
            else:
                result, transcript = self._run_openai(system, text, images or [], tools, final_tool, max_turns, max_tokens)
        except LLMError as exc:
            log_call(self.s.log_dir, {"purpose": purpose, "model": self.s.label, "system": system,
                                      "user_text": text, "error": str(exc)})
            raise
        except Exception as exc:  # SDK errors -> readable message
            msg = _friendly_error(exc)
            log_call(self.s.log_dir, {"purpose": purpose, "model": self.s.label, "system": system,
                                      "user_text": text, "error": msg})
            raise LLMError(msg) from exc
        log_call(self.s.log_dir, {
            "purpose": purpose, "model": self.s.label, "seconds": round(time.time() - started, 1),
            "system": system, "user_text": text,
            "images": [p.label + " sha:" + p.sha for p in images or []],
            "transcript": transcript, "result": result,
        })
        return result

    # ------------------------------------------------------------------ anthropic
    def _run_anthropic(self, system, text, images, tools, final_tool, max_turns, max_tokens):
        content: list[dict] = []
        for i, part in enumerate(images, 1):
            content.append({"type": "text", "text": f"Image {i}: {part.label}"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": part.media_type, "data": part.data_b64}})
        content.append({"type": "text", "text": text})
        messages: list[dict] = [{"role": "user", "content": content}]
        api_tools = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        handlers = {t.name: t.handler for t in tools}
        only_final = len(tools) == 1
        tool_choice = {"type": "tool", "name": final_tool} if only_final else {"type": "any"}
        transcript: list[dict] = []

        for _ in range(max_turns):
            resp = self._client.messages.create(
                model=self.s.model, max_tokens=max_tokens, system=system,
                messages=messages, tools=api_tools, tool_choice=tool_choice,
            )
            blocks = [b.model_dump() for b in resp.content]
            transcript.append({"assistant": blocks, "stop_reason": resp.stop_reason})
            if resp.stop_reason == "max_tokens":
                raise LLMError("The model ran out of output tokens before finishing. Try again or use a larger model.")
            calls = [b for b in blocks if b.get("type") == "tool_use"]
            for c in calls:
                if c["name"] == final_tool:
                    return c["input"], transcript
            if not calls:
                messages += [{"role": "assistant", "content": resp.content},
                             {"role": "user", "content": f"Please finish by calling the {final_tool} tool."}]
                continue
            results = []
            for c in calls:
                out = _run_handler(handlers.get(c["name"]), c["input"])
                transcript.append({"tool": c["name"], "input": c["input"], "output": out})
                results.append({"type": "tool_result", "tool_use_id": c["id"], "content": out})
            messages += [{"role": "assistant", "content": resp.content}, {"role": "user", "content": results}]
        raise LLMError(f"The model did not finish within {max_turns} steps.")

    # ------------------------------------------------------------------ openai-compatible
    def _run_openai(self, system, text, images, tools, final_tool, max_turns, max_tokens):
        content: list[dict] = []
        for i, part in enumerate(images, 1):
            content.append({"type": "text", "text": f"Image {i}: {part.label}"})
            content.append({"type": "image_url", "image_url": {
                "url": f"data:{part.media_type};base64,{part.data_b64}", "detail": "high"}})
        content.append({"type": "text", "text": text})
        messages: list[dict] = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        api_tools = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                       "parameters": t.parameters}} for t in tools]
        handlers = {t.name: t.handler for t in tools}
        only_final = len(tools) == 1
        tool_choice: Any = {"type": "function", "function": {"name": final_tool}} if only_final else "required"
        token_arg = "max_completion_tokens" if self.s.provider in {"openai", "azure"} else "max_tokens"
        transcript: list[dict] = []

        for _ in range(max_turns):
            kwargs = {"model": self.s.model, "messages": messages, "tools": api_tools,
                      "tool_choice": tool_choice, token_arg: max_tokens}
            try:
                resp = self._client.chat.completions.create(**kwargs)
            except Exception as exc:  # some compatible endpoints (e.g. Gemini) reject forced tool_choice
                bad_request = getattr(exc, "status_code", None) == 400 or "tool_choice" in str(exc).lower()
                if bad_request and tool_choice != "auto":
                    tool_choice = "auto"
                    continue
                raise
            msg = resp.choices[0].message
            calls = msg.tool_calls or []
            transcript.append({"assistant": msg.content,
                               "tool_calls": [{"name": c.function.name, "arguments": c.function.arguments} for c in calls],
                               "finish_reason": resp.choices[0].finish_reason})
            if resp.choices[0].finish_reason == "length":
                raise LLMError("The model ran out of output tokens before finishing. Try again or use a larger model.")
            for c in calls:
                if c.function.name == final_tool:
                    return _loads(c.function.arguments), transcript
            if not calls:
                parsed = _json_from_text(msg.content or "")
                if parsed is not None:
                    return parsed, transcript
                messages += [{"role": "assistant", "content": msg.content or ""},
                             {"role": "user", "content": f"Please finish by calling the {final_tool} tool."}]
                continue
            messages.append({"role": "assistant", "content": msg.content or "", "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in calls]})
            for c in calls:
                out = _run_handler(handlers.get(c.function.name), _loads(c.function.arguments))
                transcript.append({"tool": c.function.name, "input": c.function.arguments, "output": out})
                messages.append({"role": "tool", "tool_call_id": c.id, "content": out})
        raise LLMError(f"The model did not finish within {max_turns} steps.")


# ---------------------------------------------------------------------- helpers
def _run_handler(handler, args) -> str:
    if handler is None:
        return "Unknown tool."
    try:
        return handler(args or {})
    except Exception as exc:  # tool errors go back to the model, not to the user
        return f"Error: {exc}"


def _loads(s: str) -> dict:
    try:
        return json.loads(s or "{}")
    except json.JSONDecodeError:
        parsed = _json_from_text(s or "")
        if parsed is None:
            raise LLMError("The model returned malformed JSON.")
        return parsed


def _json_from_text(text: str) -> dict | None:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        obj = json.loads(text[start:end + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _friendly_error(exc: Exception) -> str:
    name = type(exc).__name__
    text = str(exc)
    # Include the provider's own explanation when the SDK message lacks it.
    resp = getattr(exc, "response", None)
    try:
        body = resp.text if resp is not None else ""
    except Exception:
        body = ""
    if body and body[:200] not in text:
        text = f"{text} - {body}"
    if "Authentication" in name or "401" in text or "invalid x-api-key" in text.lower():
        return "The API key was rejected. Check API_KEY and MODEL_PROVIDER in source/.env."
    if "PermissionDenied" in name or "403" in text:
        return "The API key does not have access to this model. Check MODEL_NAME or your account."
    if "NotFound" in name or "404" in text:
        return "Model not found. Check MODEL_NAME (and BASE_URL for compatible providers)."
    if "RateLimit" in name or "429" in text:
        return "Rate limit or quota reached at the model provider. Wait a minute or lower MAX_WORKERS."
    if "Timeout" in name:
        return "The model request timed out. Try again, or raise REQUEST_TIMEOUT."
    if "Connection" in name:
        return "Could not reach the model provider. Check your internet connection or BASE_URL."
    return f"Model error ({name}): {text[:700]}"