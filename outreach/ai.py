"""Prompts for the two jobs Claude does: check a professor on the web, then write emails."""

import json
import re

from pydantic import BaseModel, Field, ValidationError

from .backends import AIError, CredentialsError, make_backend  # noqa: F401  (re-exported for engine)


class Paper(BaseModel):
    title: str
    year: int | None = None
    url: str = ""


class ProfessorFacts(BaseModel):
    is_current_faculty: bool
    title: str = ""
    department: str = ""
    email: str = ""
    email_source_url: str = ""
    homepage_url: str = ""
    research_summary: str = ""
    recent_papers: list[Paper] = Field(default_factory=list)
    fit_score: int = Field(ge=0, le=10)
    fit_reason: str = ""


class EmailDraft(BaseModel):
    subject: str
    body: str


class FollowUpDraft(BaseModel):
    body: str


RESEARCH_SYSTEM = """You check academic contacts for a student who wants a professor to \
supervise and co-author a research paper with them. Use web search and web fetch.

Find out:
1. Whether this person is currently a faculty member (professor of any rank, or a \
lecturer who supervises research) at the named university. Postdocs, students, \
emeriti and people who have moved elsewhere are not current faculty.
2. Their email address exactly as published on a university page or their own \
academic homepage. Never build an address from a naming pattern or guess one. If \
you cannot find it published, leave it empty.
3. Their title, department and homepage.
4. A two or three sentence summary of what they research now, from their own pages.
5. Up to three recent papers you have confirmed are theirs (homepage, Google \
Scholar, DBLP, the publisher), with year and link.
6. How well their research fits the student's idea, from 0 (unrelated) to 10 \
(directly on topic), and one sentence on why.

Background data from OpenAlex is included below. It can be wrong: affiliations go \
stale and papers get attributed to the wrong person with the same name. Trust the \
web over it.

Finish with only a JSON object, no other text, with these keys:
is_current_faculty (bool), title, department, email, email_source_url, \
homepage_url, research_summary (strings), recent_papers (list of {title, year, \
url}), fit_score (int 0-10), fit_reason (string)."""

FIRST_EMAIL_SYSTEM = """You write a cold email from a student to a professor, asking \
them to supervise and co-author a research paper. It goes out without anyone \
editing it, so it must be ready to send.

Rules:
- Plain text. 130 to 200 words in the body, short paragraphs.
- Open with "Dear Professor <last name>," and nothing before it.
- In the first two sentences, say who the student is and what they want.
- Name one specific paper or line of the professor's work from the facts given, \
and say concretely how it connects to the student's idea. Do not flatter.
- Make one clear ask, and make it easy to say yes: for example a short call, or \
reading a one-page outline.
- Mention the CV link if one is given.
- Only state facts about the student that appear in their profile. Never invent \
grades, awards, skills or experience. Only state facts about the professor that \
appear in the facts given.
- No clichés such as "I hope this email finds you well" or "I am writing to".
- End with the signature exactly as given.
- The subject line is specific to this professor and under 9 words."""

FOLLOW_UP_SYSTEM = """You write a short follow-up to a cold email a student sent a \
professor who has not answered. It goes out without anyone editing it.

Rules:
- Plain text, 50 to 90 words. Open with "Dear Professor <last name>,".
- Refer to the earlier email in one line, without guilt-tripping.
- Add one small new thing: a sharper question about their work, or a concrete next \
step the student could take. Only use facts given to you.
- Keep the ask easy to accept or decline.
- If this is the last follow-up, say politely that you won't write again.
- End with the signature exactly as given."""


def research_professor(backend, candidate: dict, research_idea: str) -> ProfessorFacts:
    prompt = (
        f"Person: {candidate['name']}\n"
        f"University: {candidate['university']} ({candidate['university_domain']})\n"
        f"OpenAlex topics: {', '.join(candidate['topics']) or 'none'}\n"
        f"OpenAlex recent papers: {json.dumps(candidate['hint_papers'])}\n\n"
        f"The student's research idea:\n{research_idea}"
    )
    return _parse_facts(backend.research(RESEARCH_SYSTEM, prompt))


# Word ranges a body must fall in before it can be sent. Wider than the prompt's
# targets, so only broken drafts (cut off, rambling) are rejected.
FIRST_EMAIL_WORDS = (100, 280)
FOLLOW_UP_WORDS = (35, 140)
WRITE_ATTEMPTS = 3


def write_first_email(backend, sender: dict, professor: dict, pitch: str) -> EmailDraft:
    prompt = (
        f"{_describe_sender(sender)}\n\nNotes for this campaign: {pitch or 'none'}\n\n"
        f"{_describe_professor(professor)}"
    )
    return _write_checked(backend, FIRST_EMAIL_SYSTEM, prompt, EmailDraft, FIRST_EMAIL_WORDS)


def write_follow_up(backend, context: dict) -> FollowUpDraft:
    position = "the last follow-up" if context["is_last"] else f"follow-up number {context['step']}"
    prompt = (
        f"{_describe_sender(context['sender'])}\n\n{_describe_professor(context['professor'])}\n\n"
        f"The first email, sent {context['days_since_first']} days ago:\n"
        f"{context['first_email']}\n\nWrite {position}."
    )
    return _write_checked(backend, FOLLOW_UP_SYSTEM, prompt, FollowUpDraft, FOLLOW_UP_WORDS)


def _write_checked(backend, system: str, prompt: str, schema: type[BaseModel], words: tuple[int, int]):
    """Ask again when a draft is unusable: models sometimes return only the greeting."""
    request = prompt
    for _ in range(WRITE_ATTEMPTS):
        draft = backend.structured(system, request, schema)
        draft.body = tidy_body(draft.body)
        problem = body_problem(draft.body, words)
        if not problem:
            return draft
        request = (f"{prompt}\n\nYour last draft was rejected: {problem}. "
                   "Write it again and follow every rule.")
    raise AIError(f"The email came out unusable {WRITE_ATTEMPTS} times: {problem}")


def tidy_body(body: str) -> str:
    """Drop a stray "Subject:" line the model sometimes puts above the greeting."""
    lines = body.strip().splitlines()
    while lines and (not lines[0].strip() or lines[0].lower().startswith("subject:")):
        lines.pop(0)
    return "\n".join(lines).strip()


def body_problem(body: str, words: tuple[int, int]) -> str:
    """Why this body must not be sent, or "" when it is fine."""
    count = len(body.split())
    low, high = words
    if not body.startswith("Dear Professor"):
        return 'it does not open with "Dear Professor"'
    if count < low:
        return f"it is only {count} words long, at least {low} are needed"
    if count > high:
        return f"it is {count} words long, at most {high} are allowed"
    if "\n\n" not in body:
        return "it has no paragraph breaks"
    return ""


def _describe_sender(sender: dict) -> str:
    return (
        "The student:\n"
        f"Name: {sender['profile_name']}\n"
        f"Current status: {sender['profile_status']}\n"
        f"Background: {sender['profile_background']}\n"
        f"Research idea: {sender['research_title']}\n{sender['research_summary']}\n"
        f"What they are asking for: {sender['ask']}\n"
        f"CV link: {sender['cv_url'] or 'none'}\n"
        f"Signature:\n{sender['signature'] or sender['profile_name']}"
    )


def _describe_professor(professor: dict) -> str:
    return (
        "The professor (verified facts):\n"
        f"Name: {professor['name']}\n"
        f"Title: {professor['title']}, {professor['department']}, {professor['university']}\n"
        f"Research: {professor['research_summary']}\n"
        f"Recent papers: {json.dumps(professor['papers'])}"
    )


def _parse_facts(text: str) -> ProfessorFacts:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise AIError("The web check did not return JSON")
    try:
        return ProfessorFacts.model_validate_json(match.group(0))
    except ValidationError as error:
        raise AIError(f"The web check returned JSON in the wrong shape: {error}") from error
