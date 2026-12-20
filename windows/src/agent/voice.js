(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./voiceState.js'));
  } else {
    root.AdeetVoiceClient = factory(root.AdeetVoiceStateMachine);
  }
})(typeof self !== 'undefined' ? self : this, function (VoiceStateMod) {
  'use strict';

  const ALLOWED_VOICE_CHANNELS = new Set([
    'voice:start',
    'voice:stop',
    'voice:transcript',
    'voice:level',
    'voice:state',
  ]);

  class AdeetVoiceClient {
    constructor(opts = {}) {
      this._qtBridge = opts.qtBridge || null;
      this._fetch = opts.fetchFn || (typeof fetch === 'function' ? fetch.bind(typeof window !== 'undefined' ? window : globalThis) : null);
      this._pollTimer = null;
      this._lastEventId = 0;
      this._levelListeners = [];
      this._transcriptListeners = [];
      this._stateListeners = [];
      this._errorListeners = [];
      if (typeof opts.onLevel === 'function') this._levelListeners.push(opts.onLevel);
      if (typeof opts.onTranscript === 'function') this._transcriptListeners.push(opts.onTranscript);
      if (typeof opts.onState === 'function') this._stateListeners.push(opts.onState);
      if (typeof opts.onError === 'function') this._errorListeners.push(opts.onError);

      const SM = VoiceStateMod && VoiceStateMod.AdeetVoiceStateMachine;
      this.machine = opts.machine || (SM ? new SM({
        config: opts.config,
        onState: (s) => this._emit(this._stateListeners, s),
        onExecute: opts.onExecute,
        onControl: opts.onControl,
        onTimeout: (info) => {
          this.stop('timeout').catch(() => {});
          if (typeof opts.onTimeout === 'function') opts.onTimeout(info);
        },
        onPendingConfirm: opts.onPendingConfirm,
        onTranscriptUpdate: (t) => this._emit(this._transcriptListeners, t),
      }) : null);
    }

    setQtBridge(bridge) {
      this._qtBridge = bridge || null;
    }

    onLevel(fn) { if (typeof fn === 'function') this._levelListeners.push(fn); }
    onTranscript(fn) { if (typeof fn === 'function') this._transcriptListeners.push(fn); }
    onState(fn) { if (typeof fn === 'function') this._stateListeners.push(fn); }
    onError(fn) { if (typeof fn === 'function') this._errorListeners.push(fn); }

    _emit(arr, payload) {
      for (const fn of arr) {
        try { fn(payload); } catch (_) {}
      }
    }

    /**
     * Standardized IPC dispatcher for voice:start, voice:stop, voice:transcript, voice:level, voice:state.
     */
    async dispatchChannel(channel, payload = {}) {
      const ch = String(channel || '').trim();
      if (!ALLOWED_VOICE_CHANNELS.has(ch)) {
        throw new Error(`Unauthorized voice IPC channel: ${ch}`);
      }
      const data = payload && typeof payload === 'object' ? payload : {};

      if (ch === 'voice:level') {
        const lvl = Math.max(0, Math.min(1, Number(data.level || 0)));
        this._emit(this._levelListeners, lvl);
        return { status: 'success', channel: ch, level: lvl };
      }

      if (ch === 'voice:transcript') {
        if (this.machine) {
          if (data.partial && !data.final) {
            this.machine.onPartialTranscript(data);
          } else {
            return { status: 'success', channel: ch, verdict: this.machine.onFinalTranscript(data) };
          }
        }
        return { status: 'success', channel: ch };
      }

      if (ch === 'voice:state') {
        if (this.machine) {
          if (data.tts_speaking !== undefined) this.machine.setTtsSpeaking(data.tts_speaking);
          if (data.approval_open !== undefined) this.machine.setApprovalOpen(data.approval_open);
          if (data.speech_detected) this.machine.onSpeechDetected();
          if (data.error) this._emit(this._errorListeners, data.error);
          if (data.state === 'idle' && data.micOpen === false) {
            if (data.reason !== 'restart') {
              this.machine.stopListening(data.reason || 'backend_idle');
            }
          }
        }
        return { status: 'success', channel: ch };
      }

      // Outbound commands: voice:start / voice:stop
      if (this._qtBridge && typeof this._qtBridge.dispatchChannel === 'function') {
        const raw = await new Promise((resolve, reject) => {
          try {
            this._qtBridge.dispatchChannel(ch, JSON.stringify(data), (resStr) => {
              try {
                resolve(JSON.parse(resStr || '{}'));
              } catch (e) {
                reject(e);
              }
            });
          } catch (err) {
            reject(err);
          }
        });
        if (raw && raw.status === 'error') {
          const msg = raw.error || raw.message || 'Microphone failed';
          this._emit(this._errorListeners, msg);
        }
        return raw;
      }

      if (this._fetch) {
        const ep = ch === 'voice:start' ? '/api/voice/handsfree/start' : '/api/voice/handsfree/stop';
        const resp = await this._fetch(ep, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Adeet-Client': 'desktop-bar' },
          body: JSON.stringify(data),
        });
        const j = await resp.json().catch(() => ({}));
        if (!resp.ok || j.status === 'error') {
          const msg = j.error || j.message || `Voice request failed (HTTP ${resp.status})`;
          this._emit(this._errorListeners, msg);
        }
        return j;
      }

      return { status: 'error', error: 'No voice transport available.' };
    }

    async start(opts = {}) {
      const cfg = this.machine ? this.machine.config : {};
      if (this.machine && !opts.wakeOnly) {
        this.machine.startListening({
          mode: opts.mode || cfg.listeningMode,
          expandImmediately: Boolean(opts.expandImmediately),
        });
      }
      this._startEventPolling();
      const res = await this.dispatchChannel('voice:start', {
        listening_mode: opts.mode || cfg.listeningMode || 'tap',
        silence_delay_ms: cfg.silenceDelayMs || 900,
        language: cfg.language || 'auto',
        microphone: cfg.microphone || '',
        wake_word: Boolean(opts.wakeOnly || cfg.wakeWord),
      });
      if (res && res.status === 'error' && this.machine) {
        this.machine.stopListening('mic_error');
      }
      return res;
    }

    async stop(reason = 'user_stop') {
      this._stopEventPolling();
      if (this.machine) {
        this.machine.stopListening(reason);
      }
      return this.dispatchChannel('voice:stop', { reason });
    }

    async finishTask(result = {}) {
      if (!this.machine) return null;
      const snap = this.machine.onTaskCompleted(result);
      if (snap && (snap.state === 'follow-up' || snap.waitingApproval)) {
        this._startEventPolling();
        await this.dispatchChannel('voice:start', {
          listening_mode: snap.waitingApproval ? 'tap' : 'follow-up',
          silence_delay_ms: this.machine.config.silenceDelayMs || 900,
          language: this.machine.config.language || 'auto',
          microphone: this.machine.config.microphone || '',
          wake_word: Boolean(this.machine.config.wakeWord),
        }).catch(() => {});
      } else if (snap && snap.state === 'idle' && !this.machine.config.wakeWord) {
        this._stopEventPolling();
      }
      return snap;
    }

    handleIncomingEvent(evt) {
      if (!evt || !evt.channel) return;
      this.dispatchChannel(evt.channel, evt.payload || {}).catch(() => {});
    }

    _startEventPolling() {
      if (this._pollTimer || !this._fetch || this._qtBridge) return;
      this._pollTimer = setInterval(async () => {
        try {
          const r = await this._fetch(`/api/voice/handsfree/events?since=${this._lastEventId}`, {
            headers: { 'X-Adeet-Client': 'desktop-bar' },
          });
          if (!r.ok) return;
          const j = await r.json();
          const list = Array.isArray(j.events) ? j.events : [];
          for (const ev of list) {
            if (ev.id && ev.id > this._lastEventId) this._lastEventId = ev.id;
            this.handleIncomingEvent(ev);
          }
        } catch (_) {}
      }, 120);
    }

    _stopEventPolling() {
      if (this._pollTimer) {
        clearInterval(this._pollTimer);
        this._pollTimer = null;
      }
    }
  }

  return AdeetVoiceClient;
});
