const form = document.getElementById('ask-form');
const queryInput = document.getElementById('query-input');
const modeSelect = document.getElementById('mode-select');
const roleSelect = document.getElementById('role-select');
const statusPill = document.getElementById('status-pill');
const guardrailBanner = document.getElementById('guardrail-banner');
const answerBody = document.getElementById('answer-body');
const citationsBar = document.getElementById('citations-bar');
const citationChips = document.getElementById('citation-chips');
const feedbackBar = document.getElementById('feedback-bar');
const fbUp = document.getElementById('fb-up');
const fbDown = document.getElementById('fb-down');
const feedbackStatus = document.getElementById('feedback-status');
const sourcesCount = document.getElementById('sources-count');
const sourcesList = document.getElementById('sources-list');

let currentRequestId = null;
let currentQuery = '';
let currentChunkIds = [];

function clearElement(el) {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

function renderSources(sources) {
  clearElement(sourcesList);
  sourcesCount.textContent = `${sources.length} chunk${sources.length === 1 ? '' : 's'}`;
  currentChunkIds = sources.map((s) => s.chunk_id);

  for (const src of sources) {
    const li = document.createElement('li');
    li.className = 'source-card';
    li.id = `source-${src.chunk_id}`;

    const topRow = document.createElement('div');
    topRow.className = 'source-title-row';

    const titleEl = document.createElement('h3');
    titleEl.className = 'source-title';
    titleEl.textContent = `${src.title} — ${src.section || 'Overview'}`;

    const badgeEl = document.createElement('span');
    badgeEl.className = 'status-pill';
    badgeEl.textContent = `${src.chunk_id} (${src.version})`;

    topRow.appendChild(titleEl);
    topRow.appendChild(badgeEl);

    const metaEl = document.createElement('div');
    metaEl.className = 'source-meta';
    const kw = src.stages?.keyword?.rank ?? '-';
    const dn = src.stages?.dense?.rank ?? '-';
    const fs = src.stages?.fused?.rank ?? '-';
    const rr = src.stages?.rerank?.rank ?? '-';
    metaEl.textContent = `URL: ${src.source_url} | Roles: ${src.allowed_roles.join(', ')} | Stage ranks kw:${kw} dense:${dn} fused:${fs} rerank:${rr}`;

    const snippetEl = document.createElement('p');
    snippetEl.className = 'source-snippet';
    snippetEl.textContent = src.content;

    li.appendChild(topRow);
    li.appendChild(metaEl);
    li.appendChild(snippetEl);
    sourcesList.appendChild(li);
  }
}

function renderCitations(citations) {
  clearElement(citationChips);
  if (!citations || citations.length === 0) {
    citationsBar.hidden = true;
    return;
  }
  citationsBar.hidden = false;
  for (const cite of citations) {
    const link = document.createElement('a');
    link.className = 'citation-chip';
    link.href = `#source-${cite.chunk_id}`;
    link.textContent = `[${cite.chunk_id}] ${cite.title}`;
    link.addEventListener('click', () => {
      document.querySelectorAll('.source-card.highlighted').forEach((n) => n.classList.remove('highlighted'));
      const target = document.getElementById(`source-${cite.chunk_id}`);
      if (target) {
        target.classList.add('highlighted');
      }
    });
    citationChips.appendChild(link);
  }
}

async function sendFeedback(rating) {
  if (!currentRequestId) return;
  fbUp.setAttribute('aria-pressed', String(rating === 'up'));
  fbDown.setAttribute('aria-pressed', String(rating === 'down'));
  feedbackStatus.textContent = 'Saving...';

  const res = await fetch('/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      request_id: currentRequestId,
      query: currentQuery,
      rating,
      selected_chunk_ids: currentChunkIds,
    }),
  });
  feedbackStatus.textContent = res.ok ? 'Feedback recorded.' : 'Failed to save feedback.';
}

fbUp.addEventListener('click', () => sendFeedback('up'));
fbDown.addEventListener('click', () => sendFeedback('down'));

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    statusPill.textContent = 'Enter a query';
    return;
  }

  currentQuery = query;
  currentRequestId = null;
  statusPill.textContent = 'Streaming...';
  guardrailBanner.hidden = true;
  guardrailBanner.textContent = '';
  answerBody.textContent = '';
  citationsBar.hidden = true;
  feedbackBar.hidden = true;
  fbUp.setAttribute('aria-pressed', 'false');
  fbDown.setAttribute('aria-pressed', 'false');
  feedbackStatus.textContent = '';

  const roles = roleSelect.value.split(',').map((r) => r.trim()).filter(Boolean);

  try {
    const resp = await fetch('/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        query,
        top_k: 5,
        mode: modeSelect.value,
        roles,
        stream: true,
      }),
    });

    if (!resp.ok || !resp.body) {
      const errText = await resp.text();
      statusPill.textContent = `Error ${resp.status}`;
      answerBody.textContent = errText;
      return;
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split('\n\n');
      buffer = frames.pop() || '';

      for (const frame of frames) {
        const lines = frame.split('\n');
        let evt = 'message';
        let dataLine = '';
        for (const line of lines) {
          if (line.startsWith('event:')) evt = line.slice(6).trim();
          if (line.startsWith('data:')) dataLine += line.slice(5).trim();
        }
        if (!dataLine) continue;
        const data = JSON.parse(dataLine);

        if (evt === 'sources') {
          currentRequestId = data.request_id;
          renderSources(data.sources || []);
          const banners = [];
          for (const c of data.conflicts || []) banners.push(c.message);
          if (data.injection_warnings && data.injection_warnings.length > 0) {
            banners.push(`Sanitized suspicious directives in retrieved docs (${data.injection_warnings.join(', ')}).`);
          }
          if (banners.length > 0) {
            guardrailBanner.hidden = false;
            guardrailBanner.textContent = banners.join(' ');
          }
        } else if (evt === 'token') {
          answerBody.textContent += data.delta || '';
        } else if (evt === 'done') {
          currentRequestId = data.request_id;
          answerBody.textContent = data.answer || '';
          statusPill.textContent = data.status;
          renderCitations(data.citations || []);
          feedbackBar.hidden = false;
        } else if (evt === 'error') {
          statusPill.textContent = 'Blocked';
          answerBody.textContent = data.detail || 'Request blocked by input guardrail.';
        }
      }
    }
  } catch (err) {
    statusPill.textContent = 'Network Error';
    answerBody.textContent = String(err);
  }
});
