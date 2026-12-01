'use strict';

import { l } from '../../translations.js';

/**
 * Adaptive trigger test: enables heavy resistance on one trigger at a time.
 * Never on both at once: squeezing both triggers against full resistance can
 * overload the controller's power management IC and kill the board.
 */
export class AdaptiveTest {
  static id = 'adaptive';
  static testName = 'Adaptive Trigger';
  static icon = 'fas fa-hand-pointer';

  constructor(host) {
    this.host = host;
    this.active = false;
  }

  content() {
    const instructions = l('Instructions');
    const pass = l('Pass');
    const fail = l('Fail');
    const adaptiveTestDesc = l('This test will enable heavy resistance on one trigger at a time, starting with L2.');
    const adaptiveInstructions = l('Press L2 to feel the trigger resistance, then switch to R2 and press it.');
    return `
      <p>${adaptiveTestDesc}</p>
      <p><strong>${instructions}:</strong> ${adaptiveInstructions}</p>
      <div class="d-flex gap-2 mt-3">
        <button type="button" class="btn btn-success" id="adaptive-pass-btn" onclick="markTestResult('adaptive', true)">
          <i class="fas fa-check me-1"></i><span>${pass}</span>
        </button>
        <button type="button" class="btn btn-danger" id="adaptive-fail-btn" onclick="markTestResult('adaptive', false)">
          <i class="fas fa-times me-1"></i><span>${fail}</span>
        </button>
        <div class="btn-group" role="group">
          <button type="button" class="btn btn-outline-primary active" id="adaptive-left-btn" onclick="quickTestAction('adaptive', 'testLeft')">L2</button>
          <button type="button" class="btn btn-outline-primary" id="adaptive-right-btn" onclick="quickTestAction('adaptive', 'testRight')">R2</button>
        </div>
      </div>
    `;
  }

  async start() {
    this.host.startIconAnimation('adaptive');
    this.active = true;
    await this._enable('left');
  }

  async testLeft() {
    if (!this.active) return;
    await this._enable('left');
  }

  async testRight() {
    if (!this.active) return;
    await this._enable('right');
  }

  async _enable(side) {
    document.getElementById('adaptive-left-btn')?.classList.toggle('active', side === 'left');
    document.getElementById('adaptive-right-btn')?.classList.toggle('active', side === 'right');
    await this.host.controller.setAdaptiveTriggerPreset({
      left: side === 'left' ? 'heavy' : 'off',
      right: side === 'right' ? 'heavy' : 'off',
    });
  }

  async stop() {
    this.host.stopIconAnimation('adaptive');
    // Only touch the hardware if the resistance was actually enabled
    if (!this.active) return;
    this.active = false;
    await this.host.controller.setAdaptiveTriggerPreset({ left: 'off', right: 'off' });
  }
}
