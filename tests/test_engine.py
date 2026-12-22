import unittest
from datetime import datetime, timedelta, timezone

from outreach import db, engine, mailer, settings

LIVE = {**settings.DEFAULTS, "gmail_address": "me@gmail.com", "test_mode": "0"}
MONDAY_NOON = datetime(2026, 12, 21, 12, 0).astimezone()


class InstitutionalEmailTest(unittest.TestCase):
    def test_accepts_the_university_domain_and_its_subdomains(self):
        self.assertTrue(engine.is_institutional_email("a@utoronto.ca", "utoronto.ca"))
        self.assertTrue(engine.is_institutional_email("a@cs.utoronto.ca", "utoronto.ca"))

    def test_accepts_other_academic_domains(self):
        self.assertTrue(engine.is_institutional_email("a@cs.toronto.edu", "utoronto.ca"))
        self.assertTrue(engine.is_institutional_email("a@ox.ac.uk", ""))

    def test_rejects_personal_mail(self):
        self.assertFalse(engine.is_institutional_email("prof@gmail.com", "utoronto.ca"))


class OutgoingEmailTest(unittest.TestCase):
    professor = {"email": "prof@mit.edu"}
    first = {"subject": "Your work on X", "message_id": "<abc@gmail.com>"}

    def test_first_email_goes_to_the_professor(self):
        message = {"step": 0, "subject": "Your work on X", "body": "Hi"}
        outgoing = engine.outgoing_email(message, self.professor, None, LIVE)
        self.assertEqual(outgoing["to"], "prof@mit.edu")
        self.assertIsNone(outgoing["in_reply_to"])

    def test_follow_up_replies_in_the_same_thread(self):
        message = {"step": 1, "subject": "", "body": "Following up"}
        outgoing = engine.outgoing_email(message, self.professor, self.first, LIVE)
        self.assertEqual(outgoing["subject"], "Re: Your work on X")
        self.assertEqual(outgoing["in_reply_to"], "<abc@gmail.com>")

    def test_test_mode_sends_to_the_sender_and_names_the_professor(self):
        message = {"step": 0, "subject": "Your work on X", "body": "Hi"}
        outgoing = engine.outgoing_email(message, self.professor, None, {**LIVE, "test_mode": "1"})
        self.assertEqual(outgoing["to"], "me@gmail.com")
        self.assertIn("prof@mit.edu", outgoing["subject"])

    def test_built_message_carries_threading_headers(self):
        built = mailer.build_message(
            {"name": "Me", "address": "me@gmail.com"},
            {"to": "prof@mit.edu", "subject": "Re: X", "body": "Hi", "in_reply_to": "<abc@gmail.com>"},
        )
        self.assertEqual(built["In-Reply-To"], "<abc@gmail.com>")
        self.assertEqual(built["References"], "<abc@gmail.com>")


class SendingWindowTest(unittest.TestCase):
    def setUp(self):
        db.init_db()
        with db.connect() as conn:
            conn.execute("DELETE FROM campaigns")
            conn.execute(
                "INSERT INTO campaigns (id, name, universities, fields, per_university, seniority, pitch, "
                "follow_ups, follow_up_days, status, created_at) "
                "VALUES (1, 'Test', '[]', '[]', 1, 'mid_career', '', 1, 5, 'running', '')"
            )
            conn.execute(
                "INSERT INTO professors (id, campaign_id, source_id, name, university, status, "
                "created_at, updated_at) VALUES (1, 1, 'A1', 'Prof', 'MIT', 'contacted', '', '')"
            )

    def _record_sent(self, when: datetime):
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO messages (professor_id, step, status, due_at, sent_at) VALUES (1, 0, 'sent', ?, ?)",
                (when.isoformat(), when.astimezone(timezone.utc).isoformat()),
            )

    def test_sends_on_a_weekday_inside_the_window(self):
        self.assertTrue(engine.can_send_now(LIVE, MONDAY_NOON))

    def test_waits_on_weekends_and_outside_hours(self):
        self.assertFalse(engine.can_send_now(LIVE, MONDAY_NOON - timedelta(days=2)))
        self.assertFalse(engine.can_send_now(LIVE, MONDAY_NOON.replace(hour=20)))

    def test_waits_for_the_gap_after_the_last_email(self):
        self._record_sent(MONDAY_NOON - timedelta(minutes=1))
        self.assertFalse(engine.can_send_now(LIVE, MONDAY_NOON))

    def test_stops_at_the_daily_cap(self):
        for minutes in range(10, 13):
            self._record_sent(MONDAY_NOON - timedelta(minutes=minutes * 5))
        self.assertFalse(engine.can_send_now({**LIVE, "daily_cap": "3"}, MONDAY_NOON))


if __name__ == "__main__":
    unittest.main()
