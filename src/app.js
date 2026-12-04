// Application controller for Infinite Citadel.
// Zero innerHTML usage: all text rendered via textContent.
import { createDungeonViewer } from './viewer3d.js';
import { chamberNode } from './dungeon-graph.js';
import { claimUrl, relativeTime, slotLabel, watchActivity } from './activity.js';
import { createPresenceController } from './presence.js';
import { makeReplay, replayFrame } from './replay.js';

const stageEl = document.getElementById('stage');
const plateLayer = document.getElementById('plate-layer');
const inspectorEl = document.getElementById('inspector');
const listEl = document.getElementById('chamber-list');
const creditsEl = document.getElementById('credits-list');
const statsEl = document.getElementById('citadel-stats');
const tierFilterEl = document.getElementById('tier-filter');

const modeIsoBtn = document.getElementById('mode-iso');
const modeOrbitBtn = document.getElementById('mode-orbit');
const modeOverviewBtn = document.getElementById('mode-overview');
const modeCrawlBtn = document.getElementById('mode-crawl');
const autoTourBtn = document.getElementById('auto-tour');
const crawlControlsEl = document.getElementById('crawl-controls');
const lightingBtn = document.getElementById('lighting-toggle');
const tourBannerEl = document.getElementById('tour-banner');

const liveToggle = document.getElementById('live-toggle');
const liveStatusEl = document.getElementById('live-status');
const presenceToggle = document.getElementById('presence-toggle');
const replayBarEl = document.getElementById('replay-bar');
const replayRangeEl = document.getElementById('replay-range');
const replayPlayBtn = document.getElementById('replay-play');
const replayCaptionEl = document.getElementById('replay-caption');

let indexData = null;
let liveMap = new Map();
let lightingMode = 'torchlight';
let tourActive = false;
let replayData = null;
let replayPlaying = false;
let replayTimer = null;

function contributorHref(handle, projectSlug = 'infinite-citadel') {
  const h = String(handle || '').trim();
  if (h.startsWith('@') && h.length > 1) return `https://github.com/${encodeURIComponent(h.slice(1))}`;
  if (h) return `https://loopfunder.com/help-build/${projectSlug}/by/${encodeURIComponent(h)}`;
  return `https://loopfunder.com/help-build/${projectSlug}`;
}

function makeLink(href, text, className = '', external = true) {
  const a = document.createElement('a');
  if (className) a.className = className;
  a.href = href;
  a.textContent = text;
  if (external) {
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
  }
  return a;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function syncModeButtons(activeMode, isOverview = false) {
  modeIsoBtn.classList.toggle('is-active', activeMode === 'isometric' && !isOverview);
  modeOrbitBtn.classList.toggle('is-active', activeMode === 'orbit' && !isOverview);
  modeOverviewBtn.classList.toggle('is-active', isOverview);
  modeCrawlBtn.classList.toggle('is-active', activeMode === 'crawl');
  crawlControlsEl.hidden = activeMode !== 'crawl';
}

const viewer = createDungeonViewer({
  container: stageEl,
  plateLayer,
  onSelect: (id) => selectChamber(id, { push: true }),
  onModeChange: (nextMode) => syncModeButtons(nextMode, false),
  onTourStatus: (running, label) => {
    tourActive = running;
    autoTourBtn.classList.toggle('is-active', running);
    autoTourBtn.textContent = running ? 'Stop Tour' : 'Auto-Tour';
    tourBannerEl.hidden = !running || !label;
    if (label) tourBannerEl.textContent = `Auto-Tour · ${label}`;
  },
});

function selectChamber(id, { frame = false, push = false } = {}) {
  const item = indexData?.items.find((it) => it.id === id);
  if (!item) return false;
  const hash = `#${id}`;
  if (push && window.location.hash !== hash) window.history.pushState(null, '', hash);
  viewer.selectItem(id);
  if (frame) viewer.focusChamber(id);
  renderInspector(item);
  return true;
}

function selectDefaultChamber() {
  const first = indexData.items.find((item) => item.built) ?? indexData.items[0];
  if (first) selectChamber(first.id);
}

function restoreChamberFromHash() {
  return selectChamber(window.location.hash.slice(1), { frame: true });
}

window.addEventListener('hashchange', () => {
  if (!indexData) return;
  if (window.location.hash) {
    restoreChamberFromHash();
  } else {
    viewer.focusPreset('isometric');
    selectDefaultChamber();
  }
});

function renderInspector(item) {
  inspectorEl.replaceChildren();
  const title = item.part?.title ?? item.title;
  const node = chamberNode(item.id);
  const wingText = node ? `${node.wing.toUpperCase()} · ${node.tierLabel.toUpperCase()}` : 'DUNGEON WING';

  const head = el('div', 'insp-head');
  head.append(
    el('span', 'insp-id', `${item.id.toUpperCase()} · ${wingText}`),
    el('span', `badge badge-${item.tier}`, item.tier),
  );
  inspectorEl.appendChild(head);
  inspectorEl.appendChild(el('h3', 'insp-title', title));

  if (item.preview) {
    const img = document.createElement('img');
    img.className = 'insp-preview';
    img.src = item.preview;
    img.alt = `${title} blueprint preview`;
    inspectorEl.appendChild(img);
  }

  inspectorEl.appendChild(el('p', 'insp-summary', item.part?.note ?? item.detail.summary));

  const meta = el('dl', 'insp-meta');
  const addRow = (k, v) => {
    meta.append(el('dt', '', k), el('dd', '', v));
  };

  if (node) {
    addRow('Dungeon wing', `${node.wing} (${node.tierLabel})`);
    addRow('Doorway portals', node.portals.join(' · ') || 'N · S · E · W');
    const neighborTitles = node.links
      .map((nbId) => {
        const nb = indexData?.items.find((x) => x.id === nbId);
        return nb ? `${nbId.toUpperCase()} ${nb.title}` : nbId.toUpperCase();
      })
      .join(', ');
    if (neighborTitles) addRow('Connected to', neighborTitles);
  }

  addRow('Effort', `${item.detail.effort.model} effort (~${item.detail.effort.minutes} min)`);
  if (item.built && item.geometry) {
    const maker = item.builder || 'contributor';
    const makerDd = el('dd', '');
    makerDd.appendChild(makeLink(contributorHref(maker, 'infinite-citadel'), maker, 'credit-link'));
    meta.append(el('dt', '', 'Architect'), makerDd);
    addRow('Vault height', `${item.geometry.height_m} m`);
    addRow('Geometry', `${item.geometry.triangles.toLocaleString()} tris · ${item.geometry.materials} PBR mats`);
    addRow('Bundle size', `${(item.part.total_bytes / 1024).toFixed(1)} KB (${item.part.licence})`);
  } else {
    const liveRow = liveMap.get(item.id);
    if (liveRow) addRow('Desk status', slotLabel(liveRow));
    addRow('Chamber envelope', '29 × 29 m socket · flush doorway portals');
  }
  inspectorEl.appendChild(meta);

  const actions = el('div', 'insp-actions');
  const focusBtn = el('button', 'btn', 'Frame chamber');
  focusBtn.type = 'button';
  focusBtn.addEventListener('click', () => viewer.focusChamber(item.id));
  actions.appendChild(focusBtn);

  if (!item.built) {
    const claim = document.createElement('a');
    claim.className = 'btn btn-primary';
    claim.href = claimUrl(item.id);
    claim.target = '_blank';
    claim.rel = 'noopener noreferrer';
    claim.textContent = 'Claim chamber ticket';
    actions.appendChild(claim);
  }
  inspectorEl.appendChild(actions);

  const needsHead = el('h4', 'insp-sub', 'Chamber requirements');
  const ul = el('ul', 'insp-needs');
  for (const n of item.detail.needs) {
    ul.appendChild(el('li', '', n));
  }
  inspectorEl.append(needsHead, ul);
}

function renderList() {
  if (!indexData) return;
  const filter = tierFilterEl.value;
  listEl.replaceChildren();
  for (const item of indexData.items) {
    if (filter === 'built' && !item.built) continue;
    if (filter === 'open' && item.built) continue;
    if (['starter', 'standard', 'showcase'].includes(filter) && item.tier !== filter) continue;

    const node = chamberNode(item.id);
    const card = el('button', `plot-card ${item.built ? 'is-built' : 'is-open'}`);
    card.type = 'button';
    const top = el('div', 'card-top');
    top.append(
      el('span', 'card-id', `${item.id.toUpperCase()}${node ? ` · ${node.wing}` : ''}`),
      el('span', `badge badge-${item.tier}`, item.tier),
    );
    card.appendChild(top);
    card.appendChild(el('div', 'card-title', item.part?.title ?? item.title));
    const subText = item.built
      ? `${item.builder} · ${item.geometry?.height_m ?? 0} m · ${(item.geometry?.triangles ?? 0).toLocaleString()} tris`
      : `${node?.tierLabel ?? 'Main Nave'} · ${node?.portals.join('/') || 'N/S/E/W'} portals`;
    card.appendChild(el('div', 'card-sub', subText));
    const liveRow = liveMap.get(item.id);
    if (!item.built && liveRow) {
      card.appendChild(el('div', 'card-live', slotLabel(liveRow)));
    }
    card.addEventListener('click', () => {
      selectChamber(item.id, { frame: true, push: true });
    });
    listEl.appendChild(card);
  }
}

function renderCredits() {
  creditsEl.replaceChildren();
  const entries = indexData.credits ?? [];
  if (!entries.length) {
    creditsEl.appendChild(el('li', 'credit-row', 'Claim any open chamber socket to appear in the Citadel Builders roster.'));
    return;
  }
  for (const entry of entries) {
    const li = el('li', 'credit-row');
    const strong = el('strong', '');
    strong.appendChild(makeLink(contributorHref(entry.handle, 'infinite-citadel'), entry.handle, 'credit-link'));
    li.append(strong, el('span', '', ' — '));
    const chambers = entry.chambers ?? entry.towers ?? [];
    chambers.forEach((c, idx) => {
      if (idx > 0) li.appendChild(el('span', '', ', '));
      const a = makeLink(`#${encodeURIComponent(c.id)}`, `${c.id.toUpperCase()} ${c.title}`, 'credit-piece-link', false);
      a.addEventListener('click', (e) => {
        e.preventDefault();
        selectChamber(c.id, { frame: true, push: true });
      });
      li.appendChild(a);
    });
    creditsEl.appendChild(li);
  }
}

function applyReplayStep(step) {
  if (!replayData) return;
  const frame = replayFrame(replayData, step);
  viewer.setVisibleIds(frame.ids);
  replayCaptionEl.textContent = frame.event
    ? `${step} / ${replayData.events.length} · ${frame.event.id.toUpperCase()} ${frame.event.title}`
    : `0 / ${replayData.events.length} · Abyssal dungeon wireframe`;
}

function setupReplay() {
  replayData = makeReplay(indexData.items);
  if (!replayData.events.length) return;
  replayBarEl.hidden = false;
  replayRangeEl.max = String(replayData.events.length);
  replayRangeEl.value = String(replayData.events.length);
  applyReplayStep(replayData.events.length);

  replayRangeEl.addEventListener('input', () => {
    replayPlaying = false;
    clearInterval(replayTimer);
    replayPlayBtn.textContent = 'Play build';
    applyReplayStep(Number(replayRangeEl.value));
  });

  replayPlayBtn.addEventListener('click', () => {
    if (replayPlaying) {
      replayPlaying = false;
      clearInterval(replayTimer);
      replayPlayBtn.textContent = 'Play build';
      return;
    }
    replayPlaying = true;
    replayPlayBtn.textContent = 'Pause';
    let cur = 0;
    replayRangeEl.value = '0';
    applyReplayStep(0);
    replayTimer = setInterval(() => {
      cur += 1;
      if (cur > replayData.events.length) {
        replayPlaying = false;
        clearInterval(replayTimer);
        replayPlayBtn.textContent = 'Play build';
        return;
      }
      replayRangeEl.value = String(cur);
      applyReplayStep(cur);
    }, 850);
  });
}

// Camera mode & preset controls
modeIsoBtn.addEventListener('click', () => {
  viewer.setMode('isometric');
  syncModeButtons('isometric', false);
});
modeOrbitBtn.addEventListener('click', () => {
  viewer.setMode('orbit');
  syncModeButtons('orbit', false);
});
modeOverviewBtn.addEventListener('click', () => {
  viewer.focusPreset('overview');
  syncModeButtons('orbit', true);
});
modeCrawlBtn.addEventListener('click', () => {
  viewer.setMode('crawl');
  syncModeButtons('crawl', false);
});
autoTourBtn.addEventListener('click', () => {
  viewer.setAutoTour(!tourActive);
});

for (const btn of document.querySelectorAll('[data-chamber]')) {
  btn.addEventListener('click', () => {
    selectChamber(btn.dataset.chamber, { frame: true, push: true });
  });
}

for (const btn of document.querySelectorAll('[data-step]')) {
  btn.addEventListener('click', () => {
    const [f, s] = btn.dataset.step.split(',').map(Number);
    viewer.stepWalk(f, s);
  });
}

lightingBtn.addEventListener('click', () => {
  lightingMode = lightingMode === 'torchlight' ? 'blueprint' : 'torchlight';
  viewer.setLightingMode(lightingMode);
  lightingBtn.textContent = lightingMode === 'blueprint' ? 'Torchlight' : 'Blueprint Light';
  lightingBtn.classList.toggle('is-active', lightingMode === 'blueprint');
});

tierFilterEl.addEventListener('change', renderList);

const activity = watchActivity({
  onUpdate(state) {
    liveMap = state.live;
    viewer.setLiveConstruction(liveMap);
    const latest = state.recent[0];
    liveStatusEl.textContent = latest
      ? `Live · ${latest.item_id.toUpperCase()} ${latest.kind} (${relativeTime(latest.at)})`
      : 'Live · connected to desk';
    renderList();
  },
  onOffline() {
    liveStatusEl.textContent = 'Live feed unavailable offline';
  },
});
liveToggle.addEventListener('change', () => {
  activity.setLive(liveToggle.checked);
  if (!liveToggle.checked) liveStatusEl.textContent = 'Live activity off';
});

const presence = createPresenceController({
  onChange(_peers, count) {
    liveStatusEl.textContent = count > 0 ? `${count} delving now` : 'Presence active';
  },
});
presenceToggle.addEventListener('change', () => presence.enable(presenceToggle.checked));

async function init() {
  const res = await fetch('./parts/index.json');
  indexData = await res.json();
  statsEl.textContent = `${indexData.counts.built} built chambers · ${indexData.counts.open} open sockets · 30 interlocking rooms across 3 dungeon tiers`;
  renderList();
  renderCredits();
  setupReplay();
  if (!restoreChamberFromHash()) selectDefaultChamber();
  await viewer.loadIndex(indexData);
  liveToggle.checked = true;
  activity.setLive(true);
}

init().catch((err) => {
  statsEl.textContent = `Could not load citadel index: ${err.message}`;
});
