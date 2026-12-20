/**
 * Adeet AI Transparent Overlay & IPC Bridge Architecture (/src/agent/overlay.js)
 * Phase 4 Foundation: Strict separation from Bar UI, click-through invariant,
 * multi-display awareness, and validated channel dispatch:
 * - overlay:draw
 * - overlay:clear
 * - agent:cursor-state
 * - agent:cursor-move
 */
(function (root) {
  'use strict';

  const ALLOWED_CHANNELS = new Set([
    'overlay:draw',
    'overlay:clear',
    'agent:cursor-state',
    'agent:cursor-move',
  ]);

  const ALLOWED_DRAW_KINDS = new Set([
    'cursor_only',
    'highlight',
    'pen_trail',
    'clear',
  ]);

  function validateChannelPayload(channel, payload) {
    if (!ALLOWED_CHANNELS.has(channel)) {
      throw new Error(`Rejected unauthorized overlay channel: ${channel}`);
    }
    const clean = payload && typeof payload === 'object' ? { ...payload } : {};
    if (channel === 'agent:cursor-move') {
      const x = Number(clean.x);
      const y = Number(clean.y);
      if (!Number.isFinite(x) || !Number.isFinite(y)) {
        throw new Error('agent:cursor-move requires finite numeric (x, y) coordinates.');
      }
      clean.x = Math.round(x);
      clean.y = Math.round(y);
      if (clean.duration_ms !== undefined) {
        clean.duration_ms = Math.max(0, Math.min(2000, Math.round(Number(clean.duration_ms) || 700)));
      }
    }
    if (channel === 'overlay:draw') {
      const kind = String(clean.kind || 'cursor_only').toLowerCase();
      if (!ALLOWED_DRAW_KINDS.has(kind)) {
        throw new Error(`Unsupported overlay:draw kind '${kind}' in current phase.`);
      }
      clean.kind = kind;
    }
    return clean;
  }

  class AdeetOverlayBridgeClient {
    constructor() {
      this._qtBridge = null;
      this._readyPromise = null;
    }

    initQtBridge() {
      if (this._readyPromise) return this._readyPromise;
      this._readyPromise = new Promise((resolve) => {
        if (typeof root.QWebChannel === 'function' && root.qt && root.qt.webChannelTransport) {
          try {
            new root.QWebChannel(root.qt.webChannelTransport, (channel) => {
              this._qtBridge = channel.objects && channel.objects.adeetBridge ? channel.objects.adeetBridge : null;
              resolve(this._qtBridge);
            });
            return;
          } catch (_) {}
        }
        resolve(null);
      });
      return this._readyPromise;
    }

    async send(channel, rawPayload = {}) {
      const payload = validateChannelPayload(channel, rawPayload);
      const bridge = await this.initQtBridge();
      if (bridge && typeof bridge.dispatchChannel === 'function') {
        try {
          const resStr = await new Promise((resolve) => {
            bridge.dispatchChannel(channel, JSON.stringify(payload), (out) => resolve(out));
          });
          if (typeof resStr === 'string' && resStr) {
            return JSON.parse(resStr);
          }
        } catch (_) {}
      }

      const routeMap = {
        'overlay:draw': '/api/overlay/draw',
        'overlay:clear': '/api/overlay/clear',
        'agent:cursor-state': '/api/agent/cursor-state',
        'agent:cursor-move': '/api/agent/cursor-move',
      };
      const url = routeMap[channel];
      const resp = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Adeet-Client': 'desktop-bar',
        },
        body: JSON.stringify(payload),
      });
      return resp.json().catch(() => ({ status: resp.ok ? 'success' : 'error', http_status: resp.status }));
    }

    async draw(payload = {}) {
      return this.send('overlay:draw', payload);
    }

    async clear() {
      return this.send('overlay:clear', {});
    }
  }

  root.AdeetAgentBridge = new AdeetOverlayBridgeClient();
  root.AdeetOverlayHelpers = {
    ALLOWED_CHANNELS,
    validateChannelPayload,
  };
})(typeof window !== 'undefined' ? window : globalThis);
