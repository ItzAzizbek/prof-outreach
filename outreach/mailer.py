"""Send through Gmail SMTP and look for replies and bounces over IMAP."""

import imaplib
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
IMAP_HOST = "imap.gmail.com"
TIMEOUT_SECONDS = 30


class MailError(RuntimeError):
    pass


def build_message(sender: dict, outgoing: dict) -> EmailMessage:
    """Build one email. Follow-ups carry `in_reply_to` so they thread under the first."""
    message = EmailMessage()
    message["From"] = formataddr((sender["name"], sender["address"]))
    message["To"] = outgoing["to"]
    message["Subject"] = outgoing["subject"]
    message["Message-ID"] = make_msgid(domain=sender["address"].split("@")[-1])
    if outgoing.get("in_reply_to"):
        message["In-Reply-To"] = outgoing["in_reply_to"]
        message["References"] = outgoing["in_reply_to"]
    message.set_content(outgoing["body"])
    return message


def send(sender: dict, outgoing: dict) -> str:
    """Send one email and return its Message-ID."""
    message = build_message(sender, outgoing)
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ssl.create_default_context(),
                              timeout=TIMEOUT_SECONDS) as smtp:
            smtp.login(sender["address"], sender["password"])
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise MailError("Gmail rejected the address or app password") from error
    except (smtplib.SMTPException, OSError) as error:
        raise MailError(f"Sending failed: {error}") from error
    return message["Message-ID"]


def check_login(address: str, password: str) -> None:
    """Raise MailError unless both SMTP and IMAP accept the credentials."""
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ssl.create_default_context(),
                              timeout=TIMEOUT_SECONDS) as smtp:
            smtp.login(address, password)
        with imaplib.IMAP4_SSL(IMAP_HOST, timeout=TIMEOUT_SECONDS) as imap:
            imap.login(address, password)
    except (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error) as error:
        raise MailError(
            "Gmail rejected the login. Use an app password, and check IMAP is on."
        ) from error
    except (smtplib.SMTPException, OSError) as error:
        raise MailError(f"Could not reach Gmail: {error}") from error


class Inbox:
    """A read-only IMAP session over All Mail, so archived replies still count."""

    def __init__(self, address: str, password: str):
        self._imap = imaplib.IMAP4_SSL(IMAP_HOST, timeout=TIMEOUT_SECONDS)
        try:
            self._imap.login(address, password)
            self._imap.select(self._all_mail_folder(), readonly=True)
        except imaplib.IMAP4.error as error:
            self.close()
            raise MailError(f"Could not open the Gmail inbox: {error}") from error

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        try:
            self._imap.logout()
        except (imaplib.IMAP4.error, OSError):
            pass  # the session is being discarded either way

    def has_reply_from(self, address: str, since_date: str) -> bool:
        return self._matches(f"from:{address} after:{since_date}")

    def has_bounce_for(self, address: str, since_date: str) -> bool:
        return self._matches(f'from:mailer-daemon "{address}" after:{since_date}')

    def _matches(self, gmail_query: str) -> bool:
        status, data = self._imap.search(None, "X-GM-RAW", f'"{_quote(gmail_query)}"')
        if status != "OK":
            raise MailError(f"Gmail search failed: {status}")
        return bool(data and data[0].split())

    def _all_mail_folder(self) -> str:
        # The folder's name depends on the account language; its \All flag does not.
        status, folders = self._imap.list()
        if status == "OK":
            for line in folders:
                text = line.decode()
                if "\\All" in text:
                    return '"' + text.rsplit(' "', 1)[-1].strip('"') + '"'
        return "INBOX"


def _quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')
