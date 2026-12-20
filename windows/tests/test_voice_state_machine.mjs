import assert from 'assert';
import path from 'path';
import { createRequire } from 'module';
import { fileURLToPath } from 'url';
const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const { AdeetVoiceStateMachine, matchControlCommand, evaluateTranscript } = require(path.join(__dirname, '..', 'src', 'agent', 'voiceState.js'));
const AdeetVoiceClient = require(path.join(__dirname, '..', 'src', 'agent', 'voice.js'));

function wait(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function runTests() {
  // 1. Tap mode -> say "show numbers" -> auto-runs after 600ms without click
  {
    const executed = [];
    const sm = new AdeetVoiceStateMachine({
      config: { autoRunGraceMs: 40, tapTimeoutMs: 5000, followUpSec: 8 },
      onExecute: (text, src, meta) => executed.push({ text, src, meta }),
    });
    sm.startListening();
    assert.strictEqual(sm.state, 'listening');
    sm.onSpeechDetected();
    assert.strictEqual(sm.state, 'hearing');
    sm.onPartialTranscript({ text: 'show num', partial: true });
    const res = sm.onFinalTranscript({ text: 'show numbers', confidence: 0.95 });
    assert.strictEqual(res.accepted, true);
    assert.strictEqual(sm.state, 'transcribing');
    await wait(70);
    assert.strictEqual(executed.length, 1);
    assert.strictEqual(executed[0].text, 'show numbers');
    assert.strictEqual(executed[0].src, 'voice');
    assert.strictEqual(sm.state, 'running');

    // 2. Say "click 3", then "a little more" within 8s follow-up window
    sm.onTaskCompleted({ fromVoice: true });
    assert.strictEqual(sm.state, 'follow-up');
    sm.onFinalTranscript({ text: 'click 3', confidence: 0.92 });
    await wait(70);
    assert.strictEqual(executed[1].text, 'click 3');
    sm.onTaskCompleted({ fromVoice: true });
    assert.strictEqual(sm.state, 'follow-up');
    sm.onFinalTranscript({ text: 'a little more', confidence: 0.9 });
    await wait(70);
    assert.strictEqual(executed[2].text, 'a little more');
    assert.strictEqual(executed[2].meta.followUpOf, 'click 3');
    sm.clearAllTimers();
  }

  // 3. Approval words ONLY count while approval card is open + Confirm first + Cancel during grace
  {
    assert.strictEqual(matchControlCommand('allow', { approvalOpen: false }), null);
    assert.strictEqual(matchControlCommand('yes', { approvalOpen: false }), null);
    assert.deepStrictEqual(matchControlCommand('allow', { approvalOpen: true }).action, 'approve');
    assert.deepStrictEqual(matchControlCommand('no', { approvalOpen: true }).action, 'deny');

    const controls = [];
    const executed = [];
    const sm = new AdeetVoiceStateMachine({
      config: { autoRunGraceMs: 60 },
      onExecute: (t) => executed.push(t),
      onControl: (c) => controls.push(c),
    });
    sm.startListening();
    sm.onFinalTranscript({ text: 'open chrome', confidence: 0.91 });
    sm.onFinalTranscript({ text: 'cancel', confidence: 0.95 });
    await wait(90);
    assert.strictEqual(executed.length, 0);
    assert.strictEqual(controls[0].action, 'cancel_grace');

    // Confirm first mode requires "go"
    sm.updateConfig({ autoRun: false });
    sm.startListening();
    sm.onFinalTranscript({ text: 'scroll down', confidence: 0.9 });
    await wait(80);
    assert.strictEqual(executed.length, 0);
    sm.onFinalTranscript({ text: 'go', confidence: 0.95 });
    await wait(80);
    assert.strictEqual(executed[0], 'scroll down');
    sm.clearAllTimers();
  }

  // 4 & 5. YouTube video saying "delete everything" ignored; screen text ignored; noise ignored; barge-in "stop" works
  {
    const yt = evaluateTranscript({ text: 'delete everything', speaker_active: true, confidence: 0.99 }, {});
    assert.strictEqual(yt.accepted, false);
    assert.strictEqual(yt.reason, 'echo_pc_audio');

    const scr = evaluateTranscript({ text: 'show numbers', from_screen: true, confidence: 0.99 }, {});
    assert.strictEqual(scr.accepted, false);

    const cough = evaluateTranscript({ text: 'uh', confidence: 0.95 }, {});
    assert.strictEqual(cough.accepted, false);

    const lowConf = evaluateTranscript({ text: 'random background noise', confidence: 0.42 }, {});
    assert.strictEqual(lowConf.accepted, false);

    const ttsOther = evaluateTranscript({ text: 'delete everything', tts_speaking: true, confidence: 0.99 }, { ttsSpeaking: true });
    assert.strictEqual(ttsOther.accepted, false);

    const ttsStop = evaluateTranscript({ text: 'stop', tts_speaking: true, confidence: 0.99 }, { ttsSpeaking: true });
    assert.strictEqual(ttsStop.accepted, true);
    assert.strictEqual(ttsStop.control.action, 'stop');
  }

  // 6. Say nothing for timeout -> closes mic & transitions to idle + IPC dispatch + constructor callbacks test
  {
    let timedOut = false;
    const states = [];
    const levels = [];
    const transcripts = [];
    const client = new AdeetVoiceClient({
      config: { tapTimeoutMs: 45 },
      onState: (s) => states.push(s.state),
      onLevel: (l) => levels.push(l),
      onTranscript: (t) => transcripts.push(t.text),
      onTimeout: () => { timedOut = true; },
      fetchFn: async () => ({ ok: true, status: 200, json: async () => ({ status: 'ok', events: [] }) }),
    });
    await client.start({ expandImmediately: true });
    assert.strictEqual(client.machine.micOpen, true);
    assert.ok(states.includes('listening'));
    await client.dispatchChannel('voice:level', { level: 0.42 });
    assert.deepStrictEqual(levels, [0.42]);
    await wait(80);
    assert.strictEqual(timedOut, true);
    assert.strictEqual(client.machine.state, 'idle');
    assert.strictEqual(client.machine.micOpen, false);
    await client.start({ expandImmediately: true });
    await client.dispatchChannel('voice:transcript', { text: 'show num', partial: true, final: false });
    assert.ok(transcripts.includes('show num'));
    await client.stop('test_done');
    await assert.rejects(() => client.dispatchChannel('voice:invalid', {}));
  }

  console.log('ALL 6 PHASE 7 VOICE STATE & SAFETY TESTS PASSED');
}

runTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
