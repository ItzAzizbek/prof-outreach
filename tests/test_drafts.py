import unittest

from outreach import ai
from outreach.backends import AIError

GOOD_BODY = "Dear Professor Sample,\n\n" + "word " * 120 + "\n\nThanks,\nStudent"


class FakeBackend:
    def __init__(self, bodies):
        self.bodies = list(bodies)
        self.prompts = []

    def structured(self, system, prompt, schema):
        self.prompts.append(prompt)
        return schema(subject="Subject", body=self.bodies.pop(0))


class BodyCheckTest(unittest.TestCase):
    def test_greeting_only_is_rejected(self):
        self.assertIn("only 3 words", ai.body_problem("Dear Professor Sample,", ai.FIRST_EMAIL_WORDS))

    def test_one_block_of_text_is_rejected(self):
        body = "Dear Professor Sample, " + "word " * 120
        self.assertEqual(ai.body_problem(body, ai.FIRST_EMAIL_WORDS), "it has no paragraph breaks")

    def test_good_body_passes(self):
        self.assertEqual(ai.body_problem(GOOD_BODY, ai.FIRST_EMAIL_WORDS), "")

    def test_stray_subject_line_is_removed(self):
        self.assertEqual(ai.tidy_body("Subject: Hi\n\n" + GOOD_BODY), GOOD_BODY)


class RetryTest(unittest.TestCase):
    def test_bad_draft_is_rewritten(self):
        backend = FakeBackend(["Dear Professor Sample,", GOOD_BODY])
        draft = ai._write_checked(backend, "system", "prompt", ai.EmailDraft, ai.FIRST_EMAIL_WORDS)
        self.assertEqual(draft.body, GOOD_BODY)
        self.assertIn("rejected", backend.prompts[1])

    def test_gives_up_after_repeated_bad_drafts(self):
        backend = FakeBackend(["Dear Professor Sample,"] * ai.WRITE_ATTEMPTS)
        with self.assertRaises(AIError):
            ai._write_checked(backend, "system", "prompt", ai.EmailDraft, ai.FIRST_EMAIL_WORDS)
