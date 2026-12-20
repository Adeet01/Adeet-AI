/**
 * J.A.R.V.I.S. OS v14.3 - HUD Core Controller & Telemetry Client
 */

document.addEventListener('DOMContentLoaded', () => {
    initClock();
    initTelemetryPolling();
    initChatInterface();
    initQuickButtons();
    initVolumeControl();
    initSettingsModal();
    initCliRunner();
    initSpectrumBars();
    initSpeechRecognition();
});

// Real-time HUD Clock & Date
function initClock() {
    const clockEl = document.getElementById('hudClock');
    const dateEl = document.getElementById('hudDate');

    function updateTime() {
        const now = new Date();
        clockEl.textContent = now.toTimeString().split(' ')[0];
        
        const options = { month: 'short', day: '2-digit', year: 'numeric' };
        dateEl.textContent = now.toLocaleDateString('en-US', options).toUpperCase();
    }
    updateTime();
    setInterval(updateTime, 1000);
}

// Hardware Telemetry Polling (Every 1.5s)
function initTelemetryPolling() {
    const cpuVal = document.getElementById('cpuVal');
    const cpuBar = document.getElementById('cpuBar');
    const cpuClock = document.getElementById('cpuClock');

    const memVal = document.getElementById('memVal');
    const memBar = document.getElementById('memBar');
    const memUsed = document.getElementById('memUsed');
    const memTotal = document.getElementById('memTotal');

    const diskVal = document.getElementById('diskVal');
    const diskBar = document.getElementById('diskBar');
    const diskFree = document.getElementById('diskFree');
    const diskTotal = document.getElementById('diskTotal');

    const batVal = document.getElementById('batVal');
    const batBar = document.getElementById('batBar');
    const powerSource = document.getElementById('powerSource');
    const processList = document.getElementById('processList');

    function fetchMetrics() {
        fetch('/api/system/stats')
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success' && data.data) {
                    const m = data.data;

                    // CPU
                    cpuVal.textContent = `${m.cpu_percent}%`;
                    cpuBar.style.width = `${m.cpu_percent}%`;
                    cpuClock.textContent = `${m.cpu_ghz} GHz`;

                    // RAM
                    memVal.textContent = `${m.memory_percent}%`;
                    memBar.style.width = `${m.memory_percent}%`;
                    memUsed.textContent = `${m.memory_used} GB`;
                    memTotal.textContent = `${m.memory_total} GB`;

                    // Disk
                    diskVal.textContent = `${m.disk_percent}%`;
                    diskBar.style.width = `${m.disk_percent}%`;
                    diskFree.textContent = `${m.disk_free} GB`;
                    diskTotal.textContent = `${m.disk_total} GB`;

                    // Battery
                    batVal.textContent = `${m.battery_percent}%`;
                    batBar.style.width = `${m.battery_percent}%`;
                    powerSource.textContent = m.is_charging ? 'ARC POWER (AC)' : 'BATTERY DISCHARGE';

                    // Update Volume Slider if not active
                    const volSlider = document.getElementById('volumeSlider');
                    const volVal = document.getElementById('volVal');
                    if (document.activeElement !== volSlider && m.volume_level !== undefined) {
                        volSlider.value = m.volume_level;
                        volVal.textContent = `${m.volume_level}%`;
                    }

                    // Process Threads
                    if (m.top_processes && m.top_processes.length > 0) {
                        processList.innerHTML = '';
                        m.top_processes.forEach(p => {
                            const row = document.createElement('div');
                            row.className = 'process-row';
                            row.innerHTML = `<span>${p.name.substring(0, 16)}</span><span>${p.cpu}%</span><span>${p.mem}%</span>`;
                            processList.appendChild(row);
                        });
                    }
                }
            })
            .catch(err => console.error('[Telemetry Link Error]:', err));
    }

    fetchMetrics();
    setInterval(fetchMetrics, 3000);  // matches backend 2.5s cache refresh
}

// Chat & Directive Stream
function initChatInterface() {
    const input = document.getElementById('userInput');
    const sendBtn = document.getElementById('sendBtn');
    const chatLog = document.getElementById('chatLog');
    const voiceToggle = document.getElementById('voiceToggle');

    function sendDirective() {
        const text = input.value.trim();
        if (!text) return;

        appendChatMessage(text, true);
        input.value = '';

        // Dispatch to backend API
        fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                message: text,
                voice_reply: voiceToggle.checked
            })
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                appendChatMessage(data.reply, false, data.provider);
            } else {
                appendChatMessage("Neural network caught error: " + (data.message || 'Unknown'), false);
            }
        })
        .catch(err => {
            appendChatMessage("Offline Failover Active: Executing command in local space.", false);
        });
    }

    sendBtn.addEventListener('click', sendDirective);
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') sendDirective();
    });
}

function appendChatMessage(text, isUser = false, provider = '') {
    const chatLog = document.getElementById('chatLog');
    const msg = document.createElement('div');
    msg.className = `chat-message ${isUser ? 'user' : 'jarvis'}`;

    const now = new Date();
    const timeStr = now.toTimeString().split(' ')[0];

    const sender = isUser ? 'COMMANDER [USER]:' : (provider ? `J.A.R.V.I.S. [${provider}]:` : 'J.A.R.V.I.S.:');

    msg.innerHTML = `
        <span class="msg-sender">${sender}</span>
        <p>${text.replace(/\n/g, '<br>')}</p>
        <span class="msg-time">${timeStr}</span>
    `;

    chatLog.appendChild(msg);
    chatLog.scrollTop = chatLog.scrollHeight;
}

// Quick Tactical Action Matrix
function initQuickButtons() {
    document.querySelectorAll('.quick-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const action = btn.getAttribute('data-action');
            const param = btn.getAttribute('data-param');

            let body = { action: action, params: {} };
            if (action === 'launch_app') body.params.app_name = param;
            if (action === 'open_url') body.params.url = param;
            if (action === 'mute') body.params.mute = true;

            fetch('/api/system/command', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body)
            })
            .then(res => res.json())
            .then(data => {
                appendChatMessage(data.message || `Executed ${action}`, false);
            });
        });
    });
}

// Master Audio Slider
function initVolumeControl() {
    const slider = document.getElementById('volumeSlider');
    const label = document.getElementById('volVal');

    slider.addEventListener('input', (e) => {
        const val = e.target.value;
        label.textContent = `${val}%`;

        fetch('/api/system/command', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'set_volume',
                params: { level: parseInt(val) }
            })
        });
    });
}

// Diagnostic CLI Runner
function initCliRunner() {
    const cliInput = document.getElementById('cliInput');
    const runBtn = document.getElementById('cliRunBtn');
    const cliOutput = document.getElementById('cliOutput');

    function executeCli() {
        const cmd = cliInput.value.trim();
        if (!cmd) return;

        cliOutput.textContent = `Running: ${cmd}...`;
        cliInput.value = '';

        fetch('/api/system/command', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                action: 'run_command',
                params: { command: cmd }
            })
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                cliOutput.textContent = data.stdout || data.message || 'Execution completed with 0 errors.';
            } else {
                cliOutput.textContent = `Error: ${data.message || data.stderr}`;
            }
        })
        .catch(err => {
            cliOutput.textContent = `CLI Error: ${err.message}`;
        });
    }

    runBtn.addEventListener('click', executeCli);
    cliInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') executeCli();
    });
}

// Audio Spectrum Visualizer Bars
function initSpectrumBars() {
    const container = document.getElementById('spectrumBars');
    const barCount = 45;
    for (let i = 0; i < barCount; i++) {
        const bar = document.createElement('div');
        bar.className = 'spectrum-bar';
        container.appendChild(bar);
    }

    const bars = container.querySelectorAll('.spectrum-bar');
    setInterval(() => {
        bars.forEach(bar => {
            const h = Math.floor(Math.random() * 85) + 15;
            bar.style.height = `${h}%`;
        });
    }, 120);
}

// Microphone — uses Python backend (sounddevice) instead of browser Web Speech API
// This works correctly inside pywebview which blocks browser mic access
function initSpeechRecognition() {
    const micBtn = document.getElementById('micBtn');
    const input = document.getElementById('userInput');
    let polling = null;
    let isListening = false;

    micBtn.title = "Click to speak a command (Python mic)";

    micBtn.addEventListener('click', () => {
        if (isListening) return; // already recording

        isListening = true;
        micBtn.classList.add('active-listening');
        micBtn.title = "Recording... speak now";

        // Tell Python backend to start recording
        fetch('/api/voice/listen', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ timeout: 6 })
        }).catch(() => {});

        // Poll every 400ms for transcription result
        let attempts = 0;
        polling = setInterval(() => {
            attempts++;
            fetch('/api/voice/result')
                .then(r => r.json())
                .then(data => {
                    if (!data.is_listening) {
                        clearInterval(polling);
                        micBtn.classList.remove('active-listening');
                        isListening = false;
                        micBtn.title = "Click to speak a command";

                        if (data.status === 'success' && data.text) {
                            input.value = data.text;
                            // Don't call appendChatMessage here — sendBtn.click() below will do it
                            document.getElementById('sendBtn').click();
                        } else if (data.status === 'unclear') {
                            appendChatMessage("Audio unclear, sir. Please speak again.", false);
                        } else if (data.status === 'silence') {
                            appendChatMessage("No audio detected. Mic check required.", false);
                        }
                    }
                })
                .catch(() => {
                    if (attempts > 20) {
                        clearInterval(polling);
                        micBtn.classList.remove('active-listening');
                        isListening = false;
                    }
                });
        }, 400);
    });
}

// Settings Modal Management
function initSettingsModal() {
    const modal = document.getElementById('settingsModal');
    const openBtn = document.getElementById('openSettingsBtn');
    const closeBtn = document.getElementById('closeSettingsBtn');
    const saveBtn = document.getElementById('saveSettingsBtn');

    const providerSelect = document.getElementById('providerSelect');
    const personalitySelect = document.getElementById('personalitySelect');
    const keyGroq = document.getElementById('keyGroq');
    const keyGemini = document.getElementById('keyGemini');
    const keyOpenAI = document.getElementById('keyOpenAI');

    function loadSettings() {
        fetch('/api/settings')
            .then(res => res.json())
            .then(cfg => {
                if (cfg.provider) providerSelect.value = cfg.provider;
                if (cfg.personality_mode) personalitySelect.value = cfg.personality_mode;
                if (cfg.api_keys) {
                    if (cfg.api_keys.groq) keyGroq.placeholder = `Active: ${cfg.api_keys.groq}`;
                    if (cfg.api_keys.gemini) keyGemini.placeholder = `Active: ${cfg.api_keys.gemini}`;
                    if (cfg.api_keys.openai) keyOpenAI.placeholder = `Active: ${cfg.api_keys.openai}`;
                }
                updatePersonaBadge(cfg.personality_mode);
            });
    }

    openBtn.addEventListener('click', () => {
        modal.style.display = 'flex';
        loadSettings();
    });

    closeBtn.addEventListener('click', () => {
        modal.style.display = 'none';
    });

    saveBtn.addEventListener('click', () => {
        const payload = {
            provider: providerSelect.value,
            personality_mode: personalitySelect.value,
            api_keys: {}
        };
        if (keyGroq.value.trim()) payload.api_keys.groq = keyGroq.value.trim();
        if (keyGemini.value.trim()) payload.api_keys.gemini = keyGemini.value.trim();
        if (keyOpenAI.value.trim()) payload.api_keys.openai = keyOpenAI.value.trim();

        fetch('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        })
        .then(res => res.json())
        .then(res => {
            modal.style.display = 'none';
            updatePersonaBadge(payload.personality_mode);
            appendChatMessage("Neural core configuration saved. Protocol parameters locked.", false);
        });
    });

    function updatePersonaBadge(mode) {
        const badge = document.getElementById('personaIndicator');
        if (!badge) return;
        if (mode === 'grok_slang') badge.textContent = 'MODE: GROK SLANG';
        else if (mode === 'sarcastic') badge.textContent = 'MODE: SARCASM';
        else badge.textContent = 'MODE: CLASSIC JARVIS';
    }

    loadSettings();
}
