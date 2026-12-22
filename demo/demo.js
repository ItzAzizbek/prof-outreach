// Stands in for the Flask API so the real interface can run as a static page.
// All people, universities and papers here are made up. Nothing leaves the browser,
// and a reload starts over.

const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;
const SAMPLE_PROFESSORS_PER_CAMPAIGN = 6;
const NEXT_STATUS = { found: "checking", checking: "ready", ready: "queued", queued: "contacted" };

const fromNow = (ms) => new Date(Date.now() + ms).toISOString();
const lines = (text) => [...new Set(String(text ?? "").split("\n").map((l) => l.trim()).filter(Boolean))];

const settings = {
  profile_name: "Dana Sample",
  profile_status: "Final-year high school student",
  profile_background: "Five years of Python. Built a flashcard app used by two local schools.",
  research_title: "Do small language models understand mixed-language messages?",
  research_summary: "People often mix two languages in one message. I want to measure how much accuracy small models lose on mixed text, and whether the way words are split into tokens explains it.",
  ask: "A professor to supervise the project and comment on the draft, with one short call to start.",
  cv_url: "",
  signature: "Dana Sample",
  gmail_address: "dana@example.com",
  gmail_app_password_preview: "de********",
  anthropic_api_key_preview: "",
  openrouter_api_key_preview: "de********",
  openalex_api_key_preview: "",
  ai_model: "glm-5.3-flash",
  test_mode: "1",
  daily_cap: "20",
  min_gap_minutes: "4",
  window_start_hour: "9",
  window_end_hour: "17",
};

let nextId = 100;
const newId = () => nextId++;

const emailBody = (lastName, paper) => `Dear Professor ${lastName},

I'm Dana Sample, a final-year high school student, and I'm looking for a supervisor for a research project on how small language models handle messages that mix two languages.

${paper ? `Your paper "${paper}" looks at a closely related question. ` : ""}My plan is to build a test set of 300 messages in three versions, run four open models on each, and check whether accuracy falls as words are split into more tokens.

I'll do the data collection, experiments and writing myself. What I need is guidance on evaluation design and comments on the draft.

Would you be open to a 15-minute call in the next two weeks? I can send a one-page outline first if that's easier.

Dana Sample`;

function firstEmail(professor, sentAgo) {
  const isSent = sentAgo !== undefined;
  return {
    id: newId(), step: 0, subject: "Mixed-language evaluation: a question on your work",
    body: emailBody(professor.name.split(" ").at(-1), professor.papers[0]?.title),
    status: isSent ? "sent" : "scheduled", due_at: fromNow(4 * MINUTE),
    sent_at: isSent ? fromNow(-sentAgo) : null, sent_to: isSent ? settings.gmail_address : "", error: "",
  };
}

const followUp = (dueIn, status = "scheduled") => ({
  id: newId(), step: 1, subject: "", body: "", status, due_at: fromNow(dueIn), sent_at: null, sent_to: "", error: "",
});

function professor(name, university, status, details = {}) {
  return {
    id: newId(), name, university, status, title: "", department: "", email: "", email_source: "",
    research_summary: "", topics: ["Natural language processing"], papers: [], note: "", messages: [], ...details,
  };
}

function sampleCampaign() {
  const contacted = professor("Mira Oakfield", "Northlake University", "contacted", {
    title: "Associate Professor", department: "Computer Science", email: "mira.oakfield@example.edu",
    research_summary: "Studies how language models behave on text that mixes languages.",
    papers: [{ title: "Counting Tokens in Mixed-Language Text", year: 2025 }],
    note: "Fit 9/10. Works on the same question with larger models.",
  });
  contacted.messages = [firstEmail(contacted, 2 * DAY), followUp(4 * DAY)];

  const replied = professor("Jonas Fernhill", "Eastmere Institute", "replied", {
    title: "Assistant Professor", department: "Linguistics", email: "j.fernhill@example.edu",
    research_summary: "Builds test sets for languages with little training data.",
    papers: [{ title: "Small Test Sets That Still Tell the Truth", year: 2024 }],
    note: "Fit 8/10. Strong match on evaluation design.",
  });
  replied.messages = [firstEmail(replied, 3 * DAY), followUp(3 * DAY, "cancelled")];

  const queued = professor("Priya Stonebrook", "Northlake University", "queued", {
    title: "Professor", department: "Information Science", email: "pstonebrook@example.edu",
    research_summary: "Works on how text is split into tokens and what that costs users.",
    papers: [{ title: "Who Pays for Bad Tokenization?", year: 2025 }],
    note: "Fit 8/10. Her tokenization work supports the main hypothesis.",
  });
  queued.messages = [firstEmail(queued)];

  return {
    id: 1, name: "Language model professors, spring", status: "running",
    universities: ["Northlake University", "Eastmere Institute"],
    fields: ["Natural language processing", "Computational linguistics"],
    per_university: 5, follow_ups: 1, follow_up_days: 6,
    professors: [
      queued, contacted, replied,
      professor("Theo Marlowick", "Eastmere Institute", "found"),
      professor("Ines Quillfeather", "Northlake University", "skipped", { note: "No published email address found" }),
      professor("Albert Wrenfield", "Eastmere Institute", "skipped", { note: "Fit 2/10. Works on speech hardware, not language models." }),
    ],
  };
}

let campaigns = [sampleCampaign()];
let activity = [];

function log(text, level = "info", ago = 0) {
  activity.unshift({ id: newId(), created_at: fromNow(-ago), level, text });
}
log("Language model professors, spring: found 6 researchers", "info", 3 * DAY + 20 * MINUTE);
log("Sent first email to Jonas Fernhill (j.fernhill@example.edu)", "success", 3 * DAY);
log("Sent first email to Mira Oakfield (mira.oakfield@example.edu)", "success", 2 * DAY);
log("Jonas Fernhill replied. Follow-ups stopped.", "success", DAY);

// Moves one professor one step each time the page refreshes, so a running campaign looks alive.
function advance(campaign) {
  if (campaign.status !== "running") return;
  if (!campaign.professors.length) {
    campaign.professors = Array.from({ length: SAMPLE_PROFESSORS_PER_CAMPAIGN }, (_, i) =>
      professor(`Sample Professor ${i + 1}`, campaign.universities[i % campaign.universities.length], "found"));
    log(`${campaign.name}: found ${SAMPLE_PROFESSORS_PER_CAMPAIGN} sample professors`);
    return;
  }
  const person = campaign.professors.find((p) => NEXT_STATUS[p.status]);
  if (!person) return;
  person.status = NEXT_STATUS[person.status];
  if (person.status === "ready") {
    person.email ||= `sample${person.id}@example.edu`;
    person.note = "Fit 7/10. A made-up match for this demo.";
  }
  if (person.status === "queued") person.messages = [firstEmail(person)];
  if (person.status === "contacted") {
    Object.assign(person.messages[0], { status: "sent", sent_at: fromNow(0), sent_to: settings.gmail_address });
    if (campaign.follow_ups > 0) person.messages.push(followUp(campaign.follow_up_days * DAY));
    log(`Sent first email to ${person.name} (${person.email})`, "success");
  }
}

const withCounts = ({ professors, ...campaign }) => ({
  ...campaign,
  counts: professors.reduce((counts, p) => ({ ...counts, [p.status]: (counts[p.status] || 0) + 1 }), {}),
});

const fail = (error, status = 400) => ({ status, data: { error } });
const succeed = (data = { ok: true }) => ({ status: 200, data });
const settingsView = () => succeed({ settings: { ...settings }, missing: [] });
const findCampaign = (id) => campaigns.find((c) => c.id === Number(id));

function createCampaign(form) {
  const universities = lines(form.universities);
  const fields = lines(form.fields);
  if (!form.name?.trim()) return fail("Give the campaign a name.");
  if (!universities.length) return fail("Add between 1 and 30 universities, one per line.");
  if (!fields.length) return fail("Add at least one research field.");
  const campaign = {
    id: newId(), name: form.name.trim(), status: "draft", universities, fields, professors: [],
    per_university: Number(form.per_university), follow_ups: Number(form.follow_ups),
    follow_up_days: Number(form.follow_up_days),
  };
  campaigns.unshift(campaign);
  return succeed({ id: campaign.id });
}

function setCampaignStatus(id, action) {
  const campaign = findCampaign(id);
  if (!campaign) return fail("This campaign no longer exists", 404);
  campaign.status = action === "start" ? "running" : "paused";
  log(`Campaign “${campaign.name}” ${action === "start" ? "started" : "paused"}.`);
  return succeed();
}

function addProfessor(id, form) {
  if (!form.name?.trim() || !form.university?.trim()) return fail("Name and university are both needed.");
  findCampaign(id).professors.unshift(
    professor(form.name.trim(), form.university.trim(), "found", { email: form.email?.trim() || "" }));
  return succeed();
}

function changeProfessor(id, action) {
  const person = campaigns.flatMap((c) => c.professors).find((p) => p.id === Number(id));
  person.status = { replied: "replied", stop: "stopped", retry: "found" }[action];
  person.messages.filter((m) => m.status === "scheduled").forEach((m) => { m.status = "cancelled"; });
  return succeed();
}

const ROUTES = [
  ["GET", /^\/api\/settings$/, settingsView],
  ["PUT", /^\/api\/settings$/, (_, form) => {
    Object.keys(settings).forEach((key) => { if (key in form) settings[key] = form[key]; });
    return settingsView();
  }],
  ["POST", /^\/api\/settings\/check-gmail$/, () => fail("Turned off in the demo.")],
  ["GET", /^\/api\/campaigns$/, () => succeed({ campaigns: campaigns.map(withCounts) })],
  ["POST", /^\/api\/campaigns$/, (_, form) => createCampaign(form)],
  ["POST", /^\/api\/campaigns\/(\d+)\/(start|pause)$/, ([id, action]) => setCampaignStatus(id, action)],
  ["DELETE", /^\/api\/campaigns\/(\d+)$/, ([id]) => {
    campaigns = campaigns.filter((c) => c.id !== Number(id));
    return succeed();
  }],
  ["GET", /^\/api\/campaigns\/(\d+)\/professors$/, ([id]) => {
    const campaign = findCampaign(id);
    if (campaign) advance(campaign);
    return succeed({ professors: campaign?.professors ?? [] });
  }],
  ["POST", /^\/api\/campaigns\/(\d+)\/professors$/, ([id], form) => addProfessor(id, form)],
  ["POST", /^\/api\/professors\/(\d+)\/(replied|stop|retry)$/, ([id, action]) => changeProfessor(id, action)],
  ["GET", /^\/api\/activity$/, () => succeed({ activity })],
];

window.fetch = async (path, { method = "GET", body } = {}) => {
  for (const [routeMethod, pattern, handle] of ROUTES) {
    const match = method === routeMethod && String(path).match(pattern);
    if (!match) continue;
    const { status, data } = handle(match.slice(1), body ? JSON.parse(body) : {});
    return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
  }
  return new Response(JSON.stringify({ error: "Not available in the demo." }), { status: 404 });
};
