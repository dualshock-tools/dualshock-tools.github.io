'use strict';

import { genCopyString } from './utils.js';

const REFRESH_INTERVAL_MS = 1000;
const CATEGORIES = ['usage', 'presses', 'errors', 'unconfirmed'];

let source = null;       // controller being polled, null when statistics are unavailable
let timer = null;
let session = 0;         // bumped on stop, to discard answers of a previous controller
let readingSession = null;
const rendered = {};     // last HTML written to each card

export function init_stats_tab() {
  // Polling stops by itself while the tab cannot be seen; these events resume it
  $('#stats-tab').on('shown.bs.tab', refresh_stats);
  $(document).on('hidden.bs.modal', refresh_stats);
  document.addEventListener('visibilitychange', refresh_stats);
}

/** Show the Stats tab and start polling, if the controller provides statistics */
export async function start_stats(controller) {
  stop_stats();
  const current = session;
  const items = await read(controller);
  if (current !== session || !items) return;

  source = controller;
  render(items);
  $('#stats-tab').show();
  schedule();
}

export function stop_stats() {
  session++;
  source = null;
  clearTimeout(timer);
  if ($('#stats-tab').hasClass('active')) $('#controller-tab').tab('show');
  $('#stats-tab').hide();
  render([]);
}

/** Read and render now, unless the tab cannot be seen or a read is already running */
export async function refresh_stats() {
  const current = session;
  if (!source || readingSession === current || !is_stats_visible()) return;

  clearTimeout(timer);
  readingSession = current;
  const items = await read(source);
  if (current !== session) return;

  readingSession = null;
  if (items) render(items);
  schedule();
}

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(refresh_stats, REFRESH_INTERVAL_MS);
}

function is_stats_visible() {
  return $('#stats-tab').hasClass('active')
    && document.visibilityState === 'visible'
    && !document.querySelector('.modal.show');
}

async function read(controller) {
  try {
    return await controller.getStatistics();
  } catch (error) {
    console.warn('Could not read statistics:', error);
    return null;
  }
}

function render(items) {
  for (const category of CATEGORIES) {
    const entries = items.filter((item) => item.cat === category);
    const html = category === 'presses' ? press_bars_html(entries) : list_html(entries);
    // Leave unchanged cards alone, so that selected text is not lost at every refresh
    if (rendered[category] === html) continue;

    rendered[category] = html;
    $('#stats-' + category).html(html);
    $('#stats-card-' + category).toggle(html !== '');
  }
}

function list_html(items) {
  return items.map(({ key, value, copyable }) => {
    const text = String(value ?? '');
    return '<dt class="text-muted col-sm-4 col-md-6 col-xl-5">' + escape_html(key) + '</dt>'
      + '<dd class="col-sm-8 col-md-6 col-xl-7" style="text-align: right;">' + escape_html(text) + genCopyString(text, copyable) + '</dd>';
  }).join('');
}

function escape_html(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Button/touchpad press counts as a sorted horizontal bar chart. Each row shows the
// label, a bar proportional to the largest count, and the count itself. Colors use
// Bootstrap CSS variables so the chart adapts to light/dark themes.
function press_bars_html(items) {
  const rows = items
    .map((item) => ({ label: item.key, count: Math.max(0, Number(item.value) || 0) }))
    .sort((a, b) => b.count - a.count);
  const max = Math.max(1, ...rows.map((row) => row.count));

  return rows.map(({ label, count }) => {
    const pct = Math.round((count / max) * 100);
    return '<div class="col-12 d-flex align-items-center" style="gap:0.5rem;margin-bottom:0.4rem;">'
      + '<span class="text-muted text-truncate" title="' + escape_html(label) + '" style="flex:0 0 8.75rem;min-width:8.75rem;">' + escape_html(label) + '</span>'
      + '<span style="flex:1 1 auto;height:0.9rem;background:var(--bs-secondary-bg);border:1px solid var(--bs-border-color);border-radius:0.25rem;overflow:hidden;">'
      + '<span style="display:block;height:100%;width:' + pct + '%;background:var(--bs-primary);"></span>'
      + '</span>'
      + '<span style="flex:0 0 auto;min-width:3.5rem;text-align:right;font-variant-numeric:tabular-nums;">' + count.toLocaleString() + '</span>'
      + '</div>';
  }).join('');
}
