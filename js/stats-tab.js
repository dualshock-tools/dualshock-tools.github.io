'use strict';

import { genCopyString } from './utils.js';

const CATEGORIES = ['usage', 'presses', 'errors', 'unconfirmed'];

const LIVE_INTERVAL_MS = 1000;

let session = 0; // bumped on hide, to discard answers of a previous controller
let source = null; // controller whose live statistics are polled
let timer = null;
let reading = false;

export function init_stats_tab() {
  // Polling stops by itself while the tab cannot be seen; these events resume it
  $('#stats-tab').on('shown.bs.tab', refresh_live);
  $(document).on('hidden.bs.modal', refresh_live);
  document.addEventListener('visibilitychange', refresh_live);
}

/**
 * Read the statistics and show the Stats tab, if the controller provides them.
 * The counters are read only once, as the firmware does not update them while in
 * use. Only the live statistics are polled, while the tab can be seen.
 */
export async function load_stats(controller) {
  const current = session;
  let items = null;
  try {
    items = await controller.getStatistics();
  } catch (error) {
    console.warn('Could not read statistics:', error);
  }
  if (current !== session || !items) return;

  render(items);
  $('#stats-tab').show();
  source = controller;
  refresh_live();
}

export function hide_stats() {
  session++;
  source = null;
  clearTimeout(timer);
  if ($('#stats-tab').hasClass('active')) $('#controller-tab').tab('show');
  $('#stats-tab').hide();
  render([]);
}

async function refresh_live() {
  clearTimeout(timer);
  if (!source || reading || !is_stats_visible()) return;

  const current = session;
  reading = true;
  try {
    const items = await source.getLiveStatistics();
    if (current === session) {
      for (const { id, value } of items) $(`[data-stat="${id}"]`).text(value);
    }
  } catch (error) {
    console.warn('Could not read live statistics:', error);
  } finally {
    reading = false;
  }
  // Also after a change of controller, so that the polling of the new one is not lost
  clearTimeout(timer);
  timer = setTimeout(refresh_live, LIVE_INTERVAL_MS);
}

function is_stats_visible() {
  return $('#stats-tab').hasClass('active')
    && document.visibilityState === 'visible'
    && !document.querySelector('.modal.show');
}

function render(items) {
  for (const category of CATEGORIES) {
    const entries = items.filter((item) => item.cat === category);
    const html = category === 'presses' ? press_bars_html(entries) : list_html(entries);
    $('#stats-' + category).html(html);
    $('#stats-card-' + category).toggle(html !== '');
  }
}

function list_html(items) {
  return items.map(({ id, key, value, copyable }) => {
    const text = String(value ?? '');
    return '<dt class="text-muted col-sm-4 col-md-6 col-xl-5">' + escape_html(key) + '</dt>'
      + '<dd class="col-sm-8 col-md-6 col-xl-7" style="text-align: right;"' + (id ? ` data-stat="${id}"` : '') + '>' + escape_html(text) + genCopyString(text, copyable) + '</dd>';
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
