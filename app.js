const REFRESH_MS = 8000;

const STATUS = {
  found: { label: "Waiting for check", tone: "" },
  checking: { label: "Checking the web", tone: "accent" },
  ready: { label: "Writing email", tone: "accent" },
  queued: { label: "Email waiting to send", tone: "accent" },
  contacted: { label: "Contacted", tone: "accent" },
  finished: { label: "All emails sent", tone: "" },
  replied: { label: "Replied", tone: "good" },
  bounced: { label: "Bounced", tone: "bad" },
  skipped: { label: "Skipped", tone: "" },
  failed: { label: "Failed", tone: "bad" },
  stopped: { label: "Stopped", tone: "" },
};

const CAMPAIGN_STATUS = {
  draft: { label: "Not started", tone: "" },
  running: { label: "Running", tone: "good" },
  paused: { label: "Paused", tone: "warn" },
};

const REQUIREMENT_LABELS = {
  profile_name: "your name",
  profile_status: "your current status",
  profile_background: "your background",
  research_title: "your research idea's title",
  research_summary: "your research idea's summary",
  ask: "what you're asking professors for",
  gmail: "your Gmail address and app password",
};

const EYE = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`;
const EYE_OFF = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 5.1A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.1M6.6 6.6C3.8 8.4 2 12 2 12s3.6 7 10 7a10.4 10.4 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>`;

const main = document.getElementById("main");
const openRows = new Set();
let refreshTimer = null;

// Helpers ------------------------------------------------------------------

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || `Request failed (${response.status})`), { data });
  return data;
}

const chip = (map, status) => {
  const { label, tone } = map[status] || { label: status, tone: "" };
  return `<span class="chip ${tone ? `chip-${tone}` : ""}">${escapeHtml(label)}</span>`;
};

const formatTime = (iso) =>
  iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";

function setBanner(html) {
  document.getElementById("banner").innerHTML = html;
}

function segmented(name, legend, options, selected) {
  return `<fieldset class="segmented" role="radiogroup"><legend>${escapeHtml(legend)}</legend>${options
    .map(([value, label]) => `<label><input type="radio" name="${name}" value="${value}" ${String(value) === String(selected) ? "checked" : ""}>${escapeHtml(label)}</label>`)
    .join("")}</fieldset>`;
}

const TRASH = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M10 11v6M14 11v6"/><path d="M6 7l1 13h10l1-13"/><path d="M9 7V4h6v3"/></svg>`;
const PENCIL = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/></svg>`;

// A saved secret shows as a masked line with a pencil. The pencil swaps in an empty
// field for a replacement; an empty field on save keeps the saved value.
function secretField(id, label, hint, preview, autocomplete = "off") {
  const name = escapeHtml(label.toLowerCase());
  return `<div class="field" data-secret="${id}" data-saved="${preview ? "true" : "false"}">
    <label class="label" for="${id}">${label}</label>
    <div class="secret-saved">
      <span class="secret-mask" data-mask>${escapeHtml(preview)}</span>
      <span class="visually-hidden">Saved</span>
      <span class="secret-actions">
        <button type="button" class="icon-button" data-edit aria-label="Change ${name}" title="Change">${PENCIL}</button>
        <button type="button" class="icon-button icon-button-danger" data-remove aria-label="Remove ${name}" title="Remove">${TRASH}</button>
      </span>
    </div>
    <div class="secret-edit">
      <div class="password-wrap">
        <input class="input" id="${id}" name="${id}" type="password" autocomplete="${autocomplete}">
        <button type="button" class="eye" aria-label="Show ${name}" aria-pressed="false" data-eye="${id}">${EYE}</button>
      </div>
      <button type="button" class="button button-ghost button-small" data-cancel>Cancel</button>
    </div>
    ${hint ? `<p class="hint">${hint}</p>` : ""}
    <p class="hint" data-secret-status role="status"></p>
  </div>`;
}

function wireSecretFields(root) {
  root.querySelectorAll("[data-secret]").forEach((field) => {
    const input = field.querySelector("input");
    field.querySelector("[data-edit]").addEventListener("click", () => {
      field.dataset.editing = "true";
      input.focus();
    });
    field.querySelector("[data-cancel]").addEventListener("click", () => {
      input.value = "";
      field.dataset.editing = "false";
      field.querySelector("[data-edit]").focus();
    });
    field.querySelector("[data-remove]").addEventListener("click", async (event) => {
      const status = field.querySelector("[data-secret-status]");
      const label = field.querySelector("label").textContent;
      event.currentTarget.disabled = true;
      try {
        const { settings } = await api(`/api/settings/secrets/${field.dataset.secret}`, { method: "DELETE" });
        showSavedSecrets(root, settings);
        status.textContent = `${label} removed.`;
        input.focus();
        refreshShell();
      } catch (error) {
        status.textContent = `${label} wasn't removed: ${error.message}`;
      } finally {
        event.currentTarget.disabled = false;
      }
    });
  });
}

function showSavedSecrets(root, settings) {
  root.querySelectorAll("[data-secret]").forEach((field) => {
    const preview = settings[`${field.dataset.secret}_preview`];
    const input = field.querySelector("input");
    input.value = "";
    input.type = "password";
    field.querySelector("[data-mask]").textContent = preview;
    field.dataset.saved = String(Boolean(preview));
    field.dataset.editing = "false";
    field.querySelector("[data-secret-status]").textContent = "";
  });
}

function wirePasswordToggles(root) {
  root.querySelectorAll("[data-eye]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.eye);
      const isHidden = input.type === "password";
      const caret = input.selectionStart;
      input.type = isHidden ? "text" : "password";
      button.innerHTML = isHidden ? EYE_OFF : EYE;
      button.setAttribute("aria-pressed", String(isHidden));
      const name = button.getAttribute("aria-label").replace(/^(Show|Hide) /, "");
      button.setAttribute("aria-label", `${isHidden ? "Hide" : "Show"} ${name}`);
      input.focus();
      input.setSelectionRange(caret, caret);
    });
  });
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

// Shell --------------------------------------------------------------------

async function refreshShell() {
  const { settings, missing } = await api("/api/settings");
  const modeChip = document.getElementById("mode-chip");
  modeChip.hidden = false;
  modeChip.className = `chip ${settings.test_mode === "1" ? "chip-warn" : "chip-good"}`;
  modeChip.textContent = settings.test_mode === "1" ? "Test mode: emails go to you" : "Live: emails go to professors";
  const onSettings = location.hash.startsWith("#/settings");
  if (missing.length && !onSettings) {
    const list = missing.map((key) => REQUIREMENT_LABELS[key]).join(", ");
    setBanner(`<div class="notice notice-warn">Before a campaign can start, add ${escapeHtml(list)} in <a href="#/settings">Settings</a>.</div>`);
  } else {
    setBanner("");
  }
  return { settings, missing };
}

function route() {
  clearInterval(refreshTimer);
  main.dataset.view = "";
  const [, view, id] = location.hash.split("/");
  document.querySelectorAll("[data-nav]").forEach((link) => {
    const isCurrent = link.dataset.nav === (view === "new" ? "campaigns" : view || "campaigns");
    link.toggleAttribute("aria-current", isCurrent);
    if (isCurrent) link.setAttribute("aria-current", "page");
  });
  refreshShell().catch(() => {});
  const views = {
    campaigns: () => (id ? renderCampaign(Number(id)) : renderCampaigns()),
    new: renderNewCampaign,
    settings: renderSettings,
    activity: renderActivity,
  };
  const render = views[view] || views.campaigns;
  render().catch(showLoadError);
  if (["campaigns", "activity", undefined].includes(view)) {
    refreshTimer = setInterval(() => render().catch(() => {}), REFRESH_MS);
  }
}

function showLoadError(error) {
  main.innerHTML = `<div class="notice notice-error">This page didn't load: ${escapeHtml(error.message)}. Check the app is still running, then reload.</div>`;
}

// Campaign list --------------------------------------------------------------

async function renderCampaigns() {
  const { campaigns } = await api("/api/campaigns");
  const head = `<div class="page-head">
    <div><h1>Campaigns</h1><p class="lead">Each campaign finds professors at the universities you choose, checks them on the web, and emails the ones whose research fits yours.</p></div>
    <a class="button button-primary" href="#/new">New campaign</a>
  </div>`;
  if (!campaigns.length) {
    main.innerHTML = `${head}<div class="empty-state"><h3>No campaigns yet</h3>
      <p>Fill in Settings first, then create a campaign with your universities and research fields.</p>
      <a class="button button-ghost" href="#/settings">Open Settings</a></div>`;
    return;
  }
  main.innerHTML = `${head}<div class="campaign-grid">${campaigns.map(campaignCard).join("")}</div>`;
  wireCampaignButtons(main);
}

function campaignCard(campaign) {
  const count = (...statuses) => statuses.reduce((sum, s) => sum + (campaign.counts[s] || 0), 0);
  const stats = [
    ["Found", count(...Object.keys(STATUS))],
    ["Emailed", count("contacted", "finished", "replied", "bounced")],
    ["Replied", count("replied")],
    ["Skipped", count("skipped", "failed")],
  ];
  return `<article class="card card-link campaign-card">
    <div class="row" style="justify-content:space-between">
      <h3><a class="title" href="#/campaigns/${campaign.id}">${escapeHtml(campaign.name)}</a></h3>
      ${chip(CAMPAIGN_STATUS, campaign.status)}
    </div>
    <p class="muted small">${escapeHtml(campaign.fields.join(", "))} · ${campaign.universities.length} ${campaign.universities.length === 1 ? "university" : "universities"}</p>
    <div class="stats">${stats.map(([label, value]) => `<div class="stat"><strong>${value}</strong><span>${label}</span></div>`).join("")}</div>
    <div class="row">${campaignActions(campaign)}<a class="button button-ghost button-small" href="#/campaigns/${campaign.id}">View professors</a></div>
  </article>`;
}

function campaignActions(campaign) {
  if (campaign.status === "running") {
    return `<button class="button button-ghost button-small" data-campaign-action="pause" data-id="${campaign.id}">Pause</button>`;
  }
  const label = campaign.status === "draft" ? "Start campaign" : "Resume";
  return `<button class="button button-primary button-small" data-campaign-action="start" data-id="${campaign.id}">${label}</button>`;
}

function wireCampaignButtons(root) {
  root.querySelectorAll("[data-campaign-action]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await api(`/api/campaigns/${button.dataset.id}/${button.dataset.campaignAction}`, { method: "POST" });
        route();
      } catch (error) {
        setBanner(`<div class="notice notice-error">${escapeHtml(error.message)} <a href="#/settings">Open Settings</a></div>`);
        button.disabled = false;
      }
    });
  });
}

// One campaign ---------------------------------------------------------------

async function renderCampaign(id) {
  const [{ campaigns }, { professors }] = await Promise.all([
    api("/api/campaigns"),
    api(`/api/campaigns/${id}/professors`),
  ]);
  const campaign = campaigns.find((c) => c.id === id);
  if (!campaign) {
    main.innerHTML = `<div class="empty-state"><h3>This campaign no longer exists</h3><a class="button button-ghost" href="#/campaigns">Back to campaigns</a></div>`;
    return;
  }
  const viewKey = `campaign-${id}`;
  const isTyping = main.contains(document.activeElement) && document.activeElement.matches("input, textarea");
  if (main.dataset.view === viewKey && isTyping) return; // a refresh must not wipe what's being typed
  main.dataset.view = viewKey;

  main.innerHTML = `<div class="page-head">
      <div>
        <p class="muted small"><a href="#/campaigns">Campaigns</a></p>
        <h1>${escapeHtml(campaign.name)}</h1>
        <p class="lead">${escapeHtml(campaign.fields.join(", "))} at ${escapeHtml(campaign.universities.join(", "))}. Up to ${campaign.per_university} per university, ${campaign.follow_ups} follow-up${campaign.follow_ups === 1 ? "" : "s"} every ${campaign.follow_up_days} days.</p>
      </div>
      <div class="row">${chip(CAMPAIGN_STATUS, campaign.status)}${campaignActions(campaign)}
        <button class="button button-danger button-small" id="delete-campaign">Delete campaign</button></div>
    </div>
    <div class="stack-lg">
      <section class="stack" aria-labelledby="prof-heading">
        <h2 id="prof-heading">Professors</h2>
        ${professors.length ? `<div class="prof-list">${professors.map(professorRow).join("")}</div>` : emptyProfessors(campaign)}
      </section>
      <section class="card stack" aria-labelledby="add-heading">
        <h3 id="add-heading">Add a professor yourself</h3>
        <p class="muted">They go through the same web check before any email is sent.</p>
        <form id="add-professor" class="field-pair">
          <div class="field"><label class="label" for="add-name">Name</label><input class="input" id="add-name" name="name" required></div>
          <div class="field"><label class="label" for="add-university">University</label><input class="input" id="add-university" name="university" required></div>
          <div class="field"><label class="label" for="add-email">Email (optional)</label><input class="input" id="add-email" name="email" type="email"></div>
          <div class="field" style="align-self:end"><button class="button button-ghost" type="submit">Add professor</button></div>
        </form>
        <p class="field-error" id="add-error" role="alert"></p>
      </section>
    </div>`;

  wireCampaignButtons(main);
  main.querySelectorAll("details.prof").forEach((row) =>
    row.addEventListener("toggle", () => (row.open ? openRows.add(row.dataset.id) : openRows.delete(row.dataset.id))),
  );
  main.querySelectorAll("[data-prof-action]").forEach((button) =>
    button.addEventListener("click", async () => {
      button.disabled = true;
      await api(`/api/professors/${button.dataset.id}/${button.dataset.profAction}`, { method: "POST" });
      renderCampaign(id);
    }),
  );
  document.getElementById("delete-campaign").addEventListener("click", async () => {
    if (!confirm(`Delete “${campaign.name}”? Its professor list and email history will be removed from this app. Emails already sent stay sent.`)) return;
    await api(`/api/campaigns/${id}`, { method: "DELETE" });
    location.hash = "#/campaigns";
  });
  document.getElementById("add-professor").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api(`/api/campaigns/${id}/professors`, { method: "POST", body: formValues(event.target) });
      renderCampaign(id);
    } catch (error) {
      document.getElementById("add-error").textContent = error.message;
    }
  });
}

function emptyProfessors(campaign) {
  const text = campaign.status === "running"
    ? "Searching for professors. The first ones show up here within a minute."
    : "Start the campaign to find professors.";
  return `<div class="empty-state">${campaign.status === "running" ? '<div class="spinner" aria-hidden="true"></div>' : ""}<p>${text}</p></div>`;
}

function professorRow(professor) {
  const papers = professor.papers.map((p) => `<li>${p.url ? `<a href="${escapeHtml(p.url)}" target="_blank" rel="noopener">${escapeHtml(p.title)}</a>` : escapeHtml(p.title)}${p.year ? ` (${p.year})` : ""}</li>`).join("");
  const canStop = !["replied", "bounced", "stopped", "skipped"].includes(professor.status);
  return `<details class="prof" data-id="${professor.id}" ${openRows.has(String(professor.id)) ? "open" : ""}>
    <summary>
      <div class="who"><strong>${escapeHtml(professor.name)}</strong><span>${escapeHtml(professor.title || professor.topics.slice(0, 2).join(", "))}</span></div>
      <div class="where">${escapeHtml(professor.university)}${professor.email ? `<br>${escapeHtml(professor.email)}` : ""}</div>
      ${chip(STATUS, professor.status)}
    </summary>
    <div class="prof-body">
      ${professor.note ? `<p class="${professor.status === "failed" ? "field-error" : "muted"}">${escapeHtml(professor.note)}</p>` : ""}
      <dl class="facts">
        ${professor.department ? `<dt>Department</dt><dd>${escapeHtml(professor.department)}</dd>` : ""}
        ${professor.research_summary ? `<dt>Research</dt><dd>${escapeHtml(professor.research_summary)}</dd>` : ""}
        ${papers ? `<dt>Recent papers</dt><dd><ul>${papers}</ul></dd>` : ""}
        ${professor.email_source ? `<dt>Where the email was found</dt><dd><a href="${escapeHtml(professor.email_source)}" target="_blank" rel="noopener">${escapeHtml(professor.email_source)}</a></dd>` : ""}
      </dl>
      ${professor.messages.map(messagePreview).join("")}
      <div class="row">
        ${["contacted", "finished"].includes(professor.status) ? `<button class="button button-ghost button-small" data-prof-action="replied" data-id="${professor.id}">Mark as replied</button>` : ""}
        ${professor.status === "failed" ? `<button class="button button-ghost button-small" data-prof-action="retry" data-id="${professor.id}">Try again</button>` : ""}
        ${canStop ? `<button class="button button-danger button-small" data-prof-action="stop" data-id="${professor.id}">Don't contact</button>` : ""}
      </div>
    </div>
  </details>`;
}

function messagePreview(message) {
  const kind = message.step === 0 ? "First email" : `Follow-up ${message.step}`;
  const when = {
    sent: `Sent ${formatTime(message.sent_at)} to ${message.sent_to}`,
    scheduled: `Scheduled for ${formatTime(message.due_at)}`,
    cancelled: "Cancelled",
    failed: "Failed",
  }[message.status];
  const body = message.body
    ? `<pre>${escapeHtml(message.body)}</pre>`
    : `<p class="muted">Written just before it's sent, so it can mention how long it has been.</p>`;
  return `<div class="email-preview">
    <p class="small"><strong>${kind}</strong> · <span class="muted">${escapeHtml(when)}</span></p>
    ${message.subject ? `<p><strong>${escapeHtml(message.subject)}</strong></p>` : ""}
    ${body}
    ${message.error ? `<p class="field-error">Last attempt: ${escapeHtml(message.error)}</p>` : ""}
  </div>`;
}

// New campaign -------------------------------------------------------------

async function renderNewCampaign() {
  main.innerHTML = `<div class="page-head"><div><h1>New campaign</h1>
      <p class="lead">Pick where to look and what to look for. Nothing is sent until you start the campaign.</p></div></div>
    <form id="campaign-form" novalidate>
      <section class="form-section">
        <div class="intro"><h3>Where and what</h3><p>Use full university names. Fields can be broad (Machine learning) or narrow (Protein folding).</p></div>
        <div class="fields">
          <div class="field"><label class="label" for="name">Campaign name</label><input class="input" id="name" name="name" placeholder="NLP professors, fall 2026" required></div>
          <div class="field"><label class="label" for="universities">Universities, one per line</label>
            <textarea class="textarea" id="universities" name="universities" placeholder="University of Toronto&#10;ETH Zurich&#10;University of Michigan"></textarea></div>
          <div class="field"><label class="label" for="fields">Research fields, one per line</label>
            <textarea class="textarea" id="fields" name="fields" placeholder="Natural language processing&#10;Computational linguistics"></textarea></div>
        </div>
      </section>
      <section class="form-section">
        <div class="intro"><h3>Who to email</h3><p>Mid-career professors answer students more often than the most famous names in a field.</p></div>
        <div class="fields">
          <div class="field"><span class="label" id="seniority-label">Prioritize</span>
            ${segmented("seniority", "Prioritize", [["mid_career", "Mid-career professors"], ["most_cited", "Most cited"]], "mid_career")}</div>
          <div class="field"><label class="label" for="per_university">Professors to email per university</label>
            <input class="input num" id="per_university" name="per_university" type="number" min="1" max="25" value="5" style="max-width:10rem"></div>
        </div>
      </section>
      <section class="form-section">
        <div class="intro"><h3>Follow-ups</h3><p>Follow-ups reply in the same thread and stop as soon as a professor answers.</p></div>
        <div class="fields">
          <div class="field"><span class="label">Number of follow-ups</span>
            ${segmented("follow_ups", "Number of follow-ups", [[0, "None"], [1, "1"], [2, "2"], [3, "3"]], 2)}</div>
          <div class="field"><label class="label" for="follow_up_days">Days between emails</label>
            <input class="input num" id="follow_up_days" name="follow_up_days" type="number" min="2" max="30" value="6" style="max-width:10rem"></div>
          <div class="field"><label class="label" for="pitch">Notes for this campaign (optional)</label>
            <textarea class="textarea" id="pitch" name="pitch" placeholder="For example: mention I can visit in the summer, or I can work remotely."></textarea>
            <p class="hint">Claude uses these notes when it writes each email.</p></div>
        </div>
      </section>
      <div class="form-actions">
        <button class="button button-primary" type="submit">Create campaign</button>
        <a class="button button-ghost" href="#/campaigns">Cancel</a>
        <p class="field-error" id="form-error" role="alert"></p>
      </div>
    </form>`;
  document.getElementById("campaign-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.submitter;
    button.disabled = true;
    try {
      const { id } = await api("/api/campaigns", { method: "POST", body: formValues(event.target) });
      location.hash = `#/campaigns/${id}`;
    } catch (error) {
      document.getElementById("form-error").textContent = error.message;
      button.disabled = false;
    }
  });
}

// Settings -----------------------------------------------------------------

const TEXT_FIELDS = [
  ["profile_name", "Your full name", "input", "Used in the From line and the signature."],
  ["profile_status", "Where you are now", "input", "For example: Second-year computer science student at the University of Tashkent."],
  ["profile_background", "Background", "textarea", "Courses, projects, skills, papers. Claude only uses facts you put here, so be specific."],
  ["research_title", "Research idea, in one line", "input", ""],
  ["research_summary", "Research idea, in a paragraph", "textarea", "The question, why it matters, and how you would approach it."],
  ["ask", "What you're asking for", "textarea", "For example: a professor to supervise the project and co-author the paper, with a short call each week."],
  ["cv_url", "CV link (optional)", "input", "A public Google Drive or website link."],
  ["signature", "Signature", "textarea", "How each email ends. Leave it empty to sign with your name."],
];

async function renderSettings({ showMissing = false } = {}) {
  const { settings, missing: allMissing } = await api("/api/settings");
  const missing = showMissing ? allMissing : [];
  const field = ([key, label, kind, hint]) => `<div class="field">
    <label class="label" for="${key}">${label}</label>
    ${kind === "textarea"
      ? `<textarea class="textarea" id="${key}" name="${key}" ${missing.includes(key) ? 'aria-invalid="true"' : ""}>${escapeHtml(settings[key])}</textarea>`
      : `<input class="input" id="${key}" name="${key}" value="${escapeHtml(settings[key])}" ${missing.includes(key) ? 'aria-invalid="true"' : ""}>`}
    ${hint ? `<p class="hint">${hint}</p>` : ""}</div>`;

  main.innerHTML = `<div class="page-head"><div><h1>Settings</h1>
      <p class="lead">Everything stays on this computer, in outreach.db next to the app.</p></div></div>
    <form id="settings-form">
      <section class="form-section">
        <div class="intro"><h3>About you</h3><p>The emails are written from these facts. Anything not here won't be claimed.</p></div>
        <div class="fields">${TEXT_FIELDS.slice(0, 3).map(field).join("")}</div>
      </section>
      <section class="form-section">
        <div class="intro"><h3>Your research</h3><p>Professors are scored on how well their work fits this idea. Weak fits are skipped.</p></div>
        <div class="fields">${TEXT_FIELDS.slice(3).map(field).join("")}</div>
      </section>
      <section class="form-section">
        <div class="intro"><h3>Gmail</h3><p>Turn on 2-Step Verification, then create an app password at myaccount.google.com/apppasswords. Your normal password won't work.</p></div>
        <div class="fields">
          <div class="field"><label class="label" for="gmail_address">Gmail address</label>
            <input class="input" id="gmail_address" name="gmail_address" type="email" autocomplete="email" value="${escapeHtml(settings.gmail_address)}"></div>
          ${secretField("gmail_app_password", "App password", "16 letters. Spaces are fine.", settings.gmail_app_password_preview, "current-password")}
          <div class="row"><button type="button" class="button button-ghost button-small" id="check-gmail">Check Gmail connection</button><span id="gmail-result" role="status" class="small"></span></div>
        </div>
      </section>
      <section class="form-section">
        <div class="intro"><h3>Model and API keys</h3><p>The model checks each professor on the web and writes the emails. With Claude Opus 5.5, each professor costs roughly 10 to 30 cents. With GLM 5.3 Flash, about 1 to 3 cents.</p></div>
        <div class="fields">
          <div class="field"><span class="label">Model</span>
            ${segmented("ai_model", "Model", [["claude-opus-5.5", "Claude Opus 5.5"], ["glm-5.3-flash", "GLM 5.3 Flash"]], settings.ai_model)}
            <p class="hint">GLM 5.3 Flash costs about a hundredth as much per word but writes less carefully, and it needs an OpenRouter key. Claude Opus 5.5 works with either key.</p></div>
          ${secretField("anthropic_api_key", "Claude API key", "From platform.claude.com. Leave empty if you've set ANTHROPIC_API_KEY or run ant auth login.", settings.anthropic_api_key_preview)}
          ${secretField("openrouter_api_key", "OpenRouter API key", "Use this instead of a Claude API key. From openrouter.ai/keys. If both are set, the Claude API key is used.", settings.openrouter_api_key_preview)}
          ${secretField("openalex_api_key", "OpenAlex API key (optional)", "Free at openalex.org/settings/api. Without one, searches share a small daily limit.", settings.openalex_api_key_preview)}
        </div>
      </section>
      <section class="form-section">
        <div class="intro"><h3>Sending</h3><p>Test mode sends every email to your own inbox, labeled with the professor's address. Switch to live once the emails look right.</p></div>
        <div class="fields">
          <div class="field"><span class="label">Mode</span>${segmented("test_mode", "Mode", [["1", "Test mode"], ["0", "Live"]], settings.test_mode)}</div>
          <div class="field-pair">
            <div class="field"><label class="label" for="daily_cap">Emails per day, at most</label><input class="input num" id="daily_cap" name="daily_cap" type="number" min="1" max="100" value="${escapeHtml(settings.daily_cap)}"></div>
            <div class="field"><label class="label" for="min_gap_minutes">Minutes between emails</label><input class="input num" id="min_gap_minutes" name="min_gap_minutes" type="number" min="1" max="120" value="${escapeHtml(settings.min_gap_minutes)}"></div>
            <div class="field"><label class="label" for="window_start_hour">Send from (hour)</label><input class="input num" id="window_start_hour" name="window_start_hour" type="number" min="0" max="23" value="${escapeHtml(settings.window_start_hour)}"></div>
            <div class="field"><label class="label" for="window_end_hour">Until (hour)</label><input class="input num" id="window_end_hour" name="window_end_hour" type="number" min="1" max="24" value="${escapeHtml(settings.window_end_hour)}"></div>
          </div>
          <p class="hint">Emails go out Monday to Friday only, in this computer's time zone. The app must be running to send.</p>
        </div>
      </section>
      <div class="form-actions">
        <button class="button button-primary" type="submit">Save settings</button>
        <span id="save-result" role="status" class="small"></span>
      </div>
    </form>`;

  wirePasswordToggles(main);
  wireSecretFields(main);
  const form = document.getElementById("settings-form");
  const save = async () => {
    const saved = await api("/api/settings", { method: "PUT", body: formValues(form) });
    showSavedSecrets(form, saved.settings);
  };
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = document.getElementById("save-result");
    try {
      await save();
      await renderSettings({ showMissing: true });
      document.getElementById("save-result").textContent = "Settings saved.";
      refreshShell();
    } catch (error) {
      result.textContent = `Settings weren't saved: ${error.message}`;
    }
  });
  document.getElementById("check-gmail").addEventListener("click", async (event) => {
    const result = document.getElementById("gmail-result");
    event.target.disabled = true;
    result.textContent = "Checking...";
    try {
      await save();
      await api("/api/settings/check-gmail", { method: "POST" });
      result.className = "small";
      result.style.color = "var(--good-ink)";
      result.textContent = "Connected. Sending and reply checks will work.";
    } catch (error) {
      result.style.color = "var(--bad-ink)";
      result.textContent = error.message;
    } finally {
      event.target.disabled = false;
    }
  });
}

// Activity -----------------------------------------------------------------

async function renderActivity() {
  const { activity } = await api("/api/activity");
  main.innerHTML = `<div class="page-head"><div><h1>Activity</h1><p class="lead">What the app has done, newest first.</p></div></div>
    ${activity.length
      ? `<ul class="activity">${activity.map((entry) => `<li><time datetime="${entry.created_at}">${formatTime(entry.created_at)}</time><span class="${entry.level}">${escapeHtml(entry.text)}</span></li>`).join("")}</ul>`
      : `<div class="empty-state"><p>Nothing yet. Start a campaign and its progress shows up here.</p></div>`}`;
}

window.addEventListener("hashchange", route);
route();
