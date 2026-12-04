"""
One connection to a language model, for three kinds of service (Phase 4):

- OpenRouter (cloud, key: OPENROUTER_API_KEY)
- OpenAI (cloud, key: OPENAI_API_KEY)
- Ollama (runs on this computer, nothing leaves it; https://ollama.com)

All three speak the same "chat completions" format, so one client serves them. Which one is
used is set with PDFACCESSGURU_AI (openrouter, openai, ollama, none or auto). With "auto" (the
default) a configured key is used, otherwise a running Ollama, otherwise no AI.
PDFACCESSGURU_PRIVACY=local allows only Ollama, so no document content is ever sent away.

Without an AI every task falls back to simple rules (see LLM/fallback.py) and the report says so.

1.1.8: an online API key that is wrong, revoked or out of credit no longer falls back silently. check_key() asks
the service for free whether it accepts the key (when it is saved, and at the start of every run), and a request
that fails because of the key or the credit stops the online AI for the rest of the run (problem()). The app and
the report then say what happened and what to do. The key itself is never printed, logged or put in a message.
"""

from __future__ import annotations

import base64
import os
from collections import Counter
from dataclasses import dataclass, field

import requests

from pdfaccessguru.exceptions.llm_exceptions.open_router_connection_failed_exception import (
    OpenRouterConnectionFailedException,
)
from pdfaccessguru.utils.environment_variables import load_environment_variables

PROVIDERS = ("openrouter", "openai", "ollama")
_CLOUD_URLS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
}
_DEFAULT_MODELS = {
    "openrouter": ("openai/gpt-6-luna", "openai/gpt-6-luna"),
    "openai": ("gpt-6-luna", "gpt-6-luna"),
}
# Ollama models that can read pictures, best first; text tasks use the first installed model.
_OLLAMA_VISION = ("gemma4", "gemma3", "qwen2.5vl", "llama3.2-vision", "llava", "minicpm-v")
_OLLAMA_TEXT = ("gemma4", "gemma3", "qwen2.5", "llama3", "mistral")
# Settings a model refused with "not supported" (some newer models only take their own); asked again without.
_REFUSED: dict[str, set[str]] = {}


class LLMNotConfigured(OpenRouterConnectionFailedException):
    """No language model is set up (or none that can do this task). Use the fallback."""


class AIStopped(OpenRouterConnectionFailedException):
    """The online AI cannot be used any more in this run (see problem()). Use the fallback."""


# --- checking an online API key (1.1.8) -----------------------------------------------------------------------------

SERVICE_NAMES = {"openrouter": "OpenRouter", "openai": "OpenAI"}
PROBLEMS = ("key_rejected", "no_credit", "unreachable")


@dataclass(frozen=True)
class KeyCheck:
    """What an online AI service says about an API key: state is "ok", one of PROBLEMS, or "unknown"."""
    state: str
    service: str = ""

    @property
    def ok(self) -> bool:
        return self.state not in PROBLEMS


def provider_for_key(key: str) -> str:
    """OpenRouter keys start with "sk-or-"; any other key is taken as an OpenAI key (as save_api_key does)."""
    return "openrouter" if key.strip().startswith("sk-or-") else "openai"


_CHECKED: dict = {}                      # (provider, fingerprint of the key, model) -> (time, KeyCheck): 60 s


def check_key(provider: str, key: str, model: str = "") -> KeyCheck:
    """The answer of _check_key, kept for a minute: saving the key, the start page and the run each ask once."""
    import hashlib
    import time

    fingerprint = (provider, hashlib.sha256(key.encode("utf-8", "replace")).hexdigest(), model)
    kept = _CHECKED.get(fingerprint)
    if kept is not None and time.monotonic() - kept[0] < 60:
        return kept[1]
    result = _check_key(provider, key, model)
    if result.state in ("ok", "key_rejected", "no_credit"):
        _CHECKED[fingerprint] = (time.monotonic(), result)
    return result


def _check_key(provider: str, key: str, model: str = "") -> KeyCheck:
    """
    Ask the service whether it accepts the key, without using any credit: OpenRouter tells what is left of the key's
    limit and of the account's credit (GET /key, /credits); OpenAI only whether the key is valid (GET /models) -
    whether credit is left shows at the first real request. "unreachable" if the service does not answer.
    """
    service = SERVICE_NAMES.get(provider, provider)
    if not key:
        return KeyCheck("key_rejected", service)
    headers = {"Authorization": f"Bearer {key}"}
    try:
        if provider == "openrouter":
            answer = requests.get("https://openrouter.ai/api/v1/key", headers=headers, timeout=(5, 15))
            if answer.status_code == 404:                       # the older address of the same information
                answer = requests.get("https://openrouter.ai/api/v1/auth/key", headers=headers, timeout=(5, 15))
            state = _state_of(answer)
            if state != "ok":
                return KeyCheck(state, service)
            data = _json(answer).get("data") or {}
            remaining = data.get("limit_remaining")
            if isinstance(remaining, (int, float)) and remaining <= 0:
                return KeyCheck("no_credit", service)           # the key's own spending limit is reached
            if not model.endswith(":free"):
                credits = requests.get("https://openrouter.ai/api/v1/credits", headers=headers, timeout=(5, 15))
                info = (_json(credits).get("data") or {}) if credits.status_code == 200 else {}
                total, used = info.get("total_credits"), info.get("total_usage")
                if isinstance(total, (int, float)) and isinstance(used, (int, float)) and total - used <= 0:
                    return KeyCheck("no_credit", service)
            return KeyCheck("ok", service)
        answer = requests.get("https://api.openai.com/v1/models", headers=headers, timeout=(5, 15))
        state = _state_of(answer)
        return KeyCheck(state if state in PROBLEMS else "ok", service)
    except (requests.ConnectionError, requests.Timeout):
        return KeyCheck("unreachable", service)
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return KeyCheck("unknown", service)


def _json(answer) -> dict:
    try:
        data = answer.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _state_of(answer) -> str:
    """What an answer of an online AI service says about the key and the credit (only the status and its message)."""
    status = answer.status_code
    if status < 400:
        return "ok"
    message = (getattr(answer, "text", "") or "")[:2000].lower()
    if status == 401:
        return "key_rejected"
    if status == 402 or (status in (403, 429) and any(word in message for word in
                                                       ("insufficient_quota", "credit", "quota", "key limit",
                                                        "limit exceeded", "billing"))):
        return "no_credit"
    if status == 403:
        return "key_rejected"
    return "unknown"


_problem: KeyCheck | None = None        # why the online AI stopped in this run, or None
_failures_in_a_row = 0                   # requests that could not reach the online service, one after the other


def problem() -> KeyCheck | None:
    """Why the online AI cannot be used any more in this run (key rejected, credit used up, unreachable), or None."""
    return _problem


def set_problem(check: KeyCheck | None) -> None:
    global _problem, _failures_in_a_row
    _problem, _failures_in_a_row = check, 0


@dataclass(frozen=True)
class LLMSettings:
    provider: str               # one of PROVIDERS, or "none"
    url: str = ""
    api_key: str = field(default="", repr=False)   # never shown in logs or messages
    text_model: str = ""
    vision_model: str = ""      # "" if the service has no model that reads pictures
    reason: str = ""            # why no AI is used (plain language)

    @property
    def available(self) -> bool:
        return self.provider in PROVIDERS

    @property
    def local(self) -> bool:
        return self.provider == "ollama"

    def describe(self, language: str = "en") -> str:
        """Plain-language description for reports, the doctor command and the app (English or German)."""
        german = language == "de"
        if not self.available:
            return f"kein KI-Modell ({_reason_de(self.reason)})" if german else f"no AI model ({self.reason})"
        name = {"openrouter": "OpenRouter", "openai": "OpenAI", "ollama": "Ollama"}[self.provider]
        if german:
            return f"{name} {'auf diesem Computer' if self.local else 'in der Cloud'}, Modell {self.text_model}"
        return f"{name} {'on this computer' if self.local else 'in the cloud'}, model {self.text_model}"


_REASONS_DE = {
    "Ollama is not running or has no model installed": "Ollama läuft nicht oder hat kein Modell installiert",
    "AI is switched off": "KI ist ausgeschaltet",
    "no AI key is set and Ollama is not running": "kein KI-Schlüssel eingerichtet und Ollama läuft nicht",
    "no OpenRouter key is set": "kein OpenRouter-Schlüssel eingerichtet",
    "no OpenAI key is set": "kein OpenAI-Schlüssel eingerichtet",
}


def _reason_de(reason: str) -> str:
    if reason in _REASONS_DE:
        return _REASONS_DE[reason]
    if reason.startswith("privacy mode 'local' does not allow "):
        return f"der Datenschutzmodus „lokal“ erlaubt {reason.rsplit(' ', 1)[-1]} nicht"
    return reason


def _ollama_url() -> str:
    return os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


def _ollama_models(url: str) -> list[str]:
    try:
        response = requests.get(f"{url}/api/tags", timeout=1.5)
        response.raise_for_status()
        return [model["name"] for model in response.json().get("models", [])]
    except (requests.RequestException, ValueError, KeyError):
        return []


def _pick(installed: list[str], preferred: tuple[str, ...]) -> str:
    for family in preferred:
        for name in installed:
            if name.split(":")[0] == family:
                return name
    return ""


def _ollama_settings() -> LLMSettings:
    url = _ollama_url()
    installed = _ollama_models(url)
    if not installed:
        return LLMSettings("none", reason="Ollama is not running or has no model installed")
    vision = os.environ.get("PDFACCESSGURU_VISION_MODEL") or _pick(installed, _OLLAMA_VISION)
    text = os.environ.get("PDFACCESSGURU_TEXT_MODEL") or _pick(installed, _OLLAMA_TEXT) or installed[0]
    return LLMSettings("ollama", f"{url}/v1/chat/completions", "ollama", text, vision)


def _cloud_settings(provider: str) -> LLMSettings:
    key = os.environ.get("OPENROUTER_API_KEY" if provider == "openrouter" else "OPENAI_API_KEY", "")
    if not key:
        return LLMSettings("none", reason=f"no {'OpenRouter' if provider == 'openrouter' else 'OpenAI'} key is set")
    text, vision = _DEFAULT_MODELS[provider]
    if provider == "openrouter":                       # the names used before Phase 4 still work
        text = os.environ.get("DEFAULT_MODEL", text)
        vision = os.environ.get("DEFAULT_IMAGE_MODEL", vision)
    text = os.environ.get("PDFACCESSGURU_TEXT_MODEL", text)
    vision = os.environ.get("PDFACCESSGURU_VISION_MODEL", vision)
    return LLMSettings(provider, _CLOUD_URLS[provider], key, text, vision)


def local_models() -> list[str]:
    """The Ollama models on this computer that can write texts, the ones that also read pictures first. For the app."""
    installed = [name for name in _ollama_models(_ollama_url()) if "embed" not in name.split(":")[0]]
    rank = {family: number for number, family in enumerate(_OLLAMA_VISION)}
    return sorted(installed, key=lambda name: (rank.get(name.split(":")[0], len(rank)), installed.index(name)))


_CAPABILITIES: dict[str, frozenset | None] = {}


def model_reads_pictures(name: str) -> bool | None:
    """
    Whether an Ollama model on this computer can read pictures, as Ollama itself says (1.1.7, for the model menu):
    True or False, or None if Ollama does not say (older versions) and the model is not a known picture model.
    """
    if name not in _CAPABILITIES:
        try:
            response = requests.post(f"{_ollama_url()}/api/show", json={"model": name}, timeout=1.5)
            response.raise_for_status()
            capabilities = response.json().get("capabilities")
            _CAPABILITIES[name] = frozenset(capabilities) if isinstance(capabilities, list) else None
        except (requests.RequestException, ValueError, AttributeError):
            _CAPABILITIES.pop(name, None)                 # asked again next time
            return True if name.split(":")[0] in _OLLAMA_VISION else None
    capabilities = _CAPABILITIES[name]
    if capabilities is None:
        return True if name.split(":")[0] in _OLLAMA_VISION else None
    return "vision" in capabilities


def local_model() -> str:
    """The Ollama model this computer would use (pictures first), or "" if Ollama has none. For the app."""
    installed = _ollama_models(_ollama_url())
    return _pick(installed, _OLLAMA_VISION) or _pick(installed, _OLLAMA_TEXT) or (installed[0] if installed else "")


def online_key_service() -> str:
    """The online AI service a key is set up for ("OpenRouter", "OpenAI"), or "". Never returns the key."""
    load_environment_variables()
    if os.environ.get("OPENROUTER_API_KEY"):
        return "OpenRouter"
    return "OpenAI" if os.environ.get("OPENAI_API_KEY") else ""


_settings: LLMSettings | None = None
usage: Counter = Counter()          # requests per kind ("text", "picture") in this run


def settings(refresh: bool = False) -> LLMSettings:
    """The language model to use, from PDFACCESSGURU_AI, PDFACCESSGURU_PRIVACY and the keys."""
    global _settings
    if _settings is not None and not refresh:
        return _settings
    load_environment_variables()
    choice = os.environ.get("PDFACCESSGURU_AI", "auto").strip().lower() or "auto"
    local_only = os.environ.get("PDFACCESSGURU_PRIVACY", "").strip().lower() == "local"
    if choice == "none":
        result = LLMSettings("none", reason="AI is switched off")
    elif local_only and choice not in ("auto", "ollama"):
        result = LLMSettings("none", reason=f"privacy mode 'local' does not allow {choice}")
    elif choice == "ollama" or (local_only and choice == "auto"):
        result = _ollama_settings()
    elif choice in ("openrouter", "openai"):
        result = _cloud_settings(choice)
    else:                                               # auto: a key, else a running Ollama
        result = next((s for s in (_cloud_settings("openrouter"), _cloud_settings("openai")) if s.available), None) \
            or _ollama_settings()
        if not result.available:
            result = LLMSettings("none", reason="no AI key is set and Ollama is not running")
    _settings = result
    return result


def _post_within(deadline: float, url: str, **kwargs):
    """
    requests.post with a limit for the WHOLE answer. requests' own timeout only limits the wait between two pieces
    of data, and some services send a keep-alive line every few seconds while the model is busy, so a stuck request
    could wait for hours (seen in the 1.0.3 evaluation: one request waited more than an hour). After the deadline
    the request counts as failed: the fix falls back to its rules, like after any other connection error.
    """
    import threading

    result: dict = {}

    def work() -> None:
        try:
            result["response"] = requests.post(url, **kwargs)
        except BaseException as error:        # handed to the caller below
            result["error"] = error

    worker = threading.Thread(target=work, daemon=True, name="pdfaccessguru-ai-request")
    worker.start()
    worker.join(deadline)
    if worker.is_alive():
        raise requests.Timeout(f"no complete answer within {deadline:.0f} seconds")
    if "error" in result:
        raise result["error"]
    return result["response"]


class LLMClient:
    """
    Sends prompts to the configured model. Both methods return the answer text and raise
    LLMNotConfigured if no (suitable) model is set up, or OpenRouterConnectionFailedException
    if the request fails. (The class keeps the name OpenRouterBaseProvider as an alias.)
    """

    def __init__(self, config: LLMSettings | None = None):
        self.config = config or settings()

    def _post(self, model: str, messages: list, json_mode: bool, kind: str) -> str:
        global _problem, _failures_in_a_row
        if not self.config.available:
            raise LLMNotConfigured(self.config.reason)
        online = not self.config.local
        if online and _problem is not None:
            raise AIStopped(_problem.state)                 # no more requests in this run (1.1.8)
        optional = {"temperature": 0.2}
        if self.config.local:            # thinking makes local models ~8x slower (Gemma 4 E4B: 4 s vs 33 s a picture)
            optional["reasoning_effort"] = "none"
        payload = {"model": model, "messages": messages}
        payload.update({name: value for name, value in optional.items() if name not in _REFUSED.get(model, ())})
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json"}
        timeout = (5, 600) if self.config.local else (15, 180)    # local models run on the processor
        deadline = 900 if self.config.local else 240             # whole answer (1.1: see _post_within)
        try:
            response = _post_within(deadline, self.config.url, headers=headers, json=payload, timeout=timeout)
            refused = [name for name in optional if name in payload and name in response.text] \
                if response.status_code == 400 else []
            if refused:                                             # ask again with the model's own settings
                _REFUSED.setdefault(model, set()).update(refused)
                for name in refused:
                    del payload[name]
                response = _post_within(deadline, self.config.url, headers=headers, json=payload, timeout=timeout)
            if online:
                _failures_in_a_row = 0
                state = _state_of(response)
                if state in ("key_rejected", "no_credit"):          # every further request would fail the same way
                    _problem = KeyCheck(state, SERVICE_NAMES.get(self.config.provider, self.config.provider))
                    raise AIStopped(state)
            response.raise_for_status()
            usage[kind] += 1
            return response.json()["choices"][0]["message"]["content"] or ""
        except (requests.ConnectionError, requests.Timeout) as error:
            if online:
                _failures_in_a_row += 1
                if _failures_in_a_row >= 3 and _problem is None:   # the service cannot be reached: stop waiting
                    _problem = KeyCheck("unreachable", SERVICE_NAMES.get(self.config.provider, self.config.provider))
            raise OpenRouterConnectionFailedException(str(error)) from error
        except (requests.RequestException, ValueError, KeyError, IndexError) as error:
            raise OpenRouterConnectionFailedException(str(error)) from error

    def send_message(self, system_prompt: str, user_prompt: str, json_mode: bool = False) -> str:
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
        return self._post(self.config.text_model, messages, json_mode, "text")

    def send_message_with_image(self, system_prompt: str, user_prompt: str, image_path, json_mode: bool = False) -> str:
        if self.config.available and not self.config.vision_model:
            raise LLMNotConfigured("the AI model cannot read pictures")
        data_url = "data:image/png;base64," + base64.b64encode(image_path.image_data).decode("ascii")
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": [{"type": "text", "text": user_prompt},
                                         {"type": "image_url", "image_url": {"url": data_url}}]},
        ]
        return self._post(self.config.vision_model, messages, json_mode, "picture")
