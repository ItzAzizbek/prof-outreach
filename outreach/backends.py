"""The models the app can use, and two ways to reach them: the Claude API, or OpenRouter.

Both backends expose the same two calls, so the prompts in ai.py don't care which is used:
  research(system, prompt) -> final text, after searching the web
  structured(system, prompt, schema) -> a validated pydantic object
"""

import json
import urllib.request
from urllib.error import HTTPError, URLError

import anthropic
from pydantic import BaseModel, ValidationError

MAX_TOKENS = 16000
EFFORT = "medium"
WEB_TOOL_USES = 8


class AIError(RuntimeError):
    pass


class CredentialsError(AIError):
    """No usable API key. Retrying won't help until Settings change."""


CLAUDE_OPUS = "claude-opus-5.5"
GLM_FLASH = "glm-5.3-flash"

# OpenRouter model ids. Claude models search with Claude's own web search ('native');
# others have none, so OpenRouter searches for them with Exa.
OPENROUTER_MODELS = {
    CLAUDE_OPUS: {"id": "anthropic/claude-opus-5.5", "search_engine": "native"},
    GLM_FLASH: {"id": "z-ai/glm-5.3-flash", "search_engine": "exa"},
}


def make_backend(values: dict):
    """Pick the backend for the chosen model.

    GLM only exists on OpenRouter. For Claude, a Claude API key wins and OpenRouter
    is used when it's the only key set.
    """
    model = values["ai_model"]
    if model not in OPENROUTER_MODELS:
        raise CredentialsError(f"Unknown model “{model}”. Pick one in Settings.")
    if model != CLAUDE_OPUS:
        if not values["openrouter_api_key"]:
            raise CredentialsError("GLM 5.3 Flash needs an OpenRouter API key. Add one in Settings.")
        return OpenRouterBackend(values["openrouter_api_key"], model)
    if values["openrouter_api_key"] and not values["anthropic_api_key"]:
        return OpenRouterBackend(values["openrouter_api_key"], model)
    return AnthropicBackend(values["anthropic_api_key"])


# Claude API -------------------------------------------------------------------

class AnthropicBackend:
    MODEL = "claude-opus-5-5"
    FALLBACK_BETA = "server-side-fallback-2026-07-01"
    MAX_RESUMES = 5
    WEB_TOOLS = [
        {"type": "web_search_20260318", "name": "web_search", "max_uses": WEB_TOOL_USES},
        {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": WEB_TOOL_USES},
    ]

    def __init__(self, api_key: str):
        # With no key, the SDK falls back to ANTHROPIC_API_KEY or an `ant auth login` profile.
        self._client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def research(self, system: str, prompt: str) -> str:
        messages = [{"role": "user", "content": prompt}]
        container_id = None
        for _ in range(self.MAX_RESUMES + 1):
            extra = {"container": container_id} if container_id else {}
            response = self._call(
                self._client.beta.messages.create,
                system=system, messages=messages, tools=self.WEB_TOOLS, **extra,
            )
            if getattr(response, "container", None):
                container_id = response.container.id
            if response.stop_reason != "pause_turn":
                _raise_on_refusal(response.stop_reason)
                return _text_after_last_tool(response.content)
            messages = messages + [{"role": "assistant", "content": response.content}]
        raise AIError("The web check kept pausing and never finished")

    def structured(self, system: str, prompt: str, schema: type[BaseModel]) -> BaseModel:
        response = self._call(
            self._client.beta.messages.parse,
            system=system, messages=[{"role": "user", "content": prompt}], output_format=schema,
        )
        _raise_on_refusal(response.stop_reason)
        if response.parsed_output is None:
            raise AIError(f"Claude stopped early ({response.stop_reason}) without a usable answer")
        return response.parsed_output

    def _call(self, request, **params):
        try:
            return request(
                model=self.MODEL,
                max_tokens=MAX_TOKENS,
                betas=[self.FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": EFFORT},
                **params,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise CredentialsError("Claude rejected the API key. Check Settings.") from error
        except TypeError as error:
            if "authentication" not in str(error):
                raise
            raise CredentialsError("No Claude or OpenRouter API key is set. Add one in Settings.") from error
        except anthropic.APIError as error:
            raise AIError(f"Claude API error: {error}") from error


def _text_after_last_tool(content) -> str:
    """Cited answers arrive split over several text blocks after the last tool call."""
    texts = []
    for block in content:
        if block.type == "text":
            texts.append(block.text)
        elif block.type not in ("thinking", "fallback"):
            texts = []
    if not texts:
        raise AIError("The web check returned no answer")
    return "".join(texts)


def _raise_on_refusal(stop_reason: str) -> None:
    if stop_reason in ("refusal", "content_filter"):
        raise AIError("Claude declined this request")


# OpenRouter -------------------------------------------------------------------

class OpenRouterBackend:
    URL = "https://openrouter.ai/api/v1/chat/completions"
    TIMEOUT_SECONDS = 600  # a web check can take several minutes

    def __init__(self, api_key: str, model: str):
        self._api_key = api_key
        self._model = OPENROUTER_MODELS[model]

    def research(self, system: str, prompt: str) -> str:
        plugin = {"id": "web", "engine": self._model["search_engine"], "max_results": WEB_TOOL_USES}
        return self._complete(self._body(system, prompt, plugins=[plugin]))

    def structured(self, system: str, prompt: str, schema: type[BaseModel]) -> BaseModel:
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": schema.__name__, "strict": True, "schema": strict_schema(schema)},
        }
        text = self._complete(self._body(system, prompt, response_format=response_format))
        try:
            return schema.model_validate_json(text)
        except ValidationError as error:
            raise AIError(f"OpenRouter returned JSON in the wrong shape: {error}") from error

    def _body(self, system: str, prompt: str, **extra) -> dict:
        return {
            "model": self._model["id"],
            "max_tokens": MAX_TOKENS,
            "reasoning": {"effort": EFFORT},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            **extra,
        }

    def _complete(self, body: dict) -> str:
        data = self._post(body)
        if data.get("error"):
            raise AIError(f"OpenRouter error: {data['error'].get('message', data['error'])}")
        choice = data["choices"][0]
        _raise_on_refusal(choice.get("finish_reason"))
        text = choice["message"].get("content") or ""
        if not text.strip():
            raise AIError(f"OpenRouter returned no answer ({choice.get('finish_reason')})")
        return text

    def _post(self, body: dict) -> dict:
        request = urllib.request.Request(
            self.URL,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "X-Title": "Professor outreach",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.TIMEOUT_SECONDS) as response:
                return json.load(response)
        except HTTPError as error:
            raise _openrouter_error(error) from error
        except (URLError, TimeoutError) as error:
            raise AIError(f"Could not reach OpenRouter: {getattr(error, 'reason', error)}") from error


def _openrouter_error(error: HTTPError) -> AIError:
    if error.code in (401, 403):
        return CredentialsError("OpenRouter rejected the API key. Check Settings.")
    if error.code == 402:
        return CredentialsError("Your OpenRouter account is out of credits. Add credits at openrouter.ai.")
    try:
        message = json.load(error)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = error.reason
    return AIError(f"OpenRouter returned {error.code}: {message}")


def strict_schema(schema: type[BaseModel]) -> dict:
    """Strict structured output needs every object closed and every field required."""
    def close(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            for value in node.values():
                close(value)
        elif isinstance(node, list):
            for value in node:
                close(value)
        return node

    return close(schema.model_json_schema())
