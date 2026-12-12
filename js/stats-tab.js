'use strict';

import { genCopyString } from './utils.js';

const CATEGORIES = ['usage', 'presses', 'errors'];

let session = 0; // bumped on hide, to discard answers of a previous controller

/**
 * Read the statistics and show the Stats tab, if the controller provides them.
 * They are read only once: the firmware does not update them while in use.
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
}

export function hide_stats() {
  session++;
  if ($('#stats-tab').hasClass('active')) $('#controller-tab').tab('show');
  $('#stats-tab').hide();
  render([]);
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
  return items.map(({ key, value, copyable }) => {
    const text = String(value ?? '');
    // Values are short: they take only the width they need, the label gets the rest
    return '<div class="col-12 d-flex gap-3">'
      + '<dt class="text-muted flex-grow-1">' + escape_html(key) + '</dt>'
      + '<dd class="flex-shrink-0 text-end">' + escape_html(text) + genCopyString(text, copyable) + '</dd>'
      + '</div>';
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
