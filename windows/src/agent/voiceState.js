(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.AdeetVoiceStateMachine = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const STATE_LABELS = {
    idle: 'Ready',
    listening: 'Listening',
    hearing: 'Hearing you',
    transcribing: 'Understanding',
    running: 'Working',
    'follow-up': 'Say more',
  };

  const DEFAULT_CONFIG = {
    listeningMode: 'tap', // 'tap' | 'hold' | 'wake'
    autoRun: true,
    silenceDelayMs: 900,
    followUpSec: 8,
    wakeWord: false,
    speakReplies: false,
    language: 'auto',
    microphone: '',
    autoRunGraceMs: 120,
    tapTimeoutMs: 8000,
    extendedTimeoutMs: 60000,
  };

  const DEFAULT_CONFIDENCE = 0.85;
  const MIN_WORDS = 1;
  const MIN_SINGLE_WORD_CHARS = 3;
  const MIN_CONFIDENCE = 0.6;

  function cleanTranscript(raw) {
    return String(raw || '')
      .replace(/[\r\n]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function stripWakePrefix(text) {
    return cleanTranscript(text).replace(/^(?:hey\s+adeet|ok\s+adeet|adeet)\s*[,:]?\s*/i, '').trim();
  }

  /**
   * Local deterministic control-word matcher (no LLM call).
   * Approval words (`yes`/`allow`, `no`/`deny`) ONLY match while an approval card is visible.
   */
  function matchControlCommand(rawText, opts = {}) {
    const approvalOpen = Boolean(opts.approvalOpen);
    const cleaned = stripWakePrefix(rawText)
      .toLowerCase()
      .replace(/[.!?,;:'"]+$/g, '')
      .trim();
    if (!cleaned) return null;

    if (/^(?:stop|stop listening|stop what you(?:'| a)?re doing|stop now|abort)$/.test(cleaned)) {
      return { action: 'stop', bargeIn: true, raw: cleaned };
    }
    if (cleaned === 'cancel' || cleaned === 'never mind' || cleaned === 'nevermind') {
      return { action: 'cancel', bargeIn: true, raw: cleaned };
    }
    if (cleaned === 'pause') {
      return { action: 'pause', raw: cleaned };
    }
    if (cleaned === 'resume' || cleaned === 'continue') {
      return { action: 'resume', raw: cleaned };
    }
    if (cleaned === 'go' || cleaned === 'run it') {
      return { action: 'go', raw: cleaned };
    }
    if (cleaned === 'yes' || cleaned === 'allow') {
      return approvalOpen ? { action: 'approve', raw: cleaned } : null;
    }
    if (cleaned === 'no' || cleaned === 'deny') {
      return approvalOpen ? { action: 'deny', raw: cleaned } : null;
    }
    if (/^(?:show numbers|show the numbers|number controls)$/.test(cleaned)) {
      return { action: 'command', command: 'show numbers', raw: cleaned };
    }
    const mClick = cleaned.match(/^click\s+(?:number\s+)?(\d{1,3})$/);
    if (mClick) {
      return { action: 'command', command: `click ${mClick[1]}`, raw: cleaned };
    }
    if (/^(?:clear drawings|clear overlay|hide drawings)$/.test(cleaned)) {
      return { action: 'command', command: 'clear drawings', raw: cleaned };
    }
    if (cleaned === 'close' || cleaned === 'close panel') {
      return { action: 'close', raw: cleaned };
    }
    return null;
  }

  /**
   * Filters acoustic noise, short coughs, TTS echo, PC speaker playback, and screen text injection.
   */
  function evaluateTranscript(payload, ctx = {}) {
    const p = typeof payload === 'string' ? { text: payload } : (payload || {});
    if (p.from_screen) {
      return { accepted: false, reason: 'screen_text_is_data_only' };
    }
    const stripped = stripWakePrefix(p.text || '');
    if (!stripped) {
      return { accepted: false, reason: 'empty' };
    }

    const ctrl = matchControlCommand(stripped, { approvalOpen: Boolean(ctx.approvalOpen) });

    // Barge-in "stop" allowed while Adeet is speaking/acting; everything else gated during TTS.
    if (p.tts_speaking || ctx.ttsSpeaking) {
      if (ctrl && ctrl.action === 'stop') {
        return { accepted: true, control: ctrl, text: stripped, confidence: 1.0 };
      }
      return { accepted: false, reason: 'echo_tts_muted' };
    }

    // External PC audio (YouTube, calls) must not trigger commands or actions.
    if (p.speaker_active || p.echo_blocked) {
      return { accepted: false, reason: 'echo_pc_audio' };
    }

    if (ctrl) {
      return { accepted: true, control: ctrl, text: stripped, confidence: Number(p.confidence ?? 1.0) };
    }

    const conf = p.confidence === undefined || p.confidence === null ? DEFAULT_CONFIDENCE : Number(p.confidence);
    const words = stripped.split(/\s+/).filter(Boolean);
    const tooShort = words.length < MIN_WORDS || (words.length === 1 && words[0].replace(/[^a-z0-9]/gi, '').length < MIN_SINGLE_WORD_CHARS);
    if (tooShort || conf < MIN_CONFIDENCE) {
      return {
        accepted: false,
        reason: tooShort ? 'too_short' : 'low_confidence',
        words: words.length,
        confidence: conf,
      };
    }

    return { accepted: true, control: null, text: stripped, confidence: conf };
  }

  class AdeetVoiceStateMachine {
    constructor(opts = {}) {
      this.config = Object.assign({}, DEFAULT_CONFIG, opts.config || {});
      this.state = 'idle';
      this.micOpen = false;
      this.ttsSpeaking = false;
      this.approvalOpen = false;
      this.partialText = '';
      this.pendingAutoRunText = '';
      this.confirmPendingText = '';
      this.lastFollowUpContext = '';
      this._inFollowUpTurn = false;
      this._timers = {
        noSpeech: null,
        grace: null,
        followUp: null,
      };
      this._cb = {
        onState: opts.onState || (() => {}),
        onExecute: opts.onExecute || (() => {}),
        onControl: opts.onControl || (() => {}),
        onTimeout: opts.onTimeout || (() => {}),
        onPendingConfirm: opts.onPendingConfirm || (() => {}),
        onTranscriptUpdate: opts.onTranscriptUpdate || (() => {}),
      };
    }

    updateConfig(patch = {}) {
      if (!patch || typeof patch !== 'object') return this.config;
      if (patch.listeningMode !== undefined) {
        const m = String(patch.listeningMode).toLowerCase();
        if (m === 'tap' || m === 'hold' || m === 'wake') {
          this.config.listeningMode = m;
          this.config.wakeWord = m === 'wake';
        }
      }
      if (patch.wakeWord !== undefined) {
        this.config.wakeWord = Boolean(patch.wakeWord);
        if (this.config.wakeWord) this.config.listeningMode = 'wake';
        else if (this.config.listeningMode === 'wake') this.config.listeningMode = 'tap';
      }
      if (patch.autoRun !== undefined) this.config.autoRun = Boolean(patch.autoRun);
      if (patch.silenceDelayMs !== undefined) {
        this.config.silenceDelayMs = Math.max(500, Math.min(2000, Number(patch.silenceDelayMs) || 900));
      }
      if (patch.followUpSec !== undefined) {
        const fs = Number(patch.followUpSec);
        this.config.followUpSec = fs === 15 ? 15 : fs === 0 ? 0 : 8;
      }
      if (patch.speakReplies !== undefined) this.config.speakReplies = Boolean(patch.speakReplies);
      if (patch.language !== undefined) this.config.language = String(patch.language || 'auto');
      if (patch.microphone !== undefined) this.config.microphone = String(patch.microphone || '');
      return { ...this.config };
    }

    _clearTimer(key) {
      if (this._timers[key]) {
        clearTimeout(this._timers[key]);
        this._timers[key] = null;
      }
    }

    clearAllTimers() {
      this._clearTimer('noSpeech');
      this._clearTimer('grace');
      this._clearTimer('followUp');
    }

    getSnapshot() {
      return {
        state: this.state,
        label: STATE_LABELS[this.state] || 'Ready',
        micOpen: this.micOpen,
        wakeActive: Boolean(this.config.wakeWord || this.config.listeningMode === 'wake'),
        partialText: this.partialText,
        pendingAutoRunText: this.pendingAutoRunText,
        confirmPendingText: this.confirmPendingText,
        config: { ...this.config },
      };
    }

    _setState(next, extra = {}) {
      this.state = next;
      const snap = Object.assign(this.getSnapshot(), extra);
      this._cb.onState(snap);
      return snap;
    }

    setApprovalOpen(isOpen) {
      this.approvalOpen = Boolean(isOpen);
    }

    setTtsSpeaking(speaking) {
      this.ttsSpeaking = Boolean(speaking);
    }

    startListening(meta = {}) {
      this.clearAllTimers();
      this.micOpen = true;
      this.partialText = '';
      this.pendingAutoRunText = '';
      this.confirmPendingText = '';
      this._inFollowUpTurn = false;
      const mode = meta.mode || this.config.listeningMode;
      const timeoutMs = mode === 'hold' || mode === 'wake'
        ? this.config.extendedTimeoutMs
        : this.config.tapTimeoutMs;

      this._setState('listening', { expanded: Boolean(meta.expandImmediately) });

      this._timers.noSpeech = setTimeout(() => {
        if (this.state === 'listening' || this.state === 'follow-up') {
          this.stopListening('no_speech_timeout');
          this._cb.onTimeout({ reason: 'no_speech_timeout', state: 'idle' });
        }
      }, timeoutMs);
      return this.getSnapshot();
    }

    stopListening(reason = 'stopped') {
      this.clearAllTimers();
      this.micOpen = false;
      this.partialText = '';
      this.pendingAutoRunText = '';
      this.confirmPendingText = '';
      this._inFollowUpTurn = false;
      return this._setState('idle', { reason });
    }

    onSpeechDetected() {
      if (this.state !== 'listening' && this.state !== 'follow-up' && this.state !== 'idle') return;
      if (this.state === 'follow-up') this._inFollowUpTurn = true;
      this._clearTimer('noSpeech');
      this._clearTimer('followUp');
      this.micOpen = true;
      this._setState('hearing', { expanded: true });
    }

    onPartialTranscript(payload) {
      const p = typeof payload === 'string' ? { text: payload } : (payload || {});
      if (p.tts_speaking || this.ttsSpeaking || p.speaker_active || p.from_screen) {
        return;
      }
      const txt = cleanTranscript(p.text || '');
      if (!txt) return;
      this._clearTimer('noSpeech');
      this._clearTimer('followUp');
      this.partialText = txt;
      if (this.state === 'listening' || this.state === 'follow-up' || this.state === 'idle') {
        this._setState('hearing', { expanded: true, partialText: txt });
      }
      this._cb.onTranscriptUpdate({ text: txt, partial: true, final: false });
    }

    onFinalTranscript(payload) {
      const verdict = evaluateTranscript(payload, {
        approvalOpen: this.approvalOpen,
        ttsSpeaking: this.ttsSpeaking,
      });

      if (!verdict.accepted) {
        return { accepted: false, reason: verdict.reason };
      }

      if (this.state === 'follow-up') this._inFollowUpTurn = true;
      this._clearTimer('noSpeech');
      this._clearTimer('followUp');

      const ctrl = verdict.control;
      if (ctrl) {
        if (ctrl.action === 'stop') {
          this.stopListening('voice_stop');
          this._cb.onControl({ action: 'stop', source: 'voice', text: verdict.text });
          return { accepted: true, control: ctrl };
        }
        if (ctrl.action === 'cancel') {
          if (this.pendingAutoRunText || this._timers.grace || this.confirmPendingText) {
            this._clearTimer('grace');
            this.pendingAutoRunText = '';
            this.confirmPendingText = '';
            this._setState('idle', { reason: 'grace_cancelled' });
            this._cb.onControl({ action: 'cancel_grace', source: 'voice', text: verdict.text });
            return { accepted: true, control: ctrl };
          }
          this.stopListening('voice_cancel');
          this._cb.onControl({ action: 'cancel', source: 'voice', text: verdict.text });
          return { accepted: true, control: ctrl };
        }
        if (ctrl.action === 'go' && this.confirmPendingText) {
          const toRun = this.confirmPendingText;
          this.confirmPendingText = '';
          this._executeFinal(toRun, 'voice');
          return { accepted: true, control: ctrl, executed: toRun };
        }
        if (ctrl.action === 'approve' || ctrl.action === 'deny' || ctrl.action === 'pause' || ctrl.action === 'resume' || ctrl.action === 'close') {
          this._cb.onControl({ action: ctrl.action, source: 'voice', text: verdict.text });
          if (ctrl.action === 'close') this.stopListening('voice_close');
          return { accepted: true, control: ctrl };
        }
        if (ctrl.action === 'command') {
          this._setState('transcribing', { partialText: ctrl.command, expanded: true });
          this._cb.onTranscriptUpdate({ text: ctrl.command, partial: false, final: true });
          this._scheduleAutoRun(ctrl.command);
          return { accepted: true, control: ctrl, scheduled: ctrl.command };
        }
      }

      const finalText = verdict.text;
      this.partialText = finalText;
      this._setState('transcribing', { partialText: finalText, expanded: true });
      this._cb.onTranscriptUpdate({ text: finalText, partial: false, final: true });

      if (this.config.autoRun) {
        this._scheduleAutoRun(finalText);
      } else {
        this.confirmPendingText = finalText;
        this._setState('transcribing', {
          awaitingConfirm: true,
          partialText: finalText,
          expanded: true,
        });
        this._cb.onPendingConfirm({ text: finalText });
      }
      return { accepted: true, text: finalText };
    }

    _scheduleAutoRun(text) {
      this._clearTimer('grace');
      this.pendingAutoRunText = text;
      const delay = Math.max(0, Number(this.config.autoRunGraceMs ?? 600));
      if (delay === 0) {
        this.pendingAutoRunText = '';
        this._executeFinal(text, 'voice');
        return;
      }
      this._timers.grace = setTimeout(() => {
        this._timers.grace = null;
        if (!this.pendingAutoRunText) return;
        const toRun = this.pendingAutoRunText;
        this.pendingAutoRunText = '';
        this._executeFinal(toRun, 'voice');
      }, delay);
    }

    _executeFinal(text, source) {
      const followCtx = this._inFollowUpTurn ? this.lastFollowUpContext : '';
      this._inFollowUpTurn = false;
      this.lastFollowUpContext = text;
      this.micOpen = false;
      this._setState('running', { text, expanded: true });
      this._cb.onExecute(text, source, { followUpOf: followCtx });
    }

    /**
     * Called when handleRequest completes so Follow-Up listening (8s / 15s / Off) opens seamlessly.
     */
    onTaskCompleted(result = {}) {
      this._clearTimer('noSpeech');
      this._clearTimer('grace');
      this._clearTimer('followUp');

      if (result.stopped || result.closed) {
        return this.stopListening('task_stopped');
      }
      if (result.requiresConfirmation) {
        this.approvalOpen = true;
        this.micOpen = true;
        return this._setState('listening', { expanded: true, waitingApproval: true });
      }

      const sec = Number(this.config.followUpSec || 0);
      if (result.fromVoice && sec > 0) {
        this.micOpen = true;
        this.partialText = '';
        this._setState('follow-up', { expanded: true, followUpSec: sec });
        this._timers.followUp = setTimeout(() => {
          this._timers.followUp = null;
          if (this.state === 'follow-up') {
            this.stopListening('followup_timeout');
            this._cb.onTimeout({ reason: 'followup_timeout', state: 'idle' });
          }
        }, sec * 1000);
        return this.getSnapshot();
      }

      this.micOpen = false;
      return this._setState('idle');
    }
  }

  return {
    AdeetVoiceStateMachine,
    matchControlCommand,
    evaluateTranscript,
    stripWakePrefix,
    STATE_LABELS,
    DEFAULT_CONFIG,
  };
});
