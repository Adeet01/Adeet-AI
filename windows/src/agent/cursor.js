/**
 * Adeet AI Agent Cursor Controller (/src/agent/cursor.js)
 * Phase 4: Exact supplied SVG artwork + (5, 3) hotspot math in 32x32 viewBox,
 * Idle / Thinking / Clicking / Drawing / Working states, 600-800ms eased movement,
 * reduced-motion respect, and multi-display / bridge coordination.
 */
(function (root) {
  'use strict';

  const HOTSPOT_VIEWBOX = { x: 5, y: 3, viewBoxWidth: 32, viewBoxHeight: 32 };
  const RENDER_SIZE_PX = 64; // Matches supplied width="64" height="64" (2x viewBox)
  const HOTSPOT_OFFSET_PX = {
    x: (HOTSPOT_VIEWBOX.x / HOTSPOT_VIEWBOX.viewBoxWidth) * RENDER_SIZE_PX, // 10px
    y: (HOTSPOT_VIEWBOX.y / HOTSPOT_VIEWBOX.viewBoxHeight) * RENDER_SIZE_PX, // 6px
  };
  const VALID_STATES = new Set(['idle', 'thinking', 'clicking', 'drawing', 'working']);
  const DEFAULT_MOVE_DURATION_MS = 700; // Within 600-800ms spec

  class AdeetCursorController {
    constructor(options = {}) {
      this.assetBase = options.assetBase || '/static/assets/agent';
      this.visible = options.visible !== false;
      this.state = 'idle';
      this.label = 'Adeet';
      this.x = Number.isFinite(options.x) ? Math.round(options.x) : 240;
      this.y = Number.isFinite(options.y) ? Math.round(options.y) : 180;
      this.trail = [];
      this._listeners = new Set();
      this._rafId = null;
    }

    prefersReducedMotion() {
      try {
        return Boolean(root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches);
      } catch (_) {
        return false;
      }
    }

    getSvgAssetUrl(state = this.state) {
      return state === 'working'
        ? `${this.assetBase}/adeet-cursor-with-tag.svg`
        : `${this.assetBase}/adeet-cursor.svg`;
    }

    getHotspotOffset(scale = 2.0) {
      return {
        x: HOTSPOT_VIEWBOX.x * scale,
        y: HOTSPOT_VIEWBOX.y * scale,
      };
    }

    computeTopLeftForTarget(targetX, targetY, scale = 2.0) {
      const off = this.getHotspotOffset(scale);
      return {
        left: Math.round(Number(targetX) - off.x),
        top: Math.round(Number(targetY) - off.y),
      };
    }

    onChange(fn) {
      if (typeof fn === 'function') this._listeners.add(fn);
      return () => this._listeners.delete(fn);
    }

    _emit(payload = {}) {
      const snap = {
        visible: this.visible,
        state: this.state,
        label: this.label,
        x: Math.round(this.x),
        y: Math.round(this.y),
        hotspot: { ...HOTSPOT_VIEWBOX },
        hotspotOffsetPx: { ...HOTSPOT_OFFSET_PX },
        assetUrl: this.getSvgAssetUrl(this.state),
        trail: this.trail.slice(-36),
        ...payload,
      };
      this._listeners.forEach((fn) => {
        try { fn(snap); } catch (_) {}
      });
      return snap;
    }

    async setState(state, label) {
      const clean = VALID_STATES.has(String(state || '').toLowerCase())
        ? String(state).toLowerCase()
        : 'idle';
      this.state = clean;
      if (typeof label === 'string' && label.trim()) {
        this.label = label.trim().slice(0, 32);
      }
      if (clean !== 'drawing') {
        this.trail = [];
      }
      const snap = this._emit({ channel: 'agent:cursor-state' });
      if (root.AdeetAgentBridge && typeof root.AdeetAgentBridge.send === 'function') {
        await root.AdeetAgentBridge.send('agent:cursor-state', {
          state: this.state,
          label: this.label,
          visible: this.visible,
        });
      }
      return snap;
    }

    async setVisible(visible) {
      this.visible = Boolean(visible);
      const snap = this._emit({ channel: 'agent:cursor-state' });
      if (root.AdeetAgentBridge && typeof root.AdeetAgentBridge.send === 'function') {
        await root.AdeetAgentBridge.send('agent:cursor-state', {
          state: this.state,
          label: this.label,
          visible: this.visible,
        });
      }
      return snap;
    }

    async moveTo(targetX, targetY, options = {}) {
      const tx = Number(targetX);
      const ty = Number(targetY);
      if (!Number.isFinite(tx) || !Number.isFinite(ty)) return null;

      const requestedState = options.state && VALID_STATES.has(String(options.state).toLowerCase())
        ? String(options.state).toLowerCase()
        : this.state;
      const durationMs = this.prefersReducedMotion()
        ? 0
        : Math.max(600, Math.min(800, Number(options.durationMs || DEFAULT_MOVE_DURATION_MS)));

      if (root.AdeetAgentBridge && typeof root.AdeetAgentBridge.send === 'function') {
        await root.AdeetAgentBridge.send('agent:cursor-move', {
          x: Math.round(tx),
          y: Math.round(ty),
          state: requestedState,
          label: options.label || this.label,
          duration_ms: durationMs,
        });
      }

      if (this._rafId && typeof root.cancelAnimationFrame === 'function') {
        root.cancelAnimationFrame(this._rafId);
        this._rafId = null;
      }

      this.state = requestedState;
      if (typeof options.label === 'string' && options.label.trim()) {
        this.label = options.label.trim().slice(0, 32);
      }

      if (durationMs <= 0 || typeof root.requestAnimationFrame !== 'function') {
        this.x = tx;
        this.y = ty;
        if (this.state === 'drawing') this.trail.push({ x: Math.round(tx), y: Math.round(ty) });
        return this._emit({ channel: 'agent:cursor-move', moving: false });
      }

      const sx = this.x;
      const sy = this.y;
      const start = performance.now();
      return new Promise((resolve) => {
        const tick = (now) => {
          const t = Math.min(1, (now - start) / durationMs);
          // OutCubic matching cubic-bezier(0.3, 0.8, 0.3, 1) feel
          const eased = 1 - Math.pow(1 - t, 3);
          this.x = sx + (tx - sx) * eased;
          this.y = sy + (ty - sy) * eased;
          if (this.state === 'drawing') {
            this.trail.push({ x: Math.round(this.x), y: Math.round(this.y) });
          }
          const snap = this._emit({ channel: 'agent:cursor-move', moving: t < 1 });
          if (t < 1) {
            this._rafId = root.requestAnimationFrame(tick);
          } else {
            this._rafId = null;
            resolve(snap);
          }
        };
        this._rafId = root.requestAnimationFrame(tick);
      });
    }
  }

  root.AdeetCursorController = AdeetCursorController;
})(typeof window !== 'undefined' ? window : globalThis);
