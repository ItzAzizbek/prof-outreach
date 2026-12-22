import unittest
from unittest import mock

from outreach import ai, backends, settings

NO_KEYS = dict(settings.DEFAULTS)


def openrouter_reply(content: str, finish_reason: str = "stop") -> dict:
    return {"choices": [{"finish_reason": finish_reason, "message": {"content": content}}]}


class BackendChoiceTest(unittest.TestCase):
    def test_uses_openrouter_when_it_is_the_only_key(self):
        backend = backends.make_backend({**NO_KEYS, "openrouter_api_key": "or-key"})
        self.assertIsInstance(backend, backends.OpenRouterBackend)

    def test_prefers_the_claude_key_when_both_are_set(self):
        backend = backends.make_backend({**NO_KEYS, "openrouter_api_key": "or", "anthropic_api_key": "sk"})
        self.assertIsInstance(backend, backends.AnthropicBackend)

    def test_glm_always_goes_through_openrouter(self):
        values = {**NO_KEYS, "ai_model": "glm-5.3-flash", "openrouter_api_key": "or", "anthropic_api_key": "sk"}
        self.assertIsInstance(backends.make_backend(values), backends.OpenRouterBackend)

    def test_glm_without_an_openrouter_key_is_a_settings_problem(self):
        with self.assertRaises(backends.CredentialsError):
            backends.make_backend({**NO_KEYS, "ai_model": "glm-5.3-flash", "anthropic_api_key": "sk"})


class OpenRouterTest(unittest.TestCase):
    def setUp(self):
        self.backend = backends.OpenRouterBackend("or-key", backends.CLAUDE_OPUS)

    def test_research_turns_on_native_web_search(self):
        with mock.patch.object(self.backend, "_post", return_value=openrouter_reply("{}")) as post:
            self.backend.research("system", "prompt")
        body = post.call_args.args[0]
        self.assertEqual(body["model"], "anthropic/claude-opus-5.5")
        self.assertEqual(body["plugins"][0]["engine"], "native")

    def test_glm_searches_with_exa(self):
        glm = backends.OpenRouterBackend("or-key", backends.GLM_FLASH)
        with mock.patch.object(glm, "_post", return_value=openrouter_reply("{}")) as post:
            glm.research("system", "prompt")
        body = post.call_args.args[0]
        self.assertEqual(body["model"], "z-ai/glm-5.3-flash")
        self.assertEqual(body["plugins"][0]["engine"], "exa")

    def test_structured_returns_a_validated_object(self):
        reply = openrouter_reply('{"subject": "Your work on X", "body": "Dear Professor Y,"}')
        with mock.patch.object(self.backend, "_post", return_value=reply) as post:
            draft = self.backend.structured("system", "prompt", ai.EmailDraft)
        self.assertEqual(draft.subject, "Your work on X")
        self.assertTrue(post.call_args.args[0]["response_format"]["json_schema"]["strict"])

    def test_refusal_raises(self):
        with mock.patch.object(self.backend, "_post", return_value=openrouter_reply("", "content_filter")):
            with self.assertRaises(backends.AIError):
                self.backend.research("system", "prompt")

    def test_strict_schema_closes_nested_objects(self):
        schema = backends.strict_schema(ai.ProfessorFacts)
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["$defs"]["Paper"]["additionalProperties"])
        self.assertIn("year", schema["$defs"]["Paper"]["required"])


if __name__ == "__main__":
    unittest.main()
