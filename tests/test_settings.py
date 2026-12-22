import unittest

from outreach import db, settings


class MaskSecretTest(unittest.TestCase):
    def test_shows_two_characters_then_stars(self):
        self.assertEqual(settings.mask_secret("sk-ant-123456"), "sk********")

    def test_ignores_spaces_in_gmail_app_passwords(self):
        self.assertEqual(settings.mask_secret(" ab cd efgh"), "ab********")

    def test_empty_means_not_saved(self):
        self.assertEqual(settings.mask_secret(""), "")

    def test_public_view_never_contains_the_secret(self):
        values = {**settings.DEFAULTS, "anthropic_api_key": "sk-ant-secret-value"}
        view = settings.public_view(values)
        self.assertNotIn("sk-ant-secret-value", view.values())
        self.assertEqual(view["anthropic_api_key_preview"], "sk********")


class RemoveSecretTest(unittest.TestCase):
    def setUp(self):
        db.init_db()

    def test_removed_key_is_no_longer_saved(self):
        settings.save({"anthropic_api_key": "sk-ant-wrong"})
        settings.remove_secret("anthropic_api_key")
        self.assertEqual(settings.load()["anthropic_api_key"], "")

    def test_only_secrets_can_be_removed(self):
        with self.assertRaises(KeyError):
            settings.remove_secret("profile_name")


if __name__ == "__main__":
    unittest.main()
