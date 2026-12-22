# Professor outreach

A local web app that finds professors at the universities you choose, in the fields
you choose, checks each one on the web, writes a personal email, sends it from your
Gmail, and follows up until they answer.

**[Try the demo](https://itzazizbek.github.io/prof-outreach/)**. It runs the real interface with made-up
professors, and it can't send email.

## How it works

1. **Find.** [OpenAlex](https://openalex.org) (a free research database) lists researchers
   at each university who publish in your fields.
2. **Check.** The AI model searches the web for each person. It confirms they're current
   faculty there, finds the email address published on their university page (it never
   guesses one), reads their recent work, and scores how well it fits your research idea
   from 0 to 10. Anyone who isn't faculty, has no published email, or scores below 5 is
   skipped, with the reason shown.
3. **Write.** The model writes a short email (it aims for 130 to 200 words) that names one of their papers and
   connects it to your idea. It is told to use only facts from your Settings and their
   pages. Drafts that are cut off or badly formatted are rewritten before sending.
4. **Send.** Emails go out from your Gmail on weekdays, inside your sending hours, spaced
   a few minutes apart, up to your daily cap.
5. **Follow up.** Follow-ups reply in the same thread after the number of days you pick.
   Every 10 minutes the app checks your Gmail. When a professor replies, or the email
   bounces, their follow-ups stop. Nobody is emailed twice across campaigns.

## Setup

You need Python 3.10 or newer.

```bash
cd prof-outreach
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Then open http://127.0.0.1:5050 and fill in **Settings**:

- **About you and your research.** Be specific. The emails only claim what you write here.
- **Gmail app password.** Turn on 2-Step Verification for your Google account, then create
  an app password at https://myaccount.google.com/apppasswords. Use **Check Gmail
  connection** to test it.
- **Claude API key or OpenRouter key.** Create a Claude key at https://platform.claude.com
  (or run `ant auth login`, or set `ANTHROPIC_API_KEY`), or an OpenRouter key at
  https://openrouter.ai/keys.
- **Model.** Claude Opus 5.5 works with either key (if both are set, the Claude key is
  used). GLM 5.3 Flash is much cheaper, needs an OpenRouter key, and searches the web
  through Exa.
- **OpenAlex API key (optional).** Free at https://openalex.org/settings/api. Without one,
  searches share a small daily limit with everyone on your network.

## Test mode first

The app starts in **test mode**: every email goes to your own inbox, labeled with the
professor it was meant for. Read a few. When they look right, switch **Mode** to **Live**
in Settings. Live emails go out automatically with no review.

## Good to know

- The app only works while it's running. If your computer sleeps, sending pauses and picks
  up when it wakes.
- Cost: roughly 10 to 30 cents per professor with Claude Opus 5.5, or 1 to 3 cents with
  GLM 5.3 Flash.
- Gmail allows about 500 emails a day, but cold email in bulk gets flagged as spam. Keep
  the daily cap low (the default is 20).
- Everything is stored in `outreach.db` next to the app, including your app password.
  The app only listens on 127.0.0.1, so other computers can't reach it.
- Delete `outreach.db` to start over.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

## Demo

`python3 demo/build.py` builds the static demo into `_site/`. It's served from the
`gh-pages` branch.

## License

[MIT](LICENSE)
