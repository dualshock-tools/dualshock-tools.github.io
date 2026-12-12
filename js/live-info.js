'use strict';

const INTERVAL_MS = 1000;

let source = null; // connected controller, whose values are polled
let timer = null;
let reading = false;

export function init_live_info() {
  // Polling stops by itself while the Info tab cannot be seen; these events resume it
  $('#info-tab').on('shown.bs.tab', refresh);
  $(document).on('hidden.bs.modal', refresh);
  document.addEventListener('visibilitychange', refresh);
}

export function start_live_info(controller) {
  source = controller;
  refresh();
}

export function stop_live_info() {
  source = null;
  clearTimeout(timer);
}

async function refresh() {
  clearTimeout(timer);
  if (!source || reading || !is_info_visible()) return;

  const controller = source;
  reading = true;
  try {
    const items = await controller.getLiveInfo();
    if (controller === source) {
      for (const { id, value } of items) $(`[data-live="${id}"]`).text(value);
    }
  } catch (error) {
    console.warn('Could not read live info:', error);
  } finally {
    reading = false;
  }
  // Also after a change of controller, so that the polling of the new one is not lost
  clearTimeout(timer);
  timer = setTimeout(refresh, INTERVAL_MS);
}

function is_info_visible() {
  return $('#info-tab').hasClass('active')
    && document.visibilityState === 'visible'
    && !document.querySelector('.modal.show');
}
