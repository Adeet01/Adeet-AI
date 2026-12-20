package com.adeet.ai;

import android.accounts.AccountManager;
import android.app.Activity;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationManager;
import android.app.role.RoleManager;
import android.content.pm.PackageManager;
import android.content.BroadcastReceiver;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioDeviceInfo;
import android.media.AudioFocusRequest;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.media.projection.MediaProjectionManager;
import android.net.ConnectivityManager;
import android.net.NetworkInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.StatFs;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.Settings;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.util.Base64;
import android.util.Log;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Toast;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONArray;
import org.json.JSONObject;

public class WebAppInterface {

    private static final String TAG = "AdeetNative";
    private final MainActivity activity;
    private final WebView webView;
    private final SharedPreferences prefs;
    private final AdeetLocalDatabase db;
    private final AudioManager audioManager;
    private final AndroidActionExecutor actionExecutor;
    private final AndroidArtifactExporter artifactExporter;
    private final CallRecordingManager callRecordingManager;
    private final WhatsAppManager whatsAppManager;
    private final AdeetVideoEditor videoEditor;
    private final AdeetBrowserEngine browserEngine;
    private final AdeetTaskEngine taskEngine;
    private final AdeetCapabilitiesHelper capabilitiesHelper;

    private TextToSpeech tts;
    private volatile boolean ttsInitialized = false;
    private volatile boolean ttsInitializing = false;
    private volatile boolean ttsPaused = false;
    private volatile boolean pausedByCallAudio = false;
    private volatile boolean ttsSpeakingActive = false;
    private volatile boolean micMutedByAdeetSpeech = false;
    private volatile boolean userExplicitMicMute = false;
    private volatile boolean callAssistantActive = false;
    private volatile boolean inCallSpeechActive = false;
    private volatile boolean currentSpeechCallRoute = false;
    private String pendingSpeakText = "";
    private String pendingSpeakLang = "";
    private final List<String> voiceDiagLog = new ArrayList<>();
    private float speechRate = 1.0f;
    private float speechPitch = 1.0f;
    private float speechVolume = 1.0f;
    private MediaPlayer neuralVoicePlayer = null;
    private volatile long neuralPlayToken = 0L;
    private volatile boolean streamSpeechOpen = false;
    private volatile long lastRmsEmitAtMs = 0L;
    private String currentLang = "en-US";
    private Voice lockedVoice = null;
    private volatile long currentSpeechSession = 0L;
    private final List<String> speechQueue = new ArrayList<>();
    private int currentChunkIdx = 0;
    private volatile String activeUtteranceId = "";

    private AudioFocusRequest focusRequest;
    private boolean hasAudioFocus = false;
    private BroadcastReceiver noisyReceiver;
    private SpeechRecognizer inlineRecognizer;
    private volatile boolean isListeningInline = false;
    private volatile boolean isBindingInlineStt = false;
    private volatile boolean isProcessingInlineStt = false;
    private static volatile boolean globalInlineMicBusy = false;
    private static volatile boolean globalVoiceConvoActive = false;
    private volatile long lastTtsStopAtMs = 0L;
    private final java.util.concurrent.atomic.AtomicLong sttSessionCounter = new java.util.concurrent.atomic.AtomicLong(0L);
    private volatile long activeSttSession = 0L;
    private final android.os.Handler mainSttHandler = new android.os.Handler(android.os.Looper.getMainLooper());
    private Runnable sttReadyTimeoutTask;
    private Runnable sttResultTimeoutTask;

    public static boolean isGlobalMicSessionActive() {
        return globalInlineMicBusy || globalVoiceConvoActive;
    }

    @JavascriptInterface
    public void setVoiceConversationActive(boolean active) {
        globalVoiceConvoActive = active;
        recordVoiceDiag("voice_convo_state", "active=" + active);
        if (!active && !globalInlineMicBusy && !callAssistantActive) {
            resumeWakeWordIfAppropriate();
        } else if (active) {
            WakeWordService.pauseSynchronouslyForStt();
        }
    }

    private void recordVoiceDiag(String stage, String detail) {
        String line = "ts=" + System.currentTimeMillis() + " stage=" + stage + (detail != null && !detail.isEmpty() ? (" " + detail) : "");
        Log.i("AdeetVoiceDiag", line);
        synchronized (voiceDiagLog) {
            voiceDiagLog.add(line);
            while (voiceDiagLog.size() > 30) voiceDiagLog.remove(0);
        }
    }

    private boolean isCallAudioModeActive() {
        try {
            if (audioManager != null) {
                int m = audioManager.getMode();
                if (m == AudioManager.MODE_IN_CALL || m == AudioManager.MODE_IN_COMMUNICATION || m == AudioManager.MODE_RINGTONE) {
                    return true;
                }
            }
        } catch (Exception ignored) {}
        return false;
    }

    @JavascriptInterface
    public void setCallAssistantActive(boolean active) {
        this.callAssistantActive = active;
        recordVoiceDiag("call_assistant_state", "active=" + active);
    }

    @JavascriptInterface
    public boolean isCallAssistantActive() {
        return callAssistantActive;
    }

    public boolean isInCallSpeechActive() {
        return inCallSpeechActive && ttsSpeakingActive;
    }

    private volatile long lastSpeakBurstAtMs = 0L;
    private volatile int lastSpeakBurstHash = 0;

    private String resolveActiveAudioRouteLabel() {
        if (audioManager == null) return "unknown";
        boolean callMode = isCallAudioModeActive();
        try {
            if (callMode && Build.VERSION.SDK_INT >= 31) {
                AudioDeviceInfo dev = audioManager.getCommunicationDevice();
                if (dev != null) {
                    int dt = dev.getType();
                    if (dt == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER) return "speaker";
                    if (dt == AudioDeviceInfo.TYPE_BUILTIN_EARPIECE) return "earpiece";
                    if (dt == AudioDeviceInfo.TYPE_WIRED_HEADSET || dt == AudioDeviceInfo.TYPE_WIRED_HEADPHONES || dt == AudioDeviceInfo.TYPE_USB_HEADSET) return "headset";
                    if (dt == AudioDeviceInfo.TYPE_BLUETOOTH_SCO || dt == AudioDeviceInfo.TYPE_BLE_HEADSET) return "bluetooth";
                }
            }
            if (callMode && audioManager.isSpeakerphoneOn()) return "speaker";
            if (audioManager.isBluetoothScoOn() || (!callMode && audioManager.isBluetoothA2dpOn())) return "bluetooth";
            if (audioManager.isWiredHeadsetOn()) return "headset";
        } catch (Exception ignored) {}
        return callMode ? "earpiece" : "speaker";
    }

    private final AudioManager.OnAudioFocusChangeListener focusListener = new AudioManager.OnAudioFocusChangeListener() {
        @Override
        public void onAudioFocusChange(int focusChange) {
            boolean callMode = isCallAudioModeActive();
            recordVoiceDiag("audio_focus_change", "code=" + focusChange + " callMode=" + callMode + " callSpeech=" + inCallSpeechActive);
            // Keep explicit local speech audible during active SIM calls when Telecom/route switches emit focus callbacks.
            if (inCallSpeechActive && (callMode || callAssistantActive)) {
                recordVoiceDiag("audio_focus_call_retained", "code=" + focusChange);
                return;
            }
            if (focusChange == AudioManager.AUDIOFOCUS_LOSS) {
                pausedByCallAudio = callMode;
                stopSpeaking();
            } else if (focusChange == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT || focusChange == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) {
                if (callMode) {
                    pausedByCallAudio = true;
                    stopSpeaking();
                } else if (focusChange == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) {
                    pausedByCallAudio = false;
                    pauseSpeaking();
                }
            } else if (focusChange == AudioManager.AUDIOFOCUS_GAIN) {
                if (ttsPaused && !pausedByCallAudio && !callMode) {
                    resumeSpeaking();
                } else {
                    pausedByCallAudio = false;
                }
            }
        }
    };

    public WebAppInterface(MainActivity activity, WebView webView) {
        this.activity = activity;
        this.webView = webView;
        this.prefs = activity.getSharedPreferences("adeet_ai_prefs", Context.MODE_PRIVATE);
        this.db = new AdeetLocalDatabase(activity.getApplicationContext());
        this.audioManager = (AudioManager) activity.getSystemService(Context.AUDIO_SERVICE);
        this.actionExecutor = new AndroidActionExecutor(activity, this.db);
        this.artifactExporter = new AndroidArtifactExporter(activity);
        this.callRecordingManager = new CallRecordingManager(activity);
        this.whatsAppManager = new WhatsAppManager(activity, this.prefs);
        this.videoEditor = new AdeetVideoEditor(activity.getApplicationContext());
        this.browserEngine = new AdeetBrowserEngine(activity, this.db, this.prefs);
        this.taskEngine = AdeetTaskEngine.getInstance(activity.getApplicationContext());
        this.capabilitiesHelper = new AdeetCapabilitiesHelper(activity, this.prefs);
        this.browserEngine.setEventCallback(new AdeetBrowserEngine.BrowserEventCallback() {
            @Override
            public void onDownloadPrompt(String url, String filename, String mimeType) {
                activity.emitJs("if(typeof window.onNativeBrowserDownloadPrompt==='function'){window.onNativeBrowserDownloadPrompt(" + JSONObject.quote(url) + "," + JSONObject.quote(filename) + "," + JSONObject.quote(mimeType) + ");}");
            }
            @Override
            public void onSecurityGateDetected(String gateType, String url, String ownerKey) {
                activity.emitJs("if(typeof window.onNativeBrowserSecurityGate==='function'){window.onNativeBrowserSecurityGate(" + JSONObject.quote(gateType) + "," + JSONObject.quote(url) + ");}");
            }
        });
        this.taskEngine.setStepDelegate(new AdeetTaskEngine.TaskStepDelegate() {
            @Override
            public JSONObject executeStep(String ownerKey, JSONObject stepObj) throws Exception {
                String action = stepObj.optString("action", "");
                JSONObject params = stepObj.optJSONObject("params");
                if (params == null) params = new JSONObject();
                if ("ui_tap".equals(action) || "ui_scroll".equals(action) || "ui_type".equals(action) || "ui_read".equals(action)) {
                    AdeetAccessibilityService acc = AdeetAccessibilityService.getInstance();
                    if (acc == null) {
                        return new JSONObject("{\"status\":\"FAILED\",\"message\":\"Accessibility automation service is not enabled by user.\"}");
                    }
                    String raw;
                    if ("ui_tap".equals(action)) raw = acc.tapNodeByText(params.optString("target", ""));
                    else if ("ui_scroll".equals(action)) raw = acc.scrollScreen(params.optString("direction", "down"));
                    else if ("ui_type".equals(action)) raw = acc.typeTextIntoFocused(params.optString("text", ""));
                    else raw = acc.readVisibleUiSummaryJson();
                    return new JSONObject(raw);
                }
                if ("browse_isolated".equals(action)) {
                    return new JSONObject(browserEngine.navigateAndExtractJson(ownerKey, params.optString("url", "")));
                }
                return new JSONObject(actionExecutor.executeConfirmedAction(action, params.toString()));
            }
        });
        this.speechRate = prefs.getFloat("speech_rate", 1.0f);
        this.speechPitch = prefs.getFloat("speech_pitch", 1.0f);
        this.speechVolume = Math.max(0.1f, Math.min(1.0f, prefs.getFloat("speech_volume", 1.0f)));

        initTextToSpeech();
        registerNoisyAudioReceiver();
    }

    private void registerNoisyAudioReceiver() {
        try {
            noisyReceiver = new BroadcastReceiver() {
                @Override
                public void onReceive(Context context, Intent intent) {
                    if (AudioManager.ACTION_AUDIO_BECOMING_NOISY.equals(intent.getAction())) {
                        if (isCallAudioModeActive() || inCallSpeechActive) {
                            recordVoiceDiag("noisy_ignored_in_call", "route=" + resolveActiveAudioRouteLabel());
                            return;
                        }
                        pauseSpeaking();
                    }
                }
            };
            IntentFilter filter = new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY);
            if (Build.VERSION.SDK_INT >= 33) {
                activity.registerReceiver(noisyReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
            } else {
                activity.registerReceiver(noisyReceiver, filter);
            }
        } catch (Exception e) {
            Log.w(TAG, "Noisy receiver setup warning", e);
        }
    }

    private void emitTtsState(String state, String detail) {
        String qState = JSONObject.quote(state != null ? state : "idle");
        String qDet = JSONObject.quote(detail != null ? detail : "");
        activity.emitJs("if (typeof window.onNativeTtsState === 'function') { window.onNativeTtsState(" + qState + ", " + qDet + "); }");
    }

    private void emitSpeechState(String state, String detail) {
        String qState = JSONObject.quote(state != null ? state : "idle");
        String qDet = JSONObject.quote(detail != null ? detail : "");
        activity.emitJs("if (typeof window.onNativeSpeechState === 'function') { window.onNativeSpeechState(" + qState + ", " + qDet + "); }");
    }

    private synchronized void muteOwnerMicDuringSpeech() {
        WakeWordService.pauseSynchronouslyForStt();
        if (isCallAudioModeActive() || callAssistantActive || currentSpeechCallRoute) {
            // Do not mute the owner's SIM-call mic during TTS unless verified two-way uplink exists;
            // stock Android 16 blocks third-party SIM uplink injection, so muting cuts off the owner to caller.
            recordVoiceDiag("mic_mute_skipped_in_call", "callMode=" + isCallAudioModeActive());
            return;
        }
        if (audioManager == null) {
            recordVoiceDiag("mic_mute_unavailable", "audioManager=null");
            return;
        }
        try {
            if (!audioManager.isMicrophoneMute()) {
                audioManager.setMicrophoneMute(true);
            }
            boolean actualMuted = audioManager.isMicrophoneMute();
            micMutedByAdeetSpeech = actualMuted;
            recordVoiceDiag("mic_mute_during_tts", "actual=" + actualMuted);
        } catch (Exception e) {
            recordVoiceDiag("mic_mute_denied", String.valueOf(e.getMessage()));
        }
    }

    public synchronized void ensureOwnerMicRestored(String reason) {
        if (audioManager != null && (micMutedByAdeetSpeech || (!userExplicitMicMute && audioManager.isMicrophoneMute()))) {
            try {
                audioManager.setMicrophoneMute(false);
                boolean actualMuted = audioManager.isMicrophoneMute();
                recordVoiceDiag("mic_restored", "reason=" + reason + " actualMuted=" + actualMuted);
            } catch (Exception e) {
                recordVoiceDiag("mic_restore_err", String.valueOf(e.getMessage()));
            }
        }
        micMutedByAdeetSpeech = false;
        boolean skipWakeResume = "stt_start".equals(reason) || "stop_speaking_for_stt".equals(reason) || "cancel_for_stt".equals(reason) || globalVoiceConvoActive || globalInlineMicBusy || callAssistantActive;
        if (!isListeningInline && !isBindingInlineStt && !isProcessingInlineStt && !skipWakeResume && WakeWordService.isRunning()) {
            try {
                Intent r = new Intent(activity, WakeWordService.class);
                r.setAction(WakeWordService.ACTION_RESUME_AFTER_STT);
                activity.startService(r);
            } catch (Exception ignored) {}
        }
    }

    private boolean requestAudioFocusForSpeech(boolean useCallRoute) {
        if (audioManager == null) return true;
        try {
            int res;
            int streamType = useCallRoute ? AudioManager.STREAM_VOICE_CALL : AudioManager.STREAM_MUSIC;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                AudioAttributes attrs = new AudioAttributes.Builder()
                    .setUsage(useCallRoute ? AudioAttributes.USAGE_VOICE_COMMUNICATION : AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build();
                focusRequest = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                    .setAudioAttributes(attrs)
                    .setAcceptsDelayedFocusGain(false)
                    .setOnAudioFocusChangeListener(focusListener)
                    .build();
                res = audioManager.requestAudioFocus(focusRequest);
            } else {
                res = audioManager.requestAudioFocus(
                    focusListener,
                    streamType,
                    AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK
                );
            }
            hasAudioFocus = (res == AudioManager.AUDIOFOCUS_REQUEST_GRANTED);
            recordVoiceDiag("audio_focus_req", "res=" + res + " callRoute=" + useCallRoute);
            if (!hasAudioFocus && res != AudioManager.AUDIOFOCUS_REQUEST_DELAYED && useCallRoute) {
                // During active cellular calls Telecom holds exclusive focus; proceed locally rather than going silent.
                recordVoiceDiag("audio_focus_call_bypass", "res=" + res);
                return true;
            }
            return hasAudioFocus || (res == AudioManager.AUDIOFOCUS_REQUEST_DELAYED);
        } catch (Exception e) {
            recordVoiceDiag("audio_focus_exc", String.valueOf(e.getMessage()));
            return true;
        }
    }

    private void abandonAudioFocus() {
        if (audioManager == null || !hasAudioFocus) return;
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && focusRequest != null) {
                audioManager.abandonAudioFocusRequest(focusRequest);
            } else {
                audioManager.abandonAudioFocus(focusListener);
            }
        } catch (Exception ignored) {}
        hasAudioFocus = false;
    }

    private synchronized void initTextToSpeech() {
        if (ttsInitializing) return;
        ttsInitializing = true;
        recordVoiceDiag("tts_init_start", "");
        try {
            if (tts != null) {
                try { tts.shutdown(); } catch (Exception ignored) {}
                tts = null;
            }
            ttsInitialized = false;
            tts = new TextToSpeech(activity.getApplicationContext(), new TextToSpeech.OnInitListener() {
                @Override
                public void onInit(int status) {
                    ttsInitializing = false;
                    if (status == TextToSpeech.SUCCESS) {
                        ttsInitialized = true;
                        recordVoiceDiag("tts_init_ok", "engine=" + (tts != null ? tts.getDefaultEngine() : ""));
                        try {
                            tts.setLanguage(new Locale("en", "IN"));
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                                tts.setAudioAttributes(new AudioAttributes.Builder()
                                    .setUsage(AudioAttributes.USAGE_MEDIA)
                                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                    .build());
                            }
                            tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                                @Override
                                public void onStart(String utteranceId) {
                                    if (utteranceId == null || !utteranceId.equals(activeUtteranceId)) return;
                                    ttsSpeakingActive = true;
                                    // Abort any lingering inline recognizer before speaker sound starts to prevent self-echo loop.
                                    if (isListeningInline || isBindingInlineStt) {
                                        cancelSpeechInputForLifecycle("tts_barge_in_guard");
                                    }
                                    muteOwnerMicDuringSpeech();
                                    recordVoiceDiag("tts_on_start", "chunk=" + currentChunkIdx);
                                    emitTtsState("speaking", "");
                                }

                                @Override
                                public void onDone(String utteranceId) {
                                    if (utteranceId == null || !utteranceId.equals(activeUtteranceId)) return;
                                    recordVoiceDiag("tts_on_done", "chunk=" + currentChunkIdx + "/" + speechQueue.size() + " streamOpen=" + streamSpeechOpen);
                                    if (!ttsPaused && currentChunkIdx + 1 < speechQueue.size()) {
                                        currentChunkIdx++;
                                        speakCurrentChunkOnUi();
                                    } else if (!ttsPaused && streamSpeechOpen) {
                                        currentChunkIdx = speechQueue.size();
                                        activeUtteranceId = "";
                                        ttsSpeakingActive = false;
                                    } else if (!ttsPaused) {
                                        ttsSpeakingActive = false;
                                        inCallSpeechActive = false;
                                        currentSpeechCallRoute = false;
                                        streamSpeechOpen = false;
                                        activeUtteranceId = "";
                                        ensureOwnerMicRestored("tts_done");
                                        abandonAudioFocus();
                                        emitTtsState("idle", "");
                                    }
                                }

                                @Override
                                public void onError(String utteranceId) {
                                    onError(utteranceId, -1);
                                }

                                @Override
                                public void onError(String utteranceId, int errorCode) {
                                    if (utteranceId == null || !utteranceId.equals(activeUtteranceId)) return;
                                    recordVoiceDiag("tts_on_error", "code=" + errorCode);
                                    ttsSpeakingActive = false;
                                    inCallSpeechActive = false;
                                    currentSpeechCallRoute = false;
                                    activeUtteranceId = "";
                                    ensureOwnerMicRestored("tts_error");
                                    abandonAudioFocus();
                                    emitTtsState("error", "Device speech output error (" + errorCode + ").");
                                }
                            });
                            if (!pendingSpeakText.isEmpty()) {
                                final String pt = pendingSpeakText;
                                final String pl = pendingSpeakLang;
                                pendingSpeakText = "";
                                pendingSpeakLang = "";
                                speak(pt, pl);
                            }
                        } catch (Exception ex) {
                            recordVoiceDiag("tts_setup_err", String.valueOf(ex.getMessage()));
                        }
                    } else {
                        ttsInitialized = false;
                        recordVoiceDiag("tts_init_fail", "status=" + status);
                        ensureOwnerMicRestored("tts_init_fail");
                        emitTtsState("error", "Android Text-to-Speech unavailable (status " + status + "). Check device TTS settings.");
                    }
                }
            });
        } catch (Exception e) {
            ttsInitializing = false;
            recordVoiceDiag("tts_init_exc", String.valueOf(e.getMessage()));
            Log.w(TAG, "Failed to initialize TTS", e);
        }
    }

    private static final Pattern DEVANAGARI_PATTERN = Pattern.compile("[\\u0900-\\u097F]");
    private static final Pattern WORD_PATTERN = Pattern.compile("\\b[a-z]+\\b");
    private static final Set<String> HINGLISH_STRONG = new HashSet<>(Arrays.asList(
        "haan", "han", "nahi", "nahin", "na", "kya", "kaise", "kaisa", "kaisi",
        "hai", "hain", "hun", "hoon", "tha", "thi", "the", "mera", "meri", "mere",
        "tera", "teri", "tere", "apna", "apni", "apne", "tum", "aap", "yaar",
        "bhai", "dost", "baat", "samajh", "batao", "bata", "karo", "karna",
        "karenge", "karunga", "raha", "rahi", "rahe", "gaya", "gayi", "gaye",
        "hoga", "hogi", "honge", "sab", "bahut", "bohot", "acha", "achha",
        "accha", "theek", "thik", "bilkul", "chalo", "dekho", "suno", "mat",
        "abhi", "kal", "aaj", "kyu", "kyun", "kyunki", "lekin", "agar", "phir",
        "fir", "kuch", "koi", "yeh", "ye", "woh", "wo", "kaun", "kaha", "kahan",
        "kab", "kitna", "chahiye", "chahta", "chahti", "lagta", "lagti", "pata",
        "matlab", "tension", "jaldi", "arrey", "arre", "oye", "namaste",
        "shukriya", "dhanyavaad", "mast", "badiya", "badhiya", "sahi", "galat",
        "bol", "bolo", "bolna", "sun", "chal", "chalta", "chalti", "kar", "kiya",
        "diye", "diya", "liya", "liye", "mujhe", "tujhe", "tumhe", "unhe", "hame",
        "hume", "hamara", "humara", "isko", "usko", "iske", "uske", "yahan",
        "wahan", "idhar", "udhar", "thoda", "thodi", "zyada", "jyada", "kam",
        "waise", "aise", "jaise", "tabhi", "jab", "tab", "subah", "shaam", "raat"
    ));
    private static final Set<String> HINGLISH_WEAK = new HashSet<>(Arrays.asList(
        "lo", "do", "de", "le", "re", "ya", "ji", "se", "ko", "ka", "ki", "ke",
        "me", "mein", "par", "pe", "toh", "hi", "bhi", "ho", "ne"
    ));

    public static String detectSpeechLanguage(String text, String requestedLang) {
        if (requestedLang != null) {
            String rl = requestedLang.trim().toLowerCase(Locale.US);
            if ("hi".equals(rl) || "hi-in".equals(rl) || "hinglish".equals(rl)) return "hi-IN";
            if ("en-in".equals(rl)) return "en-IN";
            if ("ta-in".equals(rl) || "ta".equals(rl)) return "ta-IN";
            if ("te-in".equals(rl) || "te".equals(rl)) return "te-IN";
            if ("bn-in".equals(rl) || "bn".equals(rl)) return "bn-IN";
            if ("mr-in".equals(rl) || "mr".equals(rl)) return "mr-IN";
            if ("gu-in".equals(rl) || "gu".equals(rl)) return "gu-IN";
            if ("kn-in".equals(rl) || "kn".equals(rl)) return "kn-IN";
            if ("ml-in".equals(rl) || "ml".equals(rl)) return "ml-IN";
            if ("pa-in".equals(rl) || "pa".equals(rl)) return "pa-IN";
            if ("ur-in".equals(rl) || "ur".equals(rl)) return "ur-IN";
            if ("ar-sa".equals(rl) || "ar".equals(rl)) return "ar-SA";
            if ("es-es".equals(rl) || "es".equals(rl)) return "es-ES";
            if ("fr-fr".equals(rl) || "fr".equals(rl)) return "fr-FR";
            if ("en".equals(rl) || "en-us".equals(rl)) {
                if (text != null && DEVANAGARI_PATTERN.matcher(text).find()) return "hi-IN";
                return "en-US";
            }
        }
        if (text == null || text.trim().isEmpty()) return "en-US";
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (c >= '\u0B80' && c <= '\u0BFF') return "ta-IN";
            if (c >= '\u0C00' && c <= '\u0C7F') return "te-IN";
            if (c >= '\u0980' && c <= '\u09FF') return "bn-IN";
            if (c >= '\u0A80' && c <= '\u0AFF') return "gu-IN";
            if (c >= '\u0C80' && c <= '\u0CFF') return "kn-IN";
            if (c >= '\u0D00' && c <= '\u0D7F') return "ml-IN";
            if (c >= '\u0A00' && c <= '\u0A7F') return "pa-IN";
            if (c >= '\u0600' && c <= '\u06FF') {
                return (text.contains("پ") || text.contains("چ") || text.contains("ے") || text.contains("ٹ") || text.contains("ہ")) ? "ur-IN" : "ar-SA";
            }
        }
        if (DEVANAGARI_PATTERN.matcher(text).find()) {
            if (text.contains("आहे") || text.contains("नाही") || text.contains("माझं") || text.contains("तुम्ही")) return "mr-IN";
            return "hi-IN";
        }
        Matcher m = WORD_PATTERN.matcher(text.toLowerCase(Locale.US));
        int strongCount = 0;
        int weakCount = 0;
        int total = 0;
        while (m.find()) {
            total++;
            String w = m.group();
            if (HINGLISH_STRONG.contains(w)) strongCount++;
            else if (HINGLISH_WEAK.contains(w)) weakCount++;
        }
        if (strongCount >= 2 || (strongCount >= 1 && weakCount >= 1) || (strongCount == 1 && total <= 6)) {
            return "hi-IN";
        }
        return "en-US";
    }

    public static List<String> sanitizeAndSplitSpeechChunks(String raw) {
        List<String> out = new ArrayList<>();
        if (raw == null) return out;
        String cleaned = raw
            .replaceAll("\\[\\[(?:PHONE_)?ACTION:[\\s\\S]*?(?:\\]\\]|$)", " ")
            .replaceAll("<think>[\\s\\S]*?(?:</think>|$)", " ")
            .replaceAll("(?is)<\\s*(script|style|iframe|object|embed)\\b[^>]*>[\\s\\S]*?<\\s*/\\s*\\1\\s*>", " ")
            .replaceAll("```[\\s\\S]*?```", " Code block omitted. ")
            .replaceAll("\\[([^\\]]+)\\]\\((https?://[^)]+)\\)", "$1")
            .replaceAll("`([^`]+)`", "$1")
            .replaceAll("&lt;/?[a-zA-Z][a-zA-Z0-9:-]*[^&]*?&gt;", " ")
            .replaceAll("&nbsp;|&amp;", " ")
            .replaceAll("<[^>]+>", " ")
            .replace("\\\\n", ". ")
            .replace("\\n", ". ")
            .replaceAll("https?://\\S+", "")
            .replaceAll("[*#_`~•▪►]+", " ")
            .replaceAll("([!?]){2,}", "$1")
            .replaceAll("\\bA\\.P\\.I\\.?\\b", "A P I")
            .replaceAll("\\s+", " ")
            .trim();
        if (cleaned.isEmpty()) return out;

        String[] sentences = cleaned.split("(?<=[.!?।])\\s+");
        StringBuilder cur = new StringBuilder();
        for (String s : sentences) {
            String trimmed = s.trim();
            if (trimmed.isEmpty()) continue;
            int limit = out.isEmpty() ? 95 : 280;
            if (cur.length() + trimmed.length() + 1 <= limit) {
                if (cur.length() > 0) cur.append(' ');
                cur.append(trimmed);
            } else {
                if (cur.length() > 0) {
                    out.add(cur.toString());
                    cur.setLength(0);
                }
                if (trimmed.length() <= 300) {
                    cur.append(trimmed);
                } else {
                    String[] words = trimmed.split("\\s+");
                    for (String w : words) {
                        if (cur.length() + w.length() + 1 > 280 && cur.length() > 0) {
                            out.add(cur.toString());
                            cur.setLength(0);
                        }
                        if (cur.length() > 0) cur.append(' ');
                        cur.append(w);
                    }
                }
            }
        }
        if (cur.length() > 0) out.add(cur.toString());
        return out;
    }

    private List<String> splitIntoSpeechChunks(String raw) {
        return sanitizeAndSplitSpeechChunks(raw);
    }

    private Locale resolvePreferredLocaleAndLockVoice(String targetLang) {
        List<Locale> candList = new ArrayList<>();
        if (targetLang != null && !targetLang.trim().isEmpty()) {
            try {
                Locale req = Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP
                    ? Locale.forLanguageTag(targetLang.trim())
                    : new Locale(targetLang.trim());
                if (req != null && !req.getLanguage().isEmpty()) candList.add(req);
            } catch (Exception ignored) {}
        }
        if ("hi-IN".equalsIgnoreCase(targetLang)) {
            candList.add(new Locale("hi", "IN"));
        }
        candList.add(new Locale("en", "IN"));
        candList.add(Locale.US);
        Locale[] candidates = candList.toArray(new Locale[0]);

        Locale chosen = Locale.US;
        boolean usedFallbackLocale = false;
        for (int i = 0; i < candidates.length; i++) {
            int avail = tts.isLanguageAvailable(candidates[i]);
            if (avail >= TextToSpeech.LANG_AVAILABLE) {
                chosen = candidates[i];
                usedFallbackLocale = (i > 0);
                break;
            }
        }

        lockedVoice = null;
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                Set<Voice> voices = tts.getVoices();
                if (voices != null) {
                    String preferredVoiceName = prefs.getString("preferred_voice_name", "");
                    if (!preferredVoiceName.isEmpty()) {
                        for (Voice v : voices) {
                            if (v != null && preferredVoiceName.equals(v.getName())) {
                                lockedVoice = v;
                                chosen = v.getLocale() != null ? v.getLocale() : chosen;
                                break;
                            }
                        }
                    }
                    if (lockedVoice == null) {
                        Voice best = null;
                        int bestScore = Integer.MIN_VALUE;
                        for (Voice v : voices) {
                            if (v == null || v.getLocale() == null) continue;
                            Locale vl = v.getLocale();
                            if (!vl.getLanguage().equalsIgnoreCase(chosen.getLanguage())) continue;
                            int score = 0;
                            if (vl.getCountry().equalsIgnoreCase(chosen.getCountry())) score += 50;
                            if (v.getQuality() >= Voice.QUALITY_HIGH) score += 25;
                            else if (v.getQuality() >= Voice.QUALITY_NORMAL) score += 10;
                            if (!v.isNetworkConnectionRequired()) score += 15;
                            String vn = v.getName() != null ? v.getName().toLowerCase(Locale.US) : "";
                            if (vn.contains("neural") || vn.contains("wavenet") || vn.contains("network") || vn.contains("-x-")) score += 8;
                            // Apply user gender preference (defaults to Male Hinglish/Indian natural voices)
                            String genderPref = prefs.getString("voice_gender_pref", "auto");
                            boolean isMaleName = vn.contains("male") || vn.contains("hemant") || vn.contains("prabhat") || vn.contains("madhur") || vn.contains("ravi") || vn.contains("-hie-") || vn.contains("-hid-") || vn.contains("-end-") || vn.contains("-enc-") || vn.contains("-ene-") || vn.contains("-m-");
                            boolean isFemaleName = vn.contains("female") || vn.contains("swara") || vn.contains("neerja") || vn.contains("-hia-") || vn.contains("-hib-") || vn.contains("-hic-") || vn.contains("-ena-") || vn.contains("-f-");
                            if ("female".equals(genderPref)) {
                                if (isFemaleName) score += 50;
                                if (isMaleName) score -= 30;
                            } else if ("male".equals(genderPref)) {
                                if (isMaleName) score += 50;
                                if (isFemaleName) score -= 30;
                            } else {
                                if (isMaleName) score += 38;
                                if (isFemaleName) score -= 14;
                            }
                            if (score > bestScore) {
                                bestScore = score;
                                best = v;
                            }
                        }
                        lockedVoice = best;
                    }
                }
            }
        } catch (Exception ignored) {}

        try {
            tts.setLanguage(chosen);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP && lockedVoice != null) {
                tts.setVoice(lockedVoice);
            }
        } catch (Exception ignored) {}

        if (usedFallbackLocale && "hi-IN".equalsIgnoreCase(targetLang)) {
            emitTtsState("speaking", "Hindi offline voice pack missing; using " + chosen.toLanguageTag() + ".");
        }
        return chosen;
    }

    private void speakCurrentChunkOnUi() {
        final long sessionToken = currentSpeechSession;
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (!ttsInitialized || tts == null || ttsPaused || sessionToken != currentSpeechSession || currentChunkIdx >= speechQueue.size()) return;
                try {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP && lockedVoice != null) {
                        tts.setVoice(lockedVoice);
                    }
                    tts.setSpeechRate(speechRate);
                    tts.setPitch(speechPitch);
                    String chunk = speechQueue.get(currentChunkIdx);
                    String uttId = "adeet_c_" + sessionToken + "_" + currentChunkIdx + "_" + System.nanoTime();
                    activeUtteranceId = uttId;
                    Bundle params = new Bundle();
                    params.putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, uttId);
                    params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, speechVolume);
                    if (currentSpeechCallRoute) {
                        params.putInt(TextToSpeech.Engine.KEY_PARAM_STREAM, AudioManager.STREAM_VOICE_CALL);
                    }
                    int res = tts.speak(chunk, TextToSpeech.QUEUE_FLUSH, params, uttId);
                    if (res != TextToSpeech.SUCCESS) {
                        recordVoiceDiag("tts_speak_retry_nolock", "res=" + res);
                        lockedVoice = null;
                        tts.setLanguage("hi-IN".equalsIgnoreCase(currentLang) ? new Locale("hi", "IN") : Locale.US);
                        res = tts.speak(chunk, TextToSpeech.QUEUE_FLUSH, params, uttId);
                    }
                    if (res != TextToSpeech.SUCCESS) {
                        recordVoiceDiag("tts_speak_failed", "res=" + res);
                        ttsSpeakingActive = false;
                        inCallSpeechActive = false;
                        currentSpeechCallRoute = false;
                        activeUtteranceId = "";
                        ensureOwnerMicRestored("tts_speak_failed");
                        abandonAudioFocus();
                        emitTtsState("error", "TTS playback failed (code " + res + "). Reinitializing speech engine...");
                        initTextToSpeech();
                    }
                } catch (Exception e) {
                    recordVoiceDiag("tts_speak_exc", String.valueOf(e.getMessage()));
                    ensureOwnerMicRestored("tts_speak_exc");
                    emitTtsState("error", "TTS error: " + e.getMessage());
                }
            }
        });
    }

    private void stopNeuralMediaPlayerLocked() {
        neuralPlayToken++;
        if (neuralVoicePlayer != null) {
            try {
                if (neuralVoicePlayer.isPlaying()) neuralVoicePlayer.stop();
                neuralVoicePlayer.reset();
                neuralVoicePlayer.release();
            } catch (Exception ignored) {}
            neuralVoicePlayer = null;
        }
    }

    private boolean tryPlayServerNeuralTts(final String cleanSpokenText, final String resolvedLang, final Runnable fallbackToDeviceTts) {
        if (!prefs.getBoolean("server_voice_enabled", false)) return false;
        if (isCallAudioModeActive() || !isNetworkAvailable()) return false;
        final String backend = getBackendUrl();
        if (backend == null || backend.isEmpty() || !backend.startsWith("https://")) return false;
        if (cleanSpokenText.length() > 900) return false;
        final long myToken = ++neuralPlayToken;
        final String token = getSessionToken();
        final String style = getSpeechStyle();
        final String gender = getVoiceGenderPref();
        emitTtsState("speaking", "Neural Voice");
        new Thread(new Runnable() {
            @Override
            public void run() {
                File tmpAudio = null;
                HttpURLConnection conn = null;
                try {
                    URL url = new URL(backend + "/api/tts");
                    conn = (HttpURLConnection) url.openConnection();
                    conn.setRequestMethod("POST");
                    conn.setConnectTimeout(4500);
                    conn.setReadTimeout(9000);
                    conn.setDoOutput(true);
                    conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
                    if (token != null && !token.isEmpty()) {
                        conn.setRequestProperty("Authorization", "Bearer " + token);
                    }
                    JSONObject body = new JSONObject();
                    body.put("text", cleanSpokenText);
                    body.put("lang", resolvedLang);
                    body.put("style", style);
                    body.put("gender", gender);
                    byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                    try (OutputStream os = conn.getOutputStream()) {
                        os.write(bytes);
                    }
                    int code = conn.getResponseCode();
                    if (code != 200 || myToken != neuralPlayToken) {
                        if (myToken == neuralPlayToken) activity.runOnUiThread(fallbackToDeviceTts);
                        return;
                    }
                    tmpAudio = new File(activity.getCacheDir(), "adeet_tts_" + myToken + ".mp3");
                    try (InputStream is = conn.getInputStream(); FileOutputStream fos = new FileOutputStream(tmpAudio)) {
                        byte[] buf = new byte[8192];
                        int n;
                        int total = 0;
                        while ((n = is.read(buf)) > 0) {
                            if (myToken != neuralPlayToken) return;
                            fos.write(buf, 0, n);
                            total += n;
                        }
                        if (total < 128) {
                            activity.runOnUiThread(fallbackToDeviceTts);
                            return;
                        }
                    }
                    final File readyFile = tmpAudio;
                    activity.runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (myToken != neuralPlayToken) {
                                try { readyFile.delete(); } catch (Exception ignored) {}
                                return;
                            }
                            try {
                                if (tts != null) tts.stop();
                                stopNeuralMediaPlayerLocked();
                                neuralPlayToken = myToken;
                                requestAudioFocusForSpeech(false);
                                muteOwnerMicDuringSpeech();
                                MediaPlayer mp = new MediaPlayer();
                                mp.setAudioAttributes(new AudioAttributes.Builder()
                                    .setUsage(AudioAttributes.USAGE_MEDIA)
                                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                    .build());
                                mp.setDataSource(readyFile.getAbsolutePath());
                                mp.setVolume(speechVolume, speechVolume);
                                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && Math.abs(speechRate - 1.0f) > 0.04f) {
                                    mp.setPlaybackParams(mp.getPlaybackParams().setSpeed(Math.max(0.6f, Math.min(2.0f, speechRate))));
                                }
                                mp.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                                    @Override
                                    public void onCompletion(MediaPlayer m) {
                                        stopNeuralMediaPlayerLocked();
                                        ensureOwnerMicRestored("neural_tts_done");
                                        abandonAudioFocus();
                                        emitTtsState("idle", "");
                                        try { readyFile.delete(); } catch (Exception ignored) {}
                                    }
                                });
                                mp.setOnErrorListener(new MediaPlayer.OnErrorListener() {
                                    @Override
                                    public boolean onError(MediaPlayer m, int what, int extra) {
                                        stopNeuralMediaPlayerLocked();
                                        try { readyFile.delete(); } catch (Exception ignored) {}
                                        fallbackToDeviceTts.run();
                                        return true;
                                    }
                                });
                                mp.prepare();
                                neuralVoicePlayer = mp;
                                ttsSpeakingActive = true;
                                mp.start();
                            } catch (Exception playEx) {
                                recordVoiceDiag("neural_play_err", String.valueOf(playEx.getMessage()));
                                try { readyFile.delete(); } catch (Exception ignored) {}
                                fallbackToDeviceTts.run();
                            }
                        }
                    });
                } catch (Exception netEx) {
                    if (tmpAudio != null) { try { tmpAudio.delete(); } catch (Exception ignored) {} }
                    if (myToken == neuralPlayToken) {
                        activity.runOnUiThread(fallbackToDeviceTts);
                    }
                } finally {
                    if (conn != null) conn.disconnect();
                }
            }
        }).start();
        return true;
    }

    // ----------------------------------------------------------
    // 1. Phone-Native Voice Synthesis & Inline Recognition
    // ----------------------------------------------------------

    @JavascriptInterface
    public void speak(final String text, final String lang) {
        if (text == null || text.trim().isEmpty()) return;
        final String trimmed = text.trim();
        final int textHash = trimmed.hashCode();
        final long nowMs = System.currentTimeMillis();
        if (textHash == lastSpeakBurstHash && (nowMs - lastSpeakBurstAtMs) < 1200L && ttsSpeakingActive) {
            recordVoiceDiag("speak_burst_suppressed", "dtMs=" + (nowMs - lastSpeakBurstAtMs));
            return;
        }
        lastSpeakBurstHash = textHash;
        lastSpeakBurstAtMs = nowMs;
        final List<String> chunks = splitIntoSpeechChunks(trimmed);
        if (chunks.isEmpty()) return;
        final String resolvedLang = detectSpeechLanguage(trimmed, lang);
        recordVoiceDiag("speak_req", "chunks=" + chunks.size() + " lang=" + resolvedLang);
        final Runnable speakWithDeviceTts = new Runnable() {
            @Override
            public void run() {
                stopNeuralMediaPlayerLocked();
                final boolean callModeActive = isCallAudioModeActive();
                final int modeNow = audioManager != null ? audioManager.getMode() : AudioManager.MODE_NORMAL;
                if (!ttsInitialized || tts == null) {
                    recordVoiceDiag("tts_queued_pending_init", "mode=" + modeNow + " callMode=" + callModeActive);
                    pendingSpeakText = text;
                    pendingSpeakLang = lang != null ? lang : "auto";
                    initTextToSpeech();
                    return;
                }
                final int streamType = callModeActive ? AudioManager.STREAM_VOICE_CALL : AudioManager.STREAM_MUSIC;
                final int volNow = audioManager != null ? audioManager.getStreamVolume(streamType) : -1;
                final int volMax = audioManager != null ? audioManager.getStreamMaxVolume(streamType) : -1;
                recordVoiceDiag("speak_route", "mode=" + modeNow + " callMode=" + callModeActive + " route=" + resolveActiveAudioRouteLabel() + " vol=" + volNow + "/" + volMax);
                if (volNow == 0) {
                    recordVoiceDiag(callModeActive ? "call_vol_zero" : "media_vol_zero", "");
                    emitTtsState("error", callModeActive
                        ? "Phone Call volume is 0 (muted). Raise Call volume to hear Adeet."
                        : "Phone Media volume is 0 (muted). Raise Media volume to hear Adeet.");
                }
                if (!requestAudioFocusForSpeech(callModeActive)) {
                    recordVoiceDiag("focus_denied", "");
                    emitTtsState("error", "Audio focus denied by another active audio session.");
                    return;
                }
                try {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                        tts.setAudioAttributes(new AudioAttributes.Builder()
                            .setUsage(callModeActive ? AudioAttributes.USAGE_VOICE_COMMUNICATION : AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build());
                    }
                    if (!callModeActive && audioManager != null) {
                        audioManager.setMode(AudioManager.MODE_NORMAL);
                    }
                    currentSpeechSession++;
                    streamSpeechOpen = false;
                    tts.stop();
                    ttsPaused = false;
                    pausedByCallAudio = false;
                    ttsSpeakingActive = true;
                    inCallSpeechActive = callModeActive;
                    currentSpeechCallRoute = callModeActive;
                    currentLang = resolvedLang;
                    resolvePreferredLocaleAndLockVoice(currentLang);
                    speechQueue.clear();
                    speechQueue.addAll(chunks);
                    currentChunkIdx = 0;
                    muteOwnerMicDuringSpeech();
                    speakCurrentChunkOnUi();
                } catch (Exception e) {
                    inCallSpeechActive = false;
                    currentSpeechCallRoute = false;
                    recordVoiceDiag("speak_setup_exc", String.valueOf(e.getMessage()));
                    ensureOwnerMicRestored("speak_setup_exc");
                    emitTtsState("error", "Voice playback failed: " + e.getMessage());
                }
            }
        };
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (tryPlayServerNeuralTts(String.join(" ", chunks), resolvedLang, speakWithDeviceTts)) {
                    return;
                }
                speakWithDeviceTts.run();
            }
        });
    }

    @JavascriptInterface
    public void pauseSpeaking() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (tts != null && ttsSpeakingActive && !ttsPaused) {
                    ttsPaused = true;
                    try { tts.stop(); } catch (Exception ignored) {}
                    ensureOwnerMicRestored("tts_paused");
                    emitTtsState("paused", "");
                }
            }
        });
    }

    @JavascriptInterface
    public void resumeSpeaking() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (tts != null && ttsPaused && currentChunkIdx < speechQueue.size()) {
                    boolean callMode = isCallAudioModeActive();
                    requestAudioFocusForSpeech(callMode);
                    ttsPaused = false;
                    ttsSpeakingActive = true;
                    inCallSpeechActive = callMode;
                    currentSpeechCallRoute = callMode;
                    muteOwnerMicDuringSpeech();
                    emitTtsState("speaking", "");
                    speakCurrentChunkOnUi();
                }
            }
        });
    }

    @JavascriptInterface
    public void setVoiceSpeed(float rate) {
        if (rate >= 0.5f && rate <= 2.5f) {
            this.speechRate = rate;
            prefs.edit().putFloat("speech_rate", rate).apply();
            if (tts != null) tts.setSpeechRate(rate);
        }
    }

    @JavascriptInterface
    public void setVoicePitch(float pitch) {
        if (pitch >= 0.5f && pitch <= 2.0f) {
            this.speechPitch = pitch;
            prefs.edit().putFloat("speech_pitch", pitch).apply();
            if (tts != null) tts.setPitch(pitch);
        }
    }

    @JavascriptInterface
    public float getVoiceSpeed() { return this.speechRate; }

    @JavascriptInterface
    public float getVoicePitch() { return this.speechPitch; }

    @JavascriptInterface
    public void setVoiceVolume(float volume) {
        float clamped = Math.max(0.1f, Math.min(1.0f, volume));
        this.speechVolume = clamped;
        prefs.edit().putFloat("speech_volume", clamped).apply();
    }

    @JavascriptInterface
    public float getVoiceVolume() { return this.speechVolume; }

    @JavascriptInterface
    public void speakStreamChunk(final String text, final String lang, final boolean startNew) {
        if (text == null || text.trim().isEmpty()) return;
        final List<String> chunks = splitIntoSpeechChunks(text.trim());
        if (chunks.isEmpty()) return;
        final String resolvedLang = detectSpeechLanguage(text.trim(), lang);
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                final boolean callModeActive = isCallAudioModeActive();
                if (!ttsInitialized || tts == null) {
                    if (startNew) {
                        pendingSpeakText = text;
                        pendingSpeakLang = lang != null ? lang : "auto";
                    } else if (!pendingSpeakText.isEmpty()) {
                        pendingSpeakText = pendingSpeakText + " " + text.trim();
                    }
                    initTextToSpeech();
                    return;
                }
                if (startNew || !streamSpeechOpen) {
                    if (!requestAudioFocusForSpeech(callModeActive)) {
                        recordVoiceDiag("stream_focus_denied", "");
                        return;
                    }
                    try {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                            tts.setAudioAttributes(new AudioAttributes.Builder()
                                .setUsage(callModeActive ? AudioAttributes.USAGE_VOICE_COMMUNICATION : AudioAttributes.USAGE_MEDIA)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                .build());
                        }
                        if (!callModeActive && audioManager != null) {
                            audioManager.setMode(AudioManager.MODE_NORMAL);
                        }
                        currentSpeechSession++;
                        tts.stop();
                        ttsPaused = false;
                        pausedByCallAudio = false;
                        streamSpeechOpen = true;
                        ttsSpeakingActive = true;
                        inCallSpeechActive = callModeActive;
                        currentSpeechCallRoute = callModeActive;
                        currentLang = resolvedLang;
                        resolvePreferredLocaleAndLockVoice(currentLang);
                        speechQueue.clear();
                        speechQueue.addAll(chunks);
                        currentChunkIdx = 0;
                        muteOwnerMicDuringSpeech();
                        speakCurrentChunkOnUi();
                    } catch (Exception e) {
                        streamSpeechOpen = false;
                        ttsSpeakingActive = false;
                        recordVoiceDiag("stream_start_exc", String.valueOf(e.getMessage()));
                    }
                } else {
                    int prevSize = speechQueue.size();
                    speechQueue.addAll(chunks);
                    if (!ttsPaused && !ttsSpeakingActive && currentChunkIdx >= prevSize && currentChunkIdx < speechQueue.size()) {
                        ttsSpeakingActive = true;
                        muteOwnerMicDuringSpeech();
                        speakCurrentChunkOnUi();
                    }
                }
            }
        });
    }

    @JavascriptInterface
    public void finishSpeechStream() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                streamSpeechOpen = false;
                if (!ttsPaused && !ttsSpeakingActive && currentChunkIdx >= speechQueue.size()) {
                    inCallSpeechActive = false;
                    currentSpeechCallRoute = false;
                    activeUtteranceId = "";
                    ensureOwnerMicRestored("tts_stream_finished");
                    abandonAudioFocus();
                    emitTtsState("idle", "");
                }
            }
        });
    }

    @JavascriptInterface
    public String getAvailableVoicesJson() {
        JSONArray arr = new JSONArray();
        try {
            if (tts != null && ttsInitialized && Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                Set<Voice> voices = tts.getVoices();
                if (voices != null) {
                    for (Voice v : voices) {
                        if (v == null || v.getLocale() == null) continue;
                        String l = v.getLocale().getLanguage().toLowerCase(Locale.US);
                        if (!"hi".equals(l) && !"en".equals(l) && !"ta".equals(l) && !"te".equals(l) && !"bn".equals(l) && !"mr".equals(l) && !"gu".equals(l) && !"kn".equals(l) && !"ml".equals(l) && !"pa".equals(l) && !"ur".equals(l) && !"es".equals(l) && !"fr".equals(l) && !"ar".equals(l)) continue;
                        JSONObject o = new JSONObject();
                        String vn = v.getName();
                        String tag = v.getLocale().toLanguageTag();
                        o.put("name", vn);
                        o.put("locale", tag);
                        o.put("offline", !v.isNetworkConnectionRequired());
                        o.put("quality", v.getQuality());
                        String low = vn.toLowerCase(Locale.US);
                        boolean isNeural = low.contains("neural") || low.contains("wavenet") || low.contains("network") || low.contains("-x-");
                        o.put("neural", isNeural);
                        String gender = (low.contains("-hia-") || low.contains("-hib-") || low.contains("-hic-") || low.contains("-ena-") || low.contains("female") || low.contains("swara") || low.contains("neerja")) ? "female"
                            : ((low.contains("-hie-") || low.contains("-hid-") || low.contains("-end-") || low.contains("-enc-") || low.contains("-ene-") || low.contains("male") || low.contains("hemant") || low.contains("prabhat") || low.contains("madhur")) ? "male" : "neutral");
                        o.put("gender", gender);
                        String genderDisp = "female".equals(gender) ? "Female" : ("male".equals(gender) ? "Male" : "Standard");
                        String netBadge = !v.isNetworkConnectionRequired() ? "Offline" : "Neural Net";
                        o.put("label", tag + " · " + genderDisp + " [" + netBadge + "] (" + vn.replace("hi-in-x-", "").replace("en-in-x-", "") + ")");
                        arr.put(o);
                    }
                }
            }
        } catch (Exception ignored) {}
        return arr.toString();
    }

    @JavascriptInterface public String getPreferredVoice() { return prefs.getString("preferred_voice_name", ""); }
    @JavascriptInterface public void setPreferredVoice(String voiceName) { prefs.edit().putString("preferred_voice_name", voiceName != null ? voiceName.trim() : "").apply(); }
    @JavascriptInterface public String getVoiceGenderPref() { return prefs.getString("voice_gender_pref", "auto"); }
    @JavascriptInterface public void setVoiceGenderPref(String gender) {
        String g = gender != null ? gender.trim().toLowerCase(Locale.US) : "auto";
        if (!"male".equals(g) && !"female".equals(g)) g = "auto";
        prefs.edit().putString("voice_gender_pref", g).apply();
    }
    @JavascriptInterface public String getSpeechStyle() { return prefs.getString("speech_style", "natural"); }
    @JavascriptInterface public void setSpeechStyle(String style) {
        String s = style != null ? style.trim().toLowerCase(Locale.US) : "natural";
        prefs.edit().putString("speech_style", s).apply();
        if ("energetic".equals(s)) { setVoiceSpeed(1.12f); setVoicePitch(1.02f); }
        else if ("calm".equals(s)) { setVoiceSpeed(0.92f); setVoicePitch(0.90f); }
        else if ("expressive".equals(s)) { setVoiceSpeed(1.04f); setVoicePitch(1.06f); }
        else { setVoiceSpeed(1.0f); setVoicePitch(0.96f); }
    }

    @JavascriptInterface public boolean isServerVoiceConsentEnabled() { return prefs.getBoolean("server_voice_enabled", false); }
    @JavascriptInterface public void setServerVoiceConsent(boolean enabled) { prefs.edit().putBoolean("server_voice_enabled", enabled).apply(); }
    @JavascriptInterface public String getVoiceEngineCapabilitiesJson() {
        JSONObject o = new JSONObject();
        try {
            o.put("hasDeviceTts", ttsInitialized);
            String backend = getBackendUrl();
            o.put("hasServerTtsEndpoint", backend != null && backend.startsWith("https://"));
            o.put("serverVoiceConsent", prefs.getBoolean("server_voice_enabled", false));
            int neuralCount = 0;
            if (tts != null && ttsInitialized && Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP && tts.getVoices() != null) {
                for (Voice v : tts.getVoices()) {
                    if (v != null && v.getQuality() >= Voice.QUALITY_HIGH) neuralCount++;
                }
            }
            o.put("highQualityVoicesCount", neuralCount);
            File onnxDir = new File(activity.getFilesDir(), "voices");
            boolean hasLocalOnnx = false;
            if (onnxDir.isDirectory()) {
                File[] files = onnxDir.listFiles();
                if (files != null) {
                    for (File f : files) {
                        if (f.getName().endsWith(".onnx") && f.length() > 100000L) { hasLocalOnnx = true; break; }
                    }
                }
            }
            o.put("hasLocalOnnxModel", hasLocalOnnx);
        } catch (Exception ignored) {}
        return o.toString();
    }

    @JavascriptInterface
    public void stopSpeaking() {
        stopSpeakingInternal(true);
    }

    private void stopSpeakingInternal(final boolean allowWakeResume) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                currentSpeechSession++;
                stopNeuralMediaPlayerLocked();
                streamSpeechOpen = false;
                ttsPaused = false;
                pausedByCallAudio = false;
                ttsSpeakingActive = false;
                inCallSpeechActive = false;
                currentSpeechCallRoute = false;
                pendingSpeakText = "";
                pendingSpeakLang = "";
                activeUtteranceId = "";
                lockedVoice = null;
                speechQueue.clear();
                currentChunkIdx = 0;
                if (tts != null) {
                    try { tts.stop(); } catch (Exception ignored) {}
                    lastTtsStopAtMs = System.currentTimeMillis();
                }
                ensureOwnerMicRestored(allowWakeResume ? "stop_speaking" : "stop_speaking_for_stt");
                abandonAudioFocus();
                emitTtsState("idle", "");
            }
        });
    }

    public void onCallEndedCleanup() {
        callAssistantActive = false;
        globalVoiceConvoActive = false;
        globalInlineMicBusy = false;
        userExplicitMicMute = false;
        try {
            if (isInlineSpeechSessionPending()) {
                cancelSpeechInputForLifecycle("call_ended");
            }
            if (prefs.getBoolean("call_speaker_temp_on", false)) {
                if (audioManager != null) {
                    if (Build.VERSION.SDK_INT >= 31) {
                        try { audioManager.clearCommunicationDevice(); } catch (Exception ignored) {}
                    }
                    audioManager.setSpeakerphoneOn(false);
                }
                prefs.edit().putBoolean("call_speaker_temp_on", false).apply();
            }
        } catch (Exception ignored) {}
        stopSpeakingInternal(true);
        recordVoiceDiag("call_ended_cleanup", "actualMuted=" + (audioManager != null && audioManager.isMicrophoneMute()));
    }

    @JavascriptInterface
    public void stopVoice() { stopSpeaking(); }

    @JavascriptInterface
    public boolean isSpeaking() {
        return ttsSpeakingActive && !ttsPaused;
    }

    @JavascriptInterface
    public boolean isVoicePaused() {
        return ttsPaused;
    }

    @JavascriptInterface
    public boolean hasAudioPermission() {
        return activity.hasAudioPermission();
    }

    @JavascriptInterface
    public void requestAudioPermission() {
        activity.requestAudioPermission();
    }

    private static String describeSpeechError(int error) {
        switch (error) {
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT: return "Speech network timeout (code 1). Check internet or offline language pack.";
            case SpeechRecognizer.ERROR_NETWORK: return "Speech network error (code 2). Check internet or offline language pack.";
            case SpeechRecognizer.ERROR_AUDIO: return "Microphone capture error (code 3) — mic unavailable or held by active call.";
            case SpeechRecognizer.ERROR_SERVER: return "Speech recognition service server error (code 4).";
            case SpeechRecognizer.ERROR_CLIENT: return "Speech recognizer interrupted or client error (code 5).";
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT: return "No speech detected (timeout). Tap mic and try again.";
            case SpeechRecognizer.ERROR_NO_MATCH: return "No speech matched. Tap mic and try again.";
            case SpeechRecognizer.ERROR_RECOGNIZER_BUSY: return "Speech recognizer busy (code 8) — previous mic session still releasing.";
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS: return "Microphone permission denied (code 9).";
            case 10: return "Too many speech recognition requests (code 10). Try again in a moment.";
            case 11: return "Speech service disconnected (code 11). Reconnecting recognizer.";
            case 12: return "Selected speech language not supported (code 12).";
            case 13: return "Selected speech language pack unavailable (code 13).";
            default: return "Speech recognizer error (" + error + ").";
        }
    }

    private void cancelSttTimeouts() {
        if (sttReadyTimeoutTask != null) {
            mainSttHandler.removeCallbacks(sttReadyTimeoutTask);
            sttReadyTimeoutTask = null;
        }
        if (sttResultTimeoutTask != null) {
            mainSttHandler.removeCallbacks(sttResultTimeoutTask);
            sttResultTimeoutTask = null;
        }
    }

    private void cleanupInlineRecognizerLocked() {
        cancelSttTimeouts();
        isBindingInlineStt = false;
        isProcessingInlineStt = false;
        if (inlineRecognizer != null) {
            try { inlineRecognizer.destroy(); } catch (Exception ignored) {}
            inlineRecognizer = null;
        }
    }

    private boolean isScreenLockedNow() {
        try {
            KeyguardManager km = (KeyguardManager) activity.getSystemService(Context.KEYGUARD_SERVICE);
            if (km != null && km.isKeyguardLocked()) return true;
        } catch (Exception ignored) {}
        return false;
    }

    private String probeAudioRecordHardwareStatus() {
        if (!activity.hasAudioPermission()) return "no_permission";
        if (isCallAudioModeActive()) return "call_mode";
        if (WakeWordService.isRunning()) return "wake_service_active";
        AudioRecord testRec = null;
        try {
            int minBuf = Math.max(AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), 2048);
            testRec = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, minBuf);
            return (testRec.getState() == AudioRecord.STATE_INITIALIZED) ? "ok" : "init_failed";
        } catch (Exception e) {
            return "exception:" + e.getMessage();
        } finally {
            if (testRec != null) {
                try { testRec.release(); } catch (Exception ignored) {}
            }
        }
    }

    public boolean isInlineSpeechSessionPending() {
        return isListeningInline || isBindingInlineStt || isProcessingInlineStt;
    }

    public void cancelSpeechInputForLifecycle(String reason) {
        activeSttSession = sttSessionCounter.incrementAndGet();
        globalInlineMicBusy = false;
        recordVoiceDiag("stt_lifecycle_cancel", "reason=" + reason + " session=" + activeSttSession);
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                isListeningInline = false;
                cleanupInlineRecognizerLocked();
                emitSpeechState("cancelled", "");
            }
        });
    }

    private void resumeWakeWordIfAppropriate() {
        if (WakeWordService.isRunning() && !globalVoiceConvoActive && !globalInlineMicBusy && !callAssistantActive) {
            try {
                Intent r = new Intent(activity, WakeWordService.class);
                r.setAction(WakeWordService.ACTION_RESUME_AFTER_STT);
                activity.startService(r);
            } catch (Exception ignored) {}
        }
    }

    @JavascriptInterface
    public String getMicCaptureReadinessJson() {
        JSONObject o = new JSONObject();
        try {
            boolean hasPerm = activity.hasAudioPermission();
            boolean recAvail = SpeechRecognizer.isRecognitionAvailable(activity.getApplicationContext());
            boolean onDeviceAvail = Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(activity.getApplicationContext());
            boolean callMode = isCallAudioModeActive();
            int mode = audioManager != null ? audioManager.getMode() : AudioManager.MODE_NORMAL;
            boolean micMuted = audioManager != null && audioManager.isMicrophoneMute();
            boolean screenLocked = isScreenLockedNow();
            boolean online = isNetworkAvailable();
            String hwProbe = probeAudioRecordHardwareStatus();
            o.put("hasRecordAudio", hasPerm);
            o.put("recognitionAvailable", recAvail);
            o.put("onDeviceRecognitionAvailable", onDeviceAvail);
            o.put("audioMode", mode);
            o.put("callModeActive", callMode);
            o.put("isMicMuted", micMuted);
            o.put("userExplicitMicMute", userExplicitMicMute);
            o.put("ttsSpeakingActive", ttsSpeakingActive);
            o.put("wakeWordRunning", WakeWordService.isRunning());
            o.put("screenLocked", screenLocked);
            o.put("networkOnline", online);
            o.put("audioRecordProbe", hwProbe);
            boolean hwBlocked = "init_failed".equals(hwProbe);
            o.put("readyForManualMic", hasPerm && (recAvail || onDeviceAvail) && !screenLocked && !hwBlocked && !(micMuted && userExplicitMicMute));
        } catch (Exception ignored) {}
        return o.toString();
    }

    @JavascriptInterface
    public void startSpeechInput(final String lang) {
        final long mySttSession = sttSessionCounter.incrementAndGet();
        activeSttSession = mySttSession;
        globalInlineMicBusy = true;
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (mySttSession != activeSttSession) return;
                if (!activity.hasAudioPermission()) {
                    globalInlineMicBusy = false;
                    recordVoiceDiag("stt_perm_missing", "session=" + mySttSession);
                    emitSpeechState("permission_needed", "Microphone permission is required.");
                    activity.requestAudioPermission();
                    return;
                }
                if (isScreenLockedNow()) {
                    globalInlineMicBusy = false;
                    recordVoiceDiag("stt_blocked_locked", "session=" + mySttSession);
                    emitSpeechState("error", "Unlock device screen before using voice input.");
                    return;
                }
                if (userExplicitMicMute && audioManager != null && audioManager.isMicrophoneMute()) {
                    globalInlineMicBusy = false;
                    recordVoiceDiag("stt_blocked_user_mute", "session=" + mySttSession);
                    emitSpeechState("mic_muted", "Microphone is muted in Call Controls. Tap Mic: Muted to unmute before listening.");
                    return;
                }
                final boolean wasTtsPlaying = ttsSpeakingActive || (System.currentTimeMillis() - lastTtsStopAtMs < 200L);
                // Stop active TTS cleanly on barge-in without racing WakeWordService resume, and restore Adeet-applied mute.
                stopSpeakingInternal(false);
                ensureOwnerMicRestored("stt_start");
                if (audioManager != null && audioManager.isMicrophoneMute()) {
                    globalInlineMicBusy = false;
                    recordVoiceDiag("stt_hw_mic_muted", "session=" + mySttSession);
                    emitSpeechState("mic_muted", "Device microphone is still muted by OS privacy toggle or call controls.");
                    return;
                }
                boolean wakeTornDown = WakeWordService.pauseSynchronouslyForStt();
                boolean hadExistingRecognizer = (inlineRecognizer != null || isBindingInlineStt || isListeningInline || isProcessingInlineStt);
                cleanupInlineRecognizerLocked();
                isListeningInline = false;

                String reqLang = lang != null ? lang.trim() : "auto";
                String rlLow = reqLang.toLowerCase(Locale.US);
                final String localeTag;
                if ("hi".equals(rlLow) || "hi-in".equals(rlLow) || "hinglish".equals(rlLow)) localeTag = "hi-IN";
                else if ("en-us".equals(rlLow)) localeTag = "en-US";
                else if ("en-in".equals(rlLow) || "auto".equals(rlLow) || rlLow.isEmpty()) localeTag = "en-IN";
                else if (rlLow.matches("^[a-z]{2}-[a-z]{2}$")) localeTag = rlLow.substring(0, 2) + "-" + rlLow.substring(3, 5).toUpperCase(Locale.US);
                else if (rlLow.matches("^[a-z]{2}$")) localeTag = rlLow + "-IN";
                else localeTag = "en-IN";
                final boolean onlineNow = isNetworkAvailable();
                recordVoiceDiag("stt_start", "session=" + mySttSession + " lang=" + localeTag + " wakeTornDown=" + wakeTornDown + " hadRec=" + hadExistingRecognizer + " wasTts=" + wasTtsPlaying + " online=" + onlineNow + " mode=" + (audioManager != null ? audioManager.getMode() : -1));
                long settleDelayMs = 0L;
                if (wakeTornDown) settleDelayMs = Math.max(settleDelayMs, 200L);
                if (wasTtsPlaying) settleDelayMs = Math.max(settleDelayMs, 220L);
                if (hadExistingRecognizer) settleDelayMs = Math.max(settleDelayMs, 160L);

                if (settleDelayMs > 0L) {
                    emitSpeechState("listening", "Preparing microphone...");
                    mainSttHandler.postDelayed(new Runnable() {
                        @Override
                        public void run() {
                            if (mySttSession == activeSttSession) {
                                launchInlineRecognizerSession(mySttSession, localeTag, 0, !onlineNow);
                            }
                        }
                    }, settleDelayMs);
                } else {
                    launchInlineRecognizerSession(mySttSession, localeTag, 0, !onlineNow);
                }
            }
        });
    }

    private void launchInlineRecognizerSession(final long mySttSession, final String localeTag, final int retryCount, final boolean preferOffline) {
        if (mySttSession != activeSttSession) return;
        final boolean callMode = isCallAudioModeActive();
        final boolean onDeviceAvail = Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(activity.getApplicationContext());
        final boolean recAvail = SpeechRecognizer.isRecognitionAvailable(activity.getApplicationContext());
        if (recAvail || (preferOffline && onDeviceAvail)) {
            try {
                cleanupInlineRecognizerLocked();
                isBindingInlineStt = true;
                if (preferOffline && onDeviceAvail && Build.VERSION.SDK_INT >= 33) {
                    inlineRecognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(activity.getApplicationContext());
                } else {
                    inlineRecognizer = SpeechRecognizer.createSpeechRecognizer(activity.getApplicationContext());
                }
                inlineRecognizer.setRecognitionListener(new RecognitionListener() {
                    @Override public void onReadyForSpeech(Bundle params) {
                        if (mySttSession != activeSttSession) return;
                        cancelSttTimeouts();
                        isBindingInlineStt = false;
                        isProcessingInlineStt = false;
                        isListeningInline = true;
                        recordVoiceDiag("stt_ready", "session=" + mySttSession + " lang=" + localeTag + " offline=" + preferOffline);
                        String langLabel = "hi-IN".equals(localeTag) ? "Listening (Hindi)..." : ("en-US".equals(localeTag) ? "Listening (English)..." : "Listening (English / Hinglish)...");
                        emitSpeechState("listening", langLabel);
                    }
                    @Override public void onBeginningOfSpeech() {
                        if (mySttSession != activeSttSession) return;
                        emitSpeechState("listening", "Speaking...");
                    }
                    @Override public void onRmsChanged(float rmsdB) {
                        if (mySttSession != activeSttSession) return;
                        long nowRms = System.currentTimeMillis();
                        if ((nowRms - lastRmsEmitAtMs) >= 85L) {
                            lastRmsEmitAtMs = nowRms;
                            activity.emitJs("if (typeof window.onNativeMicLevel === 'function') { window.onNativeMicLevel(" + rmsdB + "); }");
                        }
                    }
                    @Override public void onBufferReceived(byte[] buffer) {}
                    @Override public void onEndOfSpeech() {
                        if (mySttSession != activeSttSession) return;
                        isListeningInline = false;
                        isProcessingInlineStt = true;
                        cancelSttTimeouts();
                        sttResultTimeoutTask = new Runnable() {
                            @Override public void run() {
                                if (mySttSession != activeSttSession) return;
                                activeSttSession = sttSessionCounter.incrementAndGet();
                                isListeningInline = false;
                                cleanupInlineRecognizerLocked();
                                resumeWakeWordIfAppropriate();
                                recordVoiceDiag("stt_result_timeout", "session=" + mySttSession);
                                emitSpeechState("error", "Speech recognition timed out waiting for result. Try again.");
                            }
                        };
                        mainSttHandler.postDelayed(sttResultTimeoutTask, 8000L);
                        emitSpeechState("processing", "Processing...");
                    }
                    @Override public void onError(int error) {
                        if (mySttSession != activeSttSession) return;
                        isListeningInline = false;
                        cleanupInlineRecognizerLocked();
                        boolean nowCallMode = isCallAudioModeActive();
                        recordVoiceDiag("stt_error", "session=" + mySttSession + " code=" + error + " callMode=" + nowCallMode + " lang=" + localeTag + " retry=" + retryCount + " offline=" + preferOffline);

                        // Up to 2 transient reconnects on binder disconnect (11), busy (8), or post-transition client race (5)
                        if (retryCount < 2 && (error == 11 || error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == SpeechRecognizer.ERROR_CLIENT)) {
                            emitSpeechState("listening", "Reconnecting speech service...");
                            mainSttHandler.postDelayed(new Runnable() {
                                @Override
                                public void run() {
                                    if (mySttSession == activeSttSession) {
                                        launchInlineRecognizerSession(mySttSession, localeTag, retryCount + 1, preferOffline);
                                    }
                                }
                            }, 280L);
                            return;
                        }
                        // On-device fallback when network fails or times out (1/2)
                        if (retryCount < 2 && !preferOffline && onDeviceAvail && (error == SpeechRecognizer.ERROR_NETWORK || error == SpeechRecognizer.ERROR_NETWORK_TIMEOUT)) {
                            recordVoiceDiag("stt_offline_fallback", "from=" + localeTag);
                            launchInlineRecognizerSession(mySttSession, localeTag, retryCount + 1, true);
                            return;
                        }
                        // Locale fallback when offline/region pack is unavailable (12/13) or offline audio fallback failed
                        if (retryCount < 2 && ((error == 12 || error == 13) || preferOffline) && !"en-US".equals(localeTag)) {
                            recordVoiceDiag("stt_lang_fallback", "from=" + localeTag + " to=en-US offline=" + preferOffline);
                            launchInlineRecognizerSession(mySttSession, "en-US", retryCount + 1, preferOffline && error != 12 && error != 13);
                            return;
                        }

                        globalInlineMicBusy = false;
                        resumeWakeWordIfAppropriate();

                        if (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) {
                            emitSpeechState("silence", "No speech detected. Tap mic and try again.");
                        } else if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                            emitSpeechState("permission_needed", "Microphone permission denied.");
                        } else if (nowCallMode && (error == SpeechRecognizer.ERROR_AUDIO || error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == 11)) {
                            emitSpeechState("call_mic_blocked", "Active call holds microphone audio (code " + error + "). Third-party apps cannot capture SIM downlink directly; use Speaker or type below.");
                        } else {
                            emitSpeechState("error", describeSpeechError(error));
                        }
                    }
                    @Override public void onResults(Bundle results) {
                        if (mySttSession != activeSttSession) return;
                        isListeningInline = false;
                        globalInlineMicBusy = false;
                        cleanupInlineRecognizerLocked();
                        resumeWakeWordIfAppropriate();
                        ArrayList<String> matches = results != null ? results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) : null;
                        float[] confs = results != null ? results.getFloatArray(SpeechRecognizer.CONFIDENCE_SCORES) : null;
                        if (matches != null && !matches.isEmpty() && matches.get(0) != null && !matches.get(0).trim().isEmpty()) {
                            String best = matches.get(0).trim();
                            float c = (confs != null && confs.length > 0) ? confs[0] : -1f;
                            recordVoiceDiag("stt_result", "session=" + mySttSession + " len=" + best.length() + " conf=" + c);
                            if (c >= 0.0f && c < 0.22f && !globalVoiceConvoActive && !callAssistantActive) {
                                JSONArray alts = new JSONArray();
                                for (int i = 0; i < Math.min(4, matches.size()); i++) {
                                    String m = matches.get(i);
                                    if (m != null && !m.trim().isEmpty()) alts.put(m.trim());
                                }
                                activity.emitJs("if (typeof window.onNativeSpeechLowConfidence === 'function') { window.onNativeSpeechLowConfidence("
                                    + JSONObject.quote(best) + ", " + JSONObject.quote(alts.toString()) + ", " + c + "); }");
                                emitSpeechState("low_confidence", "Speech unclear (\"" + best + "\"). Repeat or edit below.");
                                return;
                            }
                            String quoted = JSONObject.quote(best);
                            activity.emitJs("if (typeof window.onNativeSpeechResult === 'function') { window.onNativeSpeechResult(" + quoted + "); }");
                            emitSpeechState("idle", "");
                        } else {
                            recordVoiceDiag("stt_empty_result", "session=" + mySttSession);
                            emitSpeechState("silence", "No speech recognized. Tap mic and try again.");
                        }
                    }
                    @Override public void onPartialResults(Bundle partialResults) {
                        if (mySttSession != activeSttSession) return;
                        ArrayList<String> matches = partialResults != null ? partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) : null;
                        if (matches != null && !matches.isEmpty() && matches.get(0) != null) {
                            emitSpeechState("partial", matches.get(0));
                        }
                    }
                    @Override public void onEvent(int eventType, Bundle params) {}
                });
                Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, localeTag);
                intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, localeTag);
                intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
                intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3);
                intent.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, preferOffline);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 3200L);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 2200L);
                intent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 3500L);

                cancelSttTimeouts();
                sttReadyTimeoutTask = new Runnable() {
                    @Override public void run() {
                        if (mySttSession != activeSttSession || isListeningInline) return;
                        activeSttSession = sttSessionCounter.incrementAndGet();
                        isListeningInline = false;
                        globalInlineMicBusy = false;
                        cleanupInlineRecognizerLocked();
                        resumeWakeWordIfAppropriate();
                        recordVoiceDiag("stt_ready_timeout", "session=" + mySttSession);
                        emitSpeechState("error", "Speech recognition service timed out starting microphone.");
                    }
                };
                mainSttHandler.postDelayed(sttReadyTimeoutTask, 4500L);
                inlineRecognizer.startListening(intent);
                return;
            } catch (Exception ex) {
                recordVoiceDiag("stt_launch_exc", "session=" + mySttSession + " err=" + String.valueOf(ex.getMessage()));
                Log.w(TAG, "Inline speech failed, falling back to RecognizerIntent", ex);
                cleanupInlineRecognizerLocked();
            }
        } else {
            recordVoiceDiag("stt_service_missing", "session=" + mySttSession + " callMode=" + callMode);
        }

        if (callMode || callAssistantActive) {
            globalInlineMicBusy = false;
            resumeWakeWordIfAppropriate();
            emitSpeechState("call_mic_blocked", "Active cellular call blocked third-party speech recognition service.");
            return;
        }
        // Fallback: Android Speech Activity intent (outside calls only)
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, localeTag);
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak to Adeet AI...");
            emitSpeechState("listening", "Listening...");
            activity.startActivityForResult(intent, MainActivity.SPEECH_REQ_CODE);
        } catch (Exception e) {
            resumeWakeWordIfAppropriate();
            emitSpeechState("error", "Speech recognition service unavailable on device.");
        }
    }

    @JavascriptInterface
    public void stopSpeechInput() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (inlineRecognizer != null && isListeningInline) {
                    try {
                        inlineRecognizer.stopListening();
                        isListeningInline = false;
                        isProcessingInlineStt = true;
                        emitSpeechState("processing", "Processing...");
                    } catch (Exception e) {
                        cancelSpeechInput();
                    }
                } else if (isBindingInlineStt || isProcessingInlineStt) {
                    cancelSpeechInput();
                } else {
                    globalInlineMicBusy = false;
                    emitSpeechState("idle", "");
                }
            }
        });
    }

    @JavascriptInterface
    public void cancelSpeechInput() {
        activeSttSession = sttSessionCounter.incrementAndGet();
        globalInlineMicBusy = false;
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                isListeningInline = false;
                cleanupInlineRecognizerLocked();
                resumeWakeWordIfAppropriate();
                emitSpeechState("cancelled", "Cancelled");
            }
        });
    }

    // ----------------------------------------------------------
    // 2. On-Device SQLite Database & Conversation Persistence
    // ----------------------------------------------------------

    @JavascriptInterface public String getLocalChats(String query) { return db.getConversationsJson(query); }
    @JavascriptInterface public void saveLocalChat(String id, String title, String mode) { db.saveConversation(id, title, mode); }
    @JavascriptInterface public void renameLocalChat(String id, String newTitle) { db.renameConversation(id, newTitle); }
    @JavascriptInterface public void deleteLocalChat(String id) { db.deleteConversation(id); }
    @JavascriptInterface public void clearAllLocalChats() { db.clearAllConversations(); }
    @JavascriptInterface public String getUserChats(String ownerKey, String query) { return db.getConversationsJsonForUser(ownerKey, query); }
    @JavascriptInterface public void saveUserChat(String ownerKey, String id, String title, String mode) { db.saveConversationForUser(ownerKey, id, title, mode); }
    @JavascriptInterface public void renameUserChat(String ownerKey, String id, String newTitle) { db.renameConversationForUser(ownerKey, id, newTitle); }
    @JavascriptInterface public void deleteUserChat(String ownerKey, String id) { db.deleteConversationForUser(ownerKey, id); }
    @JavascriptInterface public void clearUserChats(String ownerKey) { db.clearConversationsForUser(ownerKey); }
    @JavascriptInterface public void adoptLegacyLocalOwnerData(String ownerKey) { db.adoptLegacyUnownedDataForOwner(ownerKey); }
    @JavascriptInterface public String getUserMessages(String ownerKey, String convId) { return db.getMessagesJsonForUser(ownerKey, convId); }
    @JavascriptInterface public String getLocalMessages(String convId) { return db.getMessagesJson(convId); }
    @JavascriptInterface public void saveLocalMessage(String id, String convId, String role, String content, String aiMode) { db.insertMessage(id, convId, role, content, aiMode); }
    @JavascriptInterface public String getUserTasks(String ownerKey, boolean includeTerminal) { return db.getUserTasksJson(ownerKey, includeTerminal); }
    @JavascriptInterface public void setUserPermissionState(String ownerKey, String permKey, boolean granted, boolean declinedOnce) { db.setUserPermissionState(ownerKey, permKey, granted, declinedOnce); }
    @JavascriptInterface public String getUserPermissionsState(String ownerKey) { return db.getUserPermissionsStateJson(ownerKey); }

    @JavascriptInterface
    public String getStableDeviceId() {
        String id = prefs.getString("adeet_stable_device_id", "");
        if (id == null || id.trim().isEmpty()) {
            id = "and_" + java.util.UUID.randomUUID().toString().replace("-", "").substring(0, 16);
            prefs.edit().putString("adeet_stable_device_id", id).apply();
        }
        return id;
    }

    @JavascriptInterface
    public String getDeviceMetadataJson() {
        JSONObject o = new JSONObject();
        try {
            o.put("device_id", getStableDeviceId());
            o.put("device_name", (Build.MANUFACTURER + " " + Build.MODEL).trim());
            o.put("platform", "Android " + Build.VERSION.RELEASE);
        } catch (Exception ignored) {}
        return o.toString();
    }

    // ----------------------------------------------------------
    // 2b. Android Wake-Word, Phone Actions, Live Search, Memory & Artifacts
    // ----------------------------------------------------------

    @JavascriptInterface
    public String startWakeWordService() {
        try {
            if (!activity.hasAudioPermission()) {
                activity.requestAudioPermission();
                return "{\"status\":\"PERMISSION_REQUIRED\",\"message\":\"Microphone permission is required for Hey Adeet.\"}";
            }
            if (!SpeechRecognizer.isRecognitionAvailable(activity.getApplicationContext())) {
                return "{\"status\":\"FAILED\",\"message\":\"Speech recognition service unavailable on device.\"}";
            }
            Intent svc = new Intent(activity, WakeWordService.class);
            svc.setAction(WakeWordService.ACTION_START);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                activity.startForegroundService(svc);
            } else {
                activity.startService(svc);
            }
            return "{\"status\":\"SUCCESS\",\"message\":\"Hey Adeet foreground listener started.\"}";
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "Start failed") + "}";
        }
    }

    @JavascriptInterface
    public String stopWakeWordService() {
        try {
            Intent svc = new Intent(activity, WakeWordService.class);
            svc.setAction(WakeWordService.ACTION_STOP);
            activity.startService(svc);
            return "{\"status\":\"SUCCESS\",\"message\":\"Hey Adeet foreground listener stopped.\"}";
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "Stop failed") + "}";
        }
    }

    @JavascriptInterface public boolean isWakeWordRunning() { return WakeWordService.isRunning(); }
    @JavascriptInterface public boolean isWakeWordPaused() { return WakeWordService.isPausedByUser(); }
    @JavascriptInterface public boolean isWakeWordAvailable() { return SpeechRecognizer.isRecognitionAvailable(activity.getApplicationContext()); }
    @JavascriptInterface public int getWakeSensitivity() { return prefs.getInt("wake_sensitivity", 7); }
    @JavascriptInterface public void setWakeSensitivity(int val) { prefs.edit().putInt("wake_sensitivity", Math.max(1, Math.min(10, val))).apply(); }
    @JavascriptInterface public int getWakeCooldownSec() { return prefs.getInt("wake_cooldown_sec", 4); }
    @JavascriptInterface public void setWakeCooldownSec(int sec) { prefs.edit().putInt("wake_cooldown_sec", Math.max(2, Math.min(15, sec))).apply(); }
    @JavascriptInterface public int getWakeFalseOffset() { return prefs.getInt("wake_false_offset", 0); }
    @JavascriptInterface public void recordWakeFeedback(boolean validActivation) {
        int cur = prefs.getInt("wake_false_offset", 0);
        int next = validActivation ? Math.max(0, cur - 10) : Math.min(350, cur + 35);
        prefs.edit().putInt("wake_false_offset", next).apply();
    }
    @JavascriptInterface public void resetWakeFalseOffset() { prefs.edit().putInt("wake_false_offset", 0).apply(); }
    @JavascriptInterface public void pauseWakeWordService() {
        try {
            Intent svc = new Intent(activity, WakeWordService.class);
            svc.setAction(WakeWordService.ACTION_PAUSE_USER);
            activity.startService(svc);
        } catch (Exception ignored) {}
    }
    @JavascriptInterface public void resumeWakeWordService() {
        try {
            Intent svc = new Intent(activity, WakeWordService.class);
            svc.setAction(WakeWordService.ACTION_RESUME_USER);
            activity.startService(svc);
        } catch (Exception ignored) {}
    }
    @JavascriptInterface public String getCustomWakeWordsJson() { return prefs.getString("custom_wake_words_json", "[]"); }
    @JavascriptInterface public void setCustomWakeWordsJson(String json) {
        try {
            JSONArray arr = new JSONArray(json != null ? json : "[]");
            JSONArray clean = new JSONArray();
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o == null) continue;
                String ph = o.optString("phrase", "").trim();
                if (ph.isEmpty() || "adeet".equalsIgnoreCase(ph) || ph.toLowerCase(Locale.US).contains("aditya")) continue;
                JSONObject item = new JSONObject();
                item.put("id", o.optString("id", "cw_" + i));
                item.put("phrase", ph);
                item.put("enabled", o.optBoolean("enabled", true));
                clean.put(item);
            }
            prefs.edit().putString("custom_wake_words_json", clean.toString()).apply();
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public boolean isCallConvoEnabled() { return prefs.getBoolean("call_convo_enabled", false); }
    @JavascriptInterface public void setCallConvoEnabled(boolean en) { prefs.edit().putBoolean("call_convo_enabled", en).apply(); }
    @JavascriptInterface public boolean isCallRecordingPrefEnabled() { return prefs.getBoolean("call_recording_pref", false); }
    @JavascriptInterface public void setCallRecordingPrefEnabled(boolean en) { prefs.edit().putBoolean("call_recording_pref", en).apply(); }

    @JavascriptInterface public void approveIncomingCallAnswer(String caller) {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_APPROVE_ANSWER);
            i.putExtra("caller", caller != null ? caller : "Incoming Call");
            activity.startService(i);
        } catch (Exception ignored) {}
    }
    @JavascriptInterface public void declineIncomingCallAnswer() {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_IGNORE_RINGING);
            activity.startService(i);
        } catch (Exception ignored) {}
    }
    @JavascriptInterface public String startConsentCallRecording(boolean ownerApproved, boolean allPartiesConsented, String caller) {
        JSONObject r = callRecordingManager.startConsentRecording(ownerApproved, allPartiesConsented, caller);
        try {
            Intent s = new Intent(activity, CallAssistantService.class);
            s.setAction(CallAssistantService.ACTION_SHOW_REC_ACTIVE);
            s.putExtra("active", r.optBoolean("ok", false));
            s.putExtra("caller", caller != null ? caller : "Phone Call");
            activity.startService(s);
        } catch (Exception ignored) {}
        return r.toString();
    }
    @JavascriptInterface public String stopConsentCallRecording(String transcriptNotes, String summaryJson, boolean ownerConsented, boolean allPartiesConsented) {
        return stopConsentCallRecordingInternal(transcriptNotes, summaryJson, ownerConsented, allPartiesConsented, true);
    }

    @JavascriptInterface public String stopConsentCallRecordingDeferred(String transcriptNotes, String summaryJson, boolean ownerConsented, boolean allPartiesConsented) {
        return stopConsentCallRecordingInternal(transcriptNotes, summaryJson, ownerConsented, allPartiesConsented, false);
    }

    private String stopConsentCallRecordingInternal(String transcriptNotes, String summaryJson, boolean ownerConsented, boolean allPartiesConsented, boolean persistImmediately) {
        try {
            Intent s = new Intent(activity, CallAssistantService.class);
            s.setAction(CallAssistantService.ACTION_SHOW_REC_ACTIVE);
            s.putExtra("active", false);
            activity.startService(s);
        } catch (Exception ignored) {}
        JSONObject meta = callRecordingManager.stopRecordingAndSaveRecord(transcriptNotes, summaryJson, ownerConsented, allPartiesConsented, persistImmediately);
        if (persistImmediately) {
            try {
                Intent n = new Intent(activity, CallAssistantService.class);
                n.setAction(CallAssistantService.ACTION_NOTIFY_POST_CALL);
                n.putExtra("caller", meta.optString("caller", "Phone Call"));
                n.putExtra("summary", meta.optString("audioPath", "").isEmpty()
                    ? "Call summary saved locally (consent notes)."
                    : "Consented call recording & summary saved locally (7-day retention).");
                activity.startService(n);
            } catch (Exception ignored) {}
        }
        return meta.toString();
    }

    @JavascriptInterface public boolean saveApprovedCallHistory(String metaJson) {
        boolean saved = callRecordingManager.saveApprovedCallHistory(metaJson);
        if (saved) {
            try {
                JSONObject meta = new JSONObject(metaJson);
                Intent n = new Intent(activity, CallAssistantService.class);
                n.setAction(CallAssistantService.ACTION_NOTIFY_POST_CALL);
                n.putExtra("caller", meta.optString("caller", "Phone Call"));
                n.putExtra("summary", meta.optString("audioPath", "").isEmpty()
                    ? "Call summary saved with owner permission."
                    : "Consented call recording & summary saved (7-day local retention).");
                activity.startService(n);
            } catch (Exception ignored) {}
        }
        return saved;
    }

    @JavascriptInterface public void discardPendingCallRecording(String audioPath) {
        callRecordingManager.discardPendingAudioFile(audioPath);
    }
    @JavascriptInterface public String getCallRecordsJson() { return callRecordingManager.listRecordsJson(); }
    @JavascriptInterface public boolean deleteCallRecord(String id) { return callRecordingManager.deleteRecord(id); }
    @JavascriptInterface public void clearCallRecords() { callRecordingManager.clearAllRecords(); }
    @JavascriptInterface public boolean openCallRecordAudio(String id) { return callRecordingManager.openAudioRecord(id); }
    @JavascriptInterface public String getCallRecordingsFolderPath() { return callRecordingManager.getPrivateFolderPath(); }
    @JavascriptInterface public String getCallCapabilitiesJson() {
        JSONObject o = new JSONObject();
        try {
            o.put("twoWayAudioSupported", callRecordingManager.isTwoWayCallAudioSupported());
            o.put("hasReadPhoneState", Build.VERSION.SDK_INT < Build.VERSION_CODES.M || activity.checkSelfPermission(android.Manifest.permission.READ_PHONE_STATE) == android.content.pm.PackageManager.PERMISSION_GRANTED);
            o.put("hasAnswerPhoneCalls", Build.VERSION.SDK_INT < Build.VERSION_CODES.O || activity.checkSelfPermission(android.Manifest.permission.ANSWER_PHONE_CALLS) == android.content.pm.PackageManager.PERMISSION_GRANTED);
            o.put("hasContactsPerm", Build.VERSION.SDK_INT < Build.VERSION_CODES.M || activity.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == android.content.pm.PackageManager.PERMISSION_GRANTED);
            o.put("hasCalendarPerm", Build.VERSION.SDK_INT < Build.VERSION_CODES.M || activity.checkSelfPermission(android.Manifest.permission.WRITE_CALENDAR) == android.content.pm.PackageManager.PERMISSION_GRANTED);
            o.put("canDrawOverlays", Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(activity));
            o.put("notificationAccessGranted", whatsAppManager.isNotificationListenerEnabled());
            o.put("privateFolder", callRecordingManager.getPrivateFolderPath());
            o.put("retentionDays", 7);
        } catch (Exception ignored) {}
        return o.toString();
    }

    @JavascriptInterface public void requestCallPermissionsNow() {
        activity.requestCallPermissions();
    }

    @JavascriptInterface public void requestContactsPermissionNow() {
        activity.requestContactsPermission();
    }

    @JavascriptInterface public void requestCalendarPermissionsNow() {
        activity.requestCalendarPermissions();
    }

    @JavascriptInterface public void startCallOwnerWaitPrompt() {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_START_OWNER_WAIT);
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public void submitCallOwnerInstruction(String instruction) {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_OWNER_INSTRUCTION);
            i.putExtra("instruction", instruction != null ? instruction : "");
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public void endCallAssistantSession() {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_PHONE_IDLE);
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public void setCallSpeakerMode(boolean enable) {
        try {
            if (audioManager != null) {
                boolean devApplied = false;
                if (Build.VERSION.SDK_INT >= 31) {
                    if (enable) {
                        for (AudioDeviceInfo dev : audioManager.getAvailableCommunicationDevices()) {
                            if (dev != null && dev.getType() == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER) {
                                devApplied = audioManager.setCommunicationDevice(dev);
                                break;
                            }
                        }
                    } else {
                        audioManager.clearCommunicationDevice();
                        devApplied = true;
                    }
                }
                audioManager.setSpeakerphoneOn(enable);
                prefs.edit().putBoolean("call_speaker_temp_on", enable).apply();
                recordVoiceDiag("call_speaker_route", "enable=" + enable + " devApplied=" + devApplied + " route=" + resolveActiveAudioRouteLabel());
            }
        } catch (Exception e) {
            recordVoiceDiag("call_speaker_err", String.valueOf(e.getMessage()));
        }
    }

    private String probeSingleAudioSource(int source) {
        if (!activity.hasAudioPermission()) return "no_record_perm";
        AudioRecord rec = null;
        try {
            int minBuf = Math.max(AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), 2048);
            rec = new AudioRecord(source, 16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, minBuf);
            return (rec.getState() == AudioRecord.STATE_INITIALIZED) ? "initialized" : "init_failed";
        } catch (SecurityException se) {
            return "blocked_security_exception";
        } catch (Exception e) {
            return "error:" + e.getClass().getSimpleName();
        } finally {
            if (rec != null) {
                try { rec.release(); } catch (Exception ignored) {}
            }
        }
    }

    @JavascriptInterface
    public String probeCallAudioMatrixJson() {
        JSONObject o = new JSONObject();
        try {
            o.put("androidSdk", Build.VERSION.SDK_INT);
            o.put("androidRelease", Build.VERSION.RELEASE != null ? Build.VERSION.RELEASE : "");
            o.put("deviceModel", Build.MODEL != null ? Build.MODEL : "");
            o.put("captureAudioOutputPerm", activity.checkSelfPermission("android.permission.CAPTURE_AUDIO_OUTPUT") == PackageManager.PERMISSION_GRANTED);
            o.put("recordAudioPerm", activity.hasAudioPermission());
            o.put("readPhoneStatePerm", activity.checkSelfPermission(android.Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED);
            o.put("answerPhoneCallsPerm", Build.VERSION.SDK_INT < Build.VERSION_CODES.O || activity.checkSelfPermission(android.Manifest.permission.ANSWER_PHONE_CALLS) == PackageManager.PERMISSION_GRANTED);
            boolean hasCallScreenRole = false;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                try {
                    RoleManager rm = (RoleManager) activity.getSystemService(Context.ROLE_SERVICE);
                    if (rm != null) hasCallScreenRole = rm.isRoleHeld(RoleManager.ROLE_CALL_SCREENING);
                } catch (Exception ignored) {}
            }
            o.put("callScreeningRoleHeld", hasCallScreenRole);
            o.put("audioMode", audioManager != null ? audioManager.getMode() : -1);
            o.put("routeType", resolveActiveAudioRouteLabel());
            o.put("srcMic", probeSingleAudioSource(MediaRecorder.AudioSource.MIC));
            o.put("srcVoiceRecognition", probeSingleAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION));
            o.put("srcVoiceComm", probeSingleAudioSource(MediaRecorder.AudioSource.VOICE_COMMUNICATION));
            o.put("srcVoiceDownlink", probeSingleAudioSource(MediaRecorder.AudioSource.VOICE_DOWNLINK));
            o.put("srcVoiceCall", probeSingleAudioSource(MediaRecorder.AudioSource.VOICE_CALL));
            o.put("simUplinkInjectionSupported", false);
            o.put("simDownlinkCaptureSupported", callRecordingManager.isTwoWayCallAudioSupported());
            o.put("recAvailable", SpeechRecognizer.isRecognitionAvailable(activity.getApplicationContext()));
            o.put("onDeviceRecAvailable", Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(activity.getApplicationContext()));
        } catch (Exception ignored) {}
        return o.toString();
    }

    @JavascriptInterface
    public String requestCallScreeningRole() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            return "{\"status\":\"UNSUPPORTED\",\"message\":\"Call Screening Role requires Android 10+.\"}";
        }
        try {
            RoleManager rm = (RoleManager) activity.getSystemService(Context.ROLE_SERVICE);
            if (rm == null) return "{\"status\":\"UNSUPPORTED\",\"message\":\"RoleManager unavailable.\"}";
            if (!rm.isRoleAvailable(RoleManager.ROLE_CALL_SCREENING)) {
                return "{\"status\":\"UNSUPPORTED\",\"message\":\"Call Screening Role unavailable on this device.\"}";
            }
            if (rm.isRoleHeld(RoleManager.ROLE_CALL_SCREENING)) {
                return "{\"status\":\"ALREADY_HELD\",\"message\":\"Adeet AI already holds Call Screening Role.\"}";
            }
            Intent intent = rm.createRequestRoleIntent(RoleManager.ROLE_CALL_SCREENING);
            activity.startActivityForResult(intent, 5001);
            return "{\"status\":\"REQUESTED\",\"message\":\"Prompted for Call Screening Role.\"}";
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":" + JSONObject.quote(String.valueOf(e.getMessage())) + "}";
        }
    }

    @JavascriptInterface public String getCallAudioStatusJson() {
        JSONObject o = new JSONObject();
        try {
            int mode = audioManager != null ? audioManager.getMode() : AudioManager.MODE_NORMAL;
            boolean micMuted = audioManager != null && audioManager.isMicrophoneMute();
            boolean speakerOn = audioManager != null && audioManager.isSpeakerphoneOn();
            String routeType = speakerOn ? "speaker" : "earpiece";

            if (audioManager != null && Build.VERSION.SDK_INT >= 31) {
                AudioDeviceInfo dev = audioManager.getCommunicationDevice();
                if (dev != null) {
                    int dt = dev.getType();
                    if (dt == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER) {
                        speakerOn = true;
                        routeType = "speaker";
                    } else if (dt == AudioDeviceInfo.TYPE_WIRED_HEADSET || dt == AudioDeviceInfo.TYPE_WIRED_HEADPHONES || dt == AudioDeviceInfo.TYPE_USB_HEADSET) {
                        speakerOn = false;
                        routeType = "headset";
                    } else if (dt == AudioDeviceInfo.TYPE_BLUETOOTH_SCO || dt == AudioDeviceInfo.TYPE_BLE_HEADSET) {
                        speakerOn = false;
                        routeType = "bluetooth";
                    } else if (dt == AudioDeviceInfo.TYPE_BUILTIN_EARPIECE) {
                        speakerOn = false;
                        routeType = "earpiece";
                    }
                }
            } else if (audioManager != null && (audioManager.isBluetoothScoOn() || audioManager.isWiredHeadsetOn())) {
                speakerOn = false;
                routeType = audioManager.isBluetoothScoOn() ? "bluetooth" : "headset";
            }

            boolean inCallAudio = (mode == AudioManager.MODE_IN_CALL || mode == AudioManager.MODE_IN_COMMUNICATION || mode == AudioManager.MODE_RINGTONE);
            boolean isRoutePrivate = !speakerOn && ("earpiece".equals(routeType) || "headset".equals(routeType) || "bluetooth".equals(routeType));
            o.put("audioMode", mode);
            o.put("inCallAudioMode", inCallAudio);
            o.put("isSpeakerphoneOn", speakerOn);
            o.put("isMicMuted", micMuted);
            o.put("routeType", routeType);
            o.put("isRoutePrivate", isRoutePrivate);
            o.put("canInjectIntoSimUplink", false);
            o.put("canPlayPrivateOwnerAudio", isRoutePrivate && inCallAudio);
            o.put("limitationSummary", "Android 16 blocks third-party apps from injecting TTS into cellular SIM uplink. Adeet plays locally and leaves your call mic active unless manually muted.");
        } catch (Exception ignored) {}
        return o.toString();
    }

    @JavascriptInterface public String setCallMicMute(boolean mute) {
        JSONObject o = new JSONObject();
        try {
            userExplicitMicMute = mute;
            if (!mute) micMutedByAdeetSpeech = false;
            if (audioManager != null) {
                audioManager.setMicrophoneMute(mute);
            }
            boolean actual = audioManager != null && audioManager.isMicrophoneMute();
            o.put("requested", mute);
            o.put("actualMuted", actual);
            o.put("changed", actual == mute);
            o.put("note", actual
                ? "Phone microphone muted. Caller cannot hear owner voice (and muted mic cannot pick up TTS either)."
                : "Microphone active.");
        } catch (Exception e) {
            try {
                o.put("requested", mute);
                o.put("actualMuted", false);
                o.put("changed", false);
                o.put("note", "OS/carrier denied microphone mute toggle.");
            } catch (Exception ignored) {}
        }
        return o.toString();
    }

    @JavascriptInterface public boolean speakPrivateOwnerEarpieceOnly(final String text) {
        if (text == null || text.trim().isEmpty()) return false;
        try {
            JSONObject st = new JSONObject(getCallAudioStatusJson());
            if (!st.optBoolean("isRoutePrivate", false) || st.optBoolean("isSpeakerphoneOn", true)) {
                return false;
            }
            activity.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (!ttsInitialized || tts == null) return;
                    try {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                            tts.setAudioAttributes(new AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                .build());
                        }
                        currentSpeechSession++;
                        tts.stop();
                        String uttId = "adeet_priv_" + System.nanoTime();
                        activeUtteranceId = uttId;
                        Bundle params = new Bundle();
                        params.putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, uttId);
                        tts.speak(text.trim(), TextToSpeech.QUEUE_FLUSH, params, uttId);
                    } catch (Exception ignored) {}
                }
            });
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    @JavascriptInterface public void notifyOwnerPrivateCallAlert(String title, String message) {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_NOTIFY_OWNER_PRIVATE);
            i.putExtra("title", title != null ? title : "Adeet Private Call Alert");
            i.putExtra("message", message != null ? message : "");
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public void approveOwnerEndAbusiveCall() {
        try {
            Intent i = new Intent(activity, CallAssistantService.class);
            i.setAction(CallAssistantService.ACTION_DECLINE_CALL);
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    // ----------------------------------------------------------
    // WhatsApp Personal & Official Business Cloud API Bridges
    // ----------------------------------------------------------

    @JavascriptInterface public String getWhatsAppStatusJson() { return whatsAppManager.getStatusJson(); }

    @JavascriptInterface public void setWhatsAppSettings(boolean personalOn, boolean businessOn, boolean permMsgs, boolean permContacts, boolean permCalls) {
        prefs.edit()
            .putBoolean("wa_personal_enabled", personalOn)
            .putBoolean("wa_business_enabled", businessOn)
            .putBoolean("wa_perm_messages", permMsgs)
            .putBoolean("wa_perm_contacts", permContacts)
            .putBoolean("wa_perm_calls", permCalls)
            .apply();
    }

    @JavascriptInterface public void openNotificationAccessSettings() { whatsAppManager.openNotificationListenerSettings(); }
    @JavascriptInterface public String getRecentWhatsAppMessagesJson() { return whatsAppManager.getRecentPersonalMessagesJson(); }
    @JavascriptInterface public void clearRecentWhatsAppMessages() { whatsAppManager.clearPersonalMessages(); }
    @JavascriptInterface public String findWhatsAppContactsJson(String query) { return whatsAppManager.findContactsJson(query); }
    @JavascriptInterface public String openWhatsAppPersonalDraft(String phone, String text) { return whatsAppManager.openPersonalWhatsAppDraft(phone, text); }

    @JavascriptInterface public void saveWhatsAppBusinessCredentials(String phoneNumberId, String accessToken) {
        prefs.edit().putString("wa_biz_phone_id", phoneNumberId != null ? phoneNumberId.trim() : "").apply();
        if (accessToken != null && !accessToken.trim().isEmpty()) {
            prefs.edit().putString("wa_biz_token_enc", encryptSecret(accessToken.trim())).apply();
        }
    }

    @JavascriptInterface public String testWhatsAppBusinessConnection(String phoneNumberId, String tokenOverride) {
        String pid = (phoneNumberId != null && !phoneNumberId.trim().isEmpty()) ? phoneNumberId.trim() : prefs.getString("wa_biz_phone_id", "");
        String tok = (tokenOverride != null && !tokenOverride.trim().isEmpty()) ? tokenOverride.trim() : decryptSecret(prefs.getString("wa_biz_token_enc", ""), "wa_biz_token_enc");
        return whatsAppManager.testBusinessApi(pid, tok);
    }

    @JavascriptInterface public String sendWhatsAppBusinessMessage(String toPhone, String text, String templateName) {
        String pid = prefs.getString("wa_biz_phone_id", "");
        String tok = decryptSecret(prefs.getString("wa_biz_token_enc", ""), "wa_biz_token_enc");
        return whatsAppManager.sendBusinessMessage(pid, tok, toPhone, text, templateName);
    }

    @JavascriptInterface public void disconnectWhatsAppMode(String mode) {
        if ("personal".equals(mode)) whatsAppManager.disconnectPersonal();
        else if ("business".equals(mode)) whatsAppManager.disconnectBusiness();
        else {
            whatsAppManager.disconnectPersonal();
            whatsAppManager.disconnectBusiness();
        }
    }

    @JavascriptInterface public void saveLocalArtifactMeta(String msgId, String convId, String artifactJson) {
        db.saveMessageArtifact(msgId, convId, artifactJson);
    }

    @JavascriptInterface public String saveExportedFileToPhone(String internalPath, String filename, String mime) {
        return artifactExporter.saveInternalFileToPhone(internalPath, filename, mime);
    }

    @JavascriptInterface public void openAppPermissionsSettings() {
        try {
            Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + activity.getPackageName()));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface
    public String executePhoneAction(String actionType, String paramsJson) {
        return actionExecutor.executeConfirmedAction(actionType, paramsJson);
    }

    @JavascriptInterface
    public boolean isSensitivePhoneAction(String actionType) {
        return AndroidActionExecutor.isSensitiveAction(actionType);
    }

    @JavascriptInterface
    public String getActionCapabilitiesJson() {
        return AndroidActionExecutor.getCapabilitiesJson();
    }

    @JavascriptInterface
    public String executeOverlayActionJson(String actionPayloadJson) {
        try {
            JSONObject obj = new JSONObject(actionPayloadJson != null ? actionPayloadJson : "{}");
            String actionType = obj.optString("action", "").trim().toLowerCase(Locale.US);
            boolean userConfirmed = obj.optBoolean("userConfirmed", false);
            JSONObject params = obj.optJSONObject("params");
            if (actionType.isEmpty() || actionType.length() > 48 || !actionType.matches("^[a-z0-9_]+$")) {
                return "{\"status\":\"FAILED\",\"message\":\"Invalid overlay action type.\"}";
            }
            if (AndroidActionExecutor.isSensitiveAction(actionType) && !userConfirmed) {
                return "{\"status\":\"CONFIRMATION_REQUIRED\",\"action\":" + JSONObject.quote(actionType) + ",\"message\":\"Sensitive action requires user confirmation.\"}";
            }
            return actionExecutor.executeConfirmedAction(actionType, params != null ? params.toString() : "{}");
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "Overlay action error") + "}";
        }
    }

    @JavascriptInterface
    public boolean canDrawOverlays() {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(activity);
    }

    @JavascriptInterface
    public void requestOverlayPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(activity)) {
            try {
                Intent i = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + activity.getPackageName()));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(i);
            } catch (Exception ignored) {}
        }
    }

    @JavascriptInterface
    public void updateFloatingOverlay(String state, String text) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && Settings.canDrawOverlays(activity)) {
            try {
                Intent ov = new Intent(activity, FloatingOverlayService.class);
                ov.setAction(FloatingOverlayService.ACTION_UPDATE);
                ov.putExtra("state", state != null ? state : "Active");
                ov.putExtra("text", text != null ? text : "");
                activity.startService(ov);
            } catch (Exception ignored) {}
        }
    }

    @JavascriptInterface
    public void hideFloatingOverlay() {
        try {
            Intent ov = new Intent(activity, FloatingOverlayService.class);
            ov.setAction(FloatingOverlayService.ACTION_HIDE);
            activity.startService(ov);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public String getMemoryFacts(String ownerKey) { return db.getMemoryFactsJson(ownerKey); }
    @JavascriptInterface public long saveMemoryFact(String ownerKey, String category, String content) { return db.upsertMemoryFactForUser(ownerKey, category, content); }
    @JavascriptInterface public boolean updateMemoryFact(long id, String category, String content) { return db.updateMemoryFact(id, category, content); }
    @JavascriptInterface public boolean deleteMemoryFact(long id) { return db.deleteMemoryFact(id); }
    @JavascriptInterface public void clearMemoryFacts(String ownerKey) { db.clearMemoryFactsForUser(ownerKey); }
    @JavascriptInterface public String searchRelevantMemory(String ownerKey, String query, String excludeConvId) { return db.searchRelevantMemoryJson(ownerKey, query, excludeConvId, 4); }

    @JavascriptInterface
    public String searchWebLive(String query, int maxResults) {
        return AndroidSearchClient.searchLiveJson(query, maxResults <= 0 ? 4 : maxResults);
    }

    @JavascriptInterface
    public String createAndExportArtifact(String filename, String content, String format, boolean promptSaf) {
        return artifactExporter.createAndExportFile(filename, content, format, promptSaf);
    }

    @JavascriptInterface
    public String openExportedFile(String uriStr, String mime) {
        return artifactExporter.openExportedUri(uriStr, mime);
    }

    @JavascriptInterface
    public String shareExportedFile(String uriStr, String filename, String mime) {
        return artifactExporter.shareExportedUri(uriStr, filename, mime);
    }

    @JavascriptInterface
    public String listLocalArtifactsJson() {
        return artifactExporter.listExportsJson();
    }

    @JavascriptInterface
    public void promptSafExport(String filename, String mime) {
        artifactExporter.launchSafSaveDialog(filename, mime);
    }

    public void handleSafResult(Uri uri) {
        artifactExporter.handleSafResult(uri);
    }

    @JavascriptInterface
    public boolean copyToClipboard(String text) {
        try {
            ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(ClipData.newPlainText("Adeet AI", text != null ? text : ""));
                return true;
            }
        } catch (Exception ignored) {}
        return false;
    }

    // ----------------------------------------------------------
    // 3. Settings & Provider Preferences (Zero Hardcoded Keys)
    // ----------------------------------------------------------

    @JavascriptInterface public boolean isAndroidDevice() { return true; }
    @JavascriptInterface public void setSystemBarTheme(String mode) {
        String norm = "dark".equalsIgnoreCase(mode) ? "dark" : "light";
        prefs.edit().putString("ui_theme", norm).apply();
        if (activity != null) {
            activity.applySystemBarTheme(norm);
        }
    }
    @JavascriptInterface public String getLocalSetting(String key, String defVal) { return db.getSetting(key, defVal); }
    @JavascriptInterface public void setLocalSetting(String key, String val) { db.setSetting(key, val); }
    private boolean isDisallowedLoopbackUrl(String raw) {
        if (raw == null || raw.trim().isEmpty()) return false;
        String lower = raw.trim().toLowerCase(Locale.US);
        return lower.matches("^https?://(localhost|127\\.0\\.0\\.1|10\\.0\\.2\\.2|0\\.0\\.0\\.0)(:|/|$).*")
            || lower.contains("://localhost:") || lower.contains("://127.0.0.1") || lower.contains("://10.0.2.2");
    }

    private String getBuildConfiguredProductionUrl() {
        try {
            String v = activity.getString(R.string.adeet_production_backend_url);
            v = v != null ? v.trim().replaceAll("/+$", "") : "";
            if (v.startsWith("https://") && !isDisallowedLoopbackUrl(v)) {
                return v;
            }
        } catch (Exception ignored) {}
        return "";
    }

    @JavascriptInterface public String getBackendUrl() {
        String stored = prefs.getString("backend_url", "").trim().replaceAll("/+$", "");
        if (isDisallowedLoopbackUrl(stored)) {
            prefs.edit().remove("backend_url").apply();
            stored = "";
        }
        if (!stored.isEmpty()) return stored;
        return getBuildConfiguredProductionUrl();
    }

    @JavascriptInterface public String getBackendConfigStatusJson() {
        JSONObject out = new JSONObject();
        try {
            String stored = prefs.getString("backend_url", "").trim().replaceAll("/+$", "");
            if (isDisallowedLoopbackUrl(stored)) stored = "";
            String prodDefault = getBuildConfiguredProductionUrl();
            String effective = !stored.isEmpty() ? stored : prodDefault;
            out.put("configured", !effective.isEmpty());
            out.put("url", effective);
            out.put("source", !stored.isEmpty() ? "user_override" : (!prodDefault.isEmpty() ? "build_config" : "unconfigured"));
            out.put("buildDefaultConfigured", !prodDefault.isEmpty());
            out.put("loopbackBlocked", true);
        } catch (Exception ignored) {}
        return out.toString();
    }

    @JavascriptInterface public void setBackendUrl(String url) {
        String clean = url != null ? url.trim().replaceAll("/+$", "") : "";
        if (isDisallowedLoopbackUrl(clean)) {
            return;
        }
        prefs.edit().putString("backend_url", clean).apply();
    }
    @JavascriptInterface public String getActiveAiProvider() {
        String p = prefs.getString("active_ai_provider", "auto");
        return "xai".equalsIgnoreCase(p) ? "auto" : p;
    }
    @JavascriptInterface public void setActiveAiProvider(String p) {
        if (p != null) {
            String norm = p.trim().toLowerCase();
            if ("xai".equals(norm)) norm = "gemini";
            prefs.edit().putString("active_ai_provider", norm).apply();
        }
    }
    @JavascriptInterface public String getCloudApiModel(String p) {
        if ("groq".equalsIgnoreCase(p)) return prefs.getString("cloud_model_groq", "llama-3.3-70b-versatile");
        return prefs.getString("cloud_model_gemini", "gemini-flash-lite-latest");
    }
    @JavascriptInterface public void setCloudApiModel(String p, String m) { if (p != null && m != null) prefs.edit().putString("cloud_model_" + p.trim().toLowerCase(), m.trim()).apply(); }
    private static final String KEYSTORE_ALIAS = "adeet_ai_aes_secrets_v1";

    private SecretKey getOrCreateSecretKey() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (!ks.containsAlias(KEYSTORE_ALIAS)) {
            KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            kg.init(new KeyGenParameterSpec.Builder(KEYSTORE_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build());
            return kg.generateKey();
        }
        return ((KeyStore.SecretKeyEntry) ks.getEntry(KEYSTORE_ALIAS, null)).getSecretKey();
    }

    private String encryptSecret(String plain) {
        if (plain == null || plain.isEmpty()) return "";
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, getOrCreateSecretKey());
            byte[] iv = c.getIV();
            byte[] enc = c.doFinal(plain.getBytes(StandardCharsets.UTF_8));
            return "enc:v1:" + Base64.encodeToString(iv, Base64.NO_WRAP) + ":" + Base64.encodeToString(enc, Base64.NO_WRAP);
        } catch (Exception e) {
            return plain;
        }
    }

    private String decryptSecret(String stored, String migratePrefKey) {
        if (stored == null || stored.isEmpty()) return "";
        if (!stored.startsWith("enc:v1:")) {
            if (migratePrefKey != null) {
                prefs.edit().putString(migratePrefKey, encryptSecret(stored)).apply();
            }
            return stored;
        }
        try {
            String[] parts = stored.split(":", 4);
            if (parts.length < 4) return "";
            byte[] iv = Base64.decode(parts[2], Base64.NO_WRAP);
            byte[] data = Base64.decode(parts[3], Base64.NO_WRAP);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, getOrCreateSecretKey(), new GCMParameterSpec(128, iv));
            return new String(c.doFinal(data), StandardCharsets.UTF_8);
        } catch (Exception e) {
            return "";
        }
    }

    private String hashOwnerScope(String ownerKey) {
        String clean = ownerKey != null ? ownerKey.trim().toLowerCase() : "anon";
        if (clean.isEmpty()) clean = "anon";
        try {
            byte[] d = MessageDigest.getInstance("SHA-256").digest(clean.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < 8 && i < d.length; i++) {
                sb.append(String.format("%02x", d[i]));
            }
            return sb.toString();
        } catch (Exception e) {
            return Integer.toHexString(clean.hashCode());
        }
    }

    @JavascriptInterface public String getCloudApiKey(String p) {
        if (p == null) return "";
        String prefKey = "cloud_api_key_" + p;
        return decryptSecret(prefs.getString(prefKey, ""), prefKey);
    }
    @JavascriptInterface public void setCloudApiKey(String p, String k) {
        if (p == null) return;
        String clean = k != null ? k.trim() : "";
        String prefKey = "cloud_api_key_" + p;
        if (clean.isEmpty()) prefs.edit().remove(prefKey).apply();
        else prefs.edit().putString(prefKey, encryptSecret(clean)).apply();
    }
    @JavascriptInterface public void clearCloudApiKey(String p) { if (p != null) prefs.edit().remove("cloud_api_key_" + p).apply(); }

    @JavascriptInterface public String getUserCloudApiKey(String ownerKey, String p) {
        if (p == null) return "";
        String prefKey = "cloud_api_key_u_" + hashOwnerScope(ownerKey) + "_" + p.trim().toLowerCase();
        return decryptSecret(prefs.getString(prefKey, ""), prefKey);
    }
    @JavascriptInterface public void setUserCloudApiKey(String ownerKey, String p, String k) {
        if (p == null) return;
        String clean = k != null ? k.trim() : "";
        String prefKey = "cloud_api_key_u_" + hashOwnerScope(ownerKey) + "_" + p.trim().toLowerCase();
        if (clean.isEmpty()) prefs.edit().remove(prefKey).apply();
        else prefs.edit().putString(prefKey, encryptSecret(clean)).apply();
    }
    @JavascriptInterface public void clearUserCloudApiKey(String ownerKey, String p) {
        if (p != null) {
            String prefKey = "cloud_api_key_u_" + hashOwnerScope(ownerKey) + "_" + p.trim().toLowerCase();
            prefs.edit().remove(prefKey).apply();
        }
    }

    @JavascriptInterface public String getGoogleOAuthClientId() { return prefs.getString("google_oauth_client_id", ""); }
    @JavascriptInterface public void setGoogleOAuthClientId(String cid) {
        if (cid != null) prefs.edit().putString("google_oauth_client_id", cid.trim()).apply();
    }

    private ServerSocket oauthLoopbackSocket = null;
    private String pendingLoopbackState = "";
    private volatile String pendingLoopbackPayloadJson = "";
    private String chosenGoogleAccountHint = "";

    private void stopLoopbackOAuthServer() {
        try {
            if (oauthLoopbackSocket != null) {
                oauthLoopbackSocket.close();
                oauthLoopbackSocket = null;
            }
        } catch (Exception ignored) {}
    }

    private void launchCustomTabUrl(String url) {
        Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        Bundle ctExtras = new Bundle();
        ctExtras.putBinder("android.support.customtabs.extra.SESSION", null);
        i.putExtras(ctExtras);
        i.putExtra("android.support.customtabs.extra.TOOLBAR_COLOR", 0xFFF8F3EA);
        i.putExtra("android.support.customtabs.extra.TITLE_VISIBILITY", 1);
        activity.startActivity(i);
    }

    private void openSystemBrowserForGoogleAuth(String url) {
        // Use a standard browser tab (prefer Chrome) rather than a Custom Tab session
        // so Firebase auth.signInWithPopup retains window.opener and avoids 3P storage blocking.
        try {
            Intent chromeIntent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            chromeIntent.setPackage("com.android.chrome");
            chromeIntent.addCategory(Intent.CATEGORY_BROWSABLE);
            chromeIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (chromeIntent.resolveActivity(activity.getPackageManager()) != null) {
                activity.startActivity(chromeIntent);
                return;
            }
        } catch (Exception ignored) {}
        try {
            Intent sysIntent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            sysIntent.addCategory(Intent.CATEGORY_BROWSABLE);
            sysIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(sysIntent);
        } catch (Exception ex) {
            launchCustomTabUrl(url);
        }
    }

    @JavascriptInterface
    public String consumePendingLoopbackGoogleSuccess(String state) {
        String s = pendingLoopbackPayloadJson;
        if (s == null || s.isEmpty()) return "";
        try {
            JSONObject o = new JSONObject(s);
            if (state != null && !state.isEmpty() && !state.equals(o.optString("state", ""))) {
                return "";
            }
            pendingLoopbackPayloadJson = "";
            return s;
        } catch (Exception e) {
            pendingLoopbackPayloadJson = "";
            return "";
        }
    }

    public void onGoogleAccountChooserCancelled() {
        activity.emitJs("if (typeof window.onNativeGoogleChooserCancelled === 'function') { window.onNativeGoogleChooserCancelled(); }");
    }

    public void onGoogleAccountChosen(String accountEmail) {
        chosenGoogleAccountHint = accountEmail != null ? accountEmail.trim() : "";
        activity.emitJs("if (typeof window.onNativeGoogleAccountSelected === 'function') { window.onNativeGoogleAccountSelected(" + JSONObject.quote(chosenGoogleAccountHint) + "); }");
        launchLoopbackFirebaseBridge(chosenGoogleAccountHint);
    }

    private void launchLoopbackFirebaseBridge(final String emailHint) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    stopLoopbackOAuthServer();
                    byte[] stRnd = new byte[16];
                    new SecureRandom().nextBytes(stRnd);
                    final String state = Base64.encodeToString(stRnd, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
                    pendingLoopbackState = state;
                    pendingLoopbackPayloadJson = "";
                    final ServerSocket srv = new ServerSocket(0, 12, InetAddress.getByName("127.0.0.1"));
                    srv.setSoTimeout(300000);
                    oauthLoopbackSocket = srv;
                    final int port = srv.getLocalPort();
                    final String bridgeUrl = "http://localhost:" + port + "/oauth/bridge?state=" + Uri.encode(state);
                    activity.runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            try {
                                openSystemBrowserForGoogleAuth(bridgeUrl);
                            } catch (Exception ex) {
                                activity.emitJs("if (typeof window.onNativeGoogleOAuthError === 'function') { window.onNativeGoogleOAuthError(" + JSONObject.quote("Unable to launch browser for Google Sign-In.") + "); }");
                            }
                        }
                    });

                    long deadline = System.currentTimeMillis() + 300000L;
                    while (!srv.isClosed() && System.currentTimeMillis() < deadline) {
                        try {
                            final Socket sock = srv.accept();
                            Thread connWorker = new Thread(new Runnable() {
                                @Override
                                public void run() {
                                    handleLoopbackOAuthSocket(sock, state, emailHint);
                                }
                            });
                            connWorker.setDaemon(true);
                            connWorker.start();
                        } catch (Exception e) {
                            break;
                        }
                    }
                } catch (Exception e) {
                    activity.emitJs("if (typeof window.onNativeGoogleOAuthError === 'function') { window.onNativeGoogleOAuthError(" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "Google OAuth bridge failed.") + "); }");
                }
            }
        }).start();
    }

    private void handleLoopbackOAuthSocket(Socket sock, String expectedState, String emailHint) {
        try {
            sock.setSoTimeout(15000);
            BufferedReader br = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8));
            String reqLine = br.readLine();
            if (reqLine == null) { sock.close(); return; }
            int contentLen = 0;
            String hdr;
            while ((hdr = br.readLine()) != null && !hdr.isEmpty()) {
                if (hdr.toLowerCase(Locale.US).startsWith("content-length:")) {
                    try { contentLen = Integer.parseInt(hdr.substring(15).trim()); } catch (Exception ignored) {}
                }
            }
            StringBuilder bodySb = new StringBuilder();
            if (contentLen > 0 && contentLen < 65536) {
                char[] buf = new char[contentLen];
                int readTotal = 0;
                while (readTotal < contentLen) {
                    int n = br.read(buf, readTotal, contentLen - readTotal);
                    if (n < 0) break;
                    readTotal += n;
                }
                bodySb.append(buf, 0, readTotal);
            }

            String[] parts = reqLine.split(" ");
            String method = parts.length > 0 ? parts[0] : "GET";
            String path = parts.length > 1 ? parts[1] : "/";

            if ("GET".equalsIgnoreCase(method) && path.startsWith("/favicon.ico")) {
                writeHttpResponse(sock, 204, "text/plain", "");
                sock.close();
                return;
            }
            if ("POST".equalsIgnoreCase(method) && path.startsWith("/oauth/complete")) {
                final String payloadStr = bodySb.toString();
                JSONObject obj = new JSONObject(payloadStr);
                String st = obj.optString("state", "");
                if (!expectedState.equals(st)) {
                    writeHttpResponse(sock, 400, "application/json", "{\"status\":\"error\",\"message\":\"State mismatch\"}");
                    sock.close();
                    return;
                }
                pendingLoopbackPayloadJson = payloadStr;
                writeHttpResponse(sock, 200, "application/json", "{\"status\":\"success\"}");
                sock.close();
                stopLoopbackOAuthServer();
                activity.emitJs("if (typeof window.onNativeLoopbackGoogleSuccess === 'function') { window.onNativeLoopbackGoogleSuccess(" + payloadStr + "); }");
                return;
            }
            if ("POST".equalsIgnoreCase(method) && path.startsWith("/oauth/cancel")) {
                pendingLoopbackPayloadJson = "";
                writeHttpResponse(sock, 200, "application/json", "{\"status\":\"cancelled\"}");
                sock.close();
                stopLoopbackOAuthServer();
                activity.emitJs("if (typeof window.onNativeGoogleChooserCancelled === 'function') { window.onNativeGoogleChooserCancelled(); }");
                return;
            }

            String safeHint = emailHint != null ? JSONObject.quote(emailHint) : "\"\"";
            String safeState = JSONObject.quote(expectedState);
            String html = "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
                + "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                + "<title>Sign in with Google - Adeet AI</title>"
                + "<script src='https://www.gstatic.com/firebasejs/10.7.1/firebase-app-compat.js'></script>"
                + "<script src='https://www.gstatic.com/firebasejs/10.7.1/firebase-auth-compat.js'></script>"
                + "<style>*{box-sizing:border-box;margin:0;padding:0}body{font-family:system-ui,-apple-system,sans-serif;background:#f8f3ea;color:#231f1a;display:flex;align-items:center;justify-content:center;min-height:100vh;padding:20px}"
                + ".card{background:#fffaf1;border:1px solid #e4d9c4;border-radius:22px;padding:28px 22px;max-width:400px;width:100%;text-align:center}"
                + "h2{font-size:24px;margin-bottom:8px;font-weight:600}.sub{font-size:14px;color:#7d7365;margin-bottom:20px;line-height:1.45}"
                + ".acct{display:inline-block;padding:6px 12px;border-radius:999px;background:#efe7d8;color:#231f1a;font-size:13px;font-weight:600;margin-bottom:18px}"
                + ".btn{display:inline-flex;align-items:center;justify-content:center;text-decoration:none;width:100%;min-height:48px;border-radius:999px;border:1px solid #e4d9c4;background:#ffffff;color:#231f1a;font-size:15px;font-weight:600;cursor:pointer}"
                + ".btn.primary{background:#d4704d;border-color:#d4704d;color:#fff;margin-bottom:10px}"
                + ".status{margin-top:16px;font-size:13.5px;color:#7d7365;word-break:break-word}</style></head><body><div class='card'>"
                + "<h2>Sign in to Adeet AI</h2>"
                + "<div class='sub'>Verify your Google account below and you will return automatically to Adeet AI.</div>"
                + (emailHint != null && !emailHint.isEmpty() ? "<div class='acct'>" + android.text.TextUtils.htmlEncode(emailHint) + "</div>" : "")
                + "<button id='btnGo' class='btn primary'>Continue with Google</button>"
                + "<a id='btnReturn' class='btn primary' style='display:none' href='com.adeet.ai://oauth2redirect?loopback=1&state=" + Uri.encode(expectedState) + "'>Return to Adeet AI</a>"
                + "<button id='btnCancel' class='btn'>Cancel</button>"
                + "<div id='st' class='status'>Ready to verify with Google...</div></div><script>"
                + "const firebaseConfig={apiKey:'AIzaSyCWOGC5tjWAU0Qr1LYIcve4Q04xqMWKjvk',authDomain:'adeet-ai.firebaseapp.com',projectId:'adeet-ai',storageBucket:'adeet-ai.firebasestorage.app',messagingSenderId:'399229600548',appId:'1:399229600548:web:27a365ce6a37e66236e9b1'};"
                + "firebase.initializeApp(firebaseConfig);const auth=firebase.auth();const hint=" + safeHint + ";const stVal=" + safeState + ";"
                + "let done=false;"
                + "async function completeUser(u){if(done||!u)return;done=true;const st=document.getElementById('st');st.textContent='Finalizing Adeet AI session...';"
                + "const idToken=await u.getIdToken(true);const payload={state:stVal,idToken:idToken,refreshToken:u.refreshToken||'',email:u.email||'',displayName:u.displayName||'',emailVerified:!!u.emailVerified,localId:u.uid||''};"
                + "const resp=await fetch('/oauth/complete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});"
                + "if(!resp.ok){done=false;st.textContent='Session verification rejected (HTTP '+resp.status+'). Try again.';return;}"
                + "st.textContent='Signed in as '+(u.email||'')+'. Returning to Adeet AI...';"
                + "document.getElementById('btnGo').style.display='none';document.getElementById('btnCancel').style.display='none';document.getElementById('btnReturn').style.display='inline-flex';"
                + "window.location.href='com.adeet.ai://oauth2redirect?loopback=1&state='+encodeURIComponent(stVal);}"
                + "auth.setPersistence(firebase.auth.Auth.Persistence.LOCAL).catch(()=>{});"
                + "auth.getRedirectResult().then(r=>{if(r&&r.user){completeUser(r.user);}}).catch(err=>{const st=document.getElementById('st');if(st&&err&&err.message)st.textContent='Google redirect note: '+err.message;});"
                + "document.getElementById('btnGo').onclick=async()=>{const st=document.getElementById('st');st.textContent='Opening Google Sign-In...';"
                + "const p=new firebase.auth.GoogleAuthProvider();p.addScope('email');p.addScope('profile');"
                + "const cp={prompt:'select_account'};if(hint)cp.login_hint=hint;p.setCustomParameters(cp);"
                + "try{const r=await auth.signInWithPopup(p);if(r&&r.user){await completeUser(r.user);return;}}catch(e){"
                + "const c=(e&&e.code)||'';"
                + "if(c==='auth/popup-closed-by-user'||c==='auth/cancelled-popup-request'){st.textContent='Google Sign-In was cancelled. Tap Continue with Google to retry.';return;}"
                + "try{st.textContent='Redirecting to Google...';await auth.signInWithRedirect(p);}catch(ex){st.textContent=(ex&&ex.message)||'Google Sign-In failed.';}}};"
                + "document.getElementById('btnCancel').onclick=async()=>{try{await fetch('/oauth/cancel',{method:'POST'});}catch(e){}window.location.href='com.adeet.ai://oauth2redirect?error=access_denied&state='+encodeURIComponent(stVal);};"
                + "</script></body></html>";
            writeHttpResponse(sock, 200, "text/html; charset=utf-8", html);
            sock.close();
        } catch (Exception e) {
            try { sock.close(); } catch (Exception ignored) {}
        }
    }

    private void writeHttpResponse(Socket sock, int code, String contentType, String body) throws Exception {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        String hdr = "HTTP/1.1 " + code + (code == 200 ? " OK" : " ERROR") + "\r\n"
            + "Content-Type: " + contentType + "\r\n"
            + "Content-Length: " + bytes.length + "\r\n"
            + "Connection: close\r\n\r\n";
        OutputStream os = sock.getOutputStream();
        os.write(hdr.getBytes(StandardCharsets.US_ASCII));
        os.write(bytes);
        os.flush();
    }

    @JavascriptInterface
    public String startGoogleOAuthFlow(String clientIdOverride) {
        try {
            String cid = (clientIdOverride != null && !clientIdOverride.trim().isEmpty())
                ? clientIdOverride.trim()
                : getGoogleOAuthClientId();
            if (cid.isEmpty()) {
                // Directly open native Android Google Account Chooser -> Chrome Custom Tabs Firebase Bridge (no setup modal!)
                try {
                    Intent chooser = AccountManager.newChooseAccountIntent(
                        null,
                        null,
                        new String[]{"com.google"},
                        null,
                        null,
                        null,
                        null
                    );
                    activity.startActivityForResult(chooser, MainActivity.GOOGLE_ACCOUNT_CHOOSER_REQ_CODE);
                    JSONObject choosing = new JSONObject();
                    choosing.put("status", "CHOOSING_ACCOUNT");
                    choosing.put("message", "Select your Google account.");
                    return choosing.toString();
                } catch (Exception accEx) {
                    launchLoopbackFirebaseBridge("");
                    JSONObject bridged = new JSONObject();
                    bridged.put("status", "BROWSER_OPENED");
                    bridged.put("message", "Opening Google account chooser in browser.");
                    return bridged.toString();
                }
            }

            byte[] rnd = new byte[32];
            new SecureRandom().nextBytes(rnd);
            String verifier = Base64.encodeToString(rnd, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(verifier.getBytes(StandardCharsets.US_ASCII));
            String challenge = Base64.encodeToString(digest, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);

            byte[] stRnd = new byte[16];
            new SecureRandom().nextBytes(stRnd);
            String state = Base64.encodeToString(stRnd, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
            prefs.edit().putString("oauth_pkce_verifier", encryptSecret(verifier)).putString("oauth_pkce_state", state).apply();

            String redirectUri = "com.adeet.ai:/oauth2redirect";
            String authUrl = "https://accounts.google.com/o/oauth2/v2/auth?"
                + "client_id=" + Uri.encode(cid)
                + "&redirect_uri=" + Uri.encode(redirectUri)
                + "&response_type=code"
                + "&scope=" + Uri.encode("openid email profile")
                + "&code_challenge=" + Uri.encode(challenge)
                + "&code_challenge_method=S256"
                + "&state=" + Uri.encode(state);

            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(authUrl));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);

            JSONObject ok = new JSONObject();
            ok.put("status", "BROWSER_OPENED");
            ok.put("state", state);
            ok.put("redirectUri", redirectUri);
            return ok.toString();
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "OAuth error") + "}";
        }
    }

    @JavascriptInterface
    public String consumeGoogleOAuthPkceVerifier(String state) {
        String expected = prefs.getString("oauth_pkce_state", "");
        String ver = decryptSecret(prefs.getString("oauth_pkce_verifier", ""), null);
        prefs.edit().remove("oauth_pkce_verifier").remove("oauth_pkce_state").apply();
        if (state == null || expected.isEmpty() || !expected.equals(state)) return "";
        return ver;
    }

    // ----------------------------------------------------------
    // 4. Network & Diagnostics
    // ----------------------------------------------------------

    @JavascriptInterface
    public boolean isNetworkAvailable() {
        try {
            ConnectivityManager cm = (ConnectivityManager) activity.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm != null) {
                NetworkInfo netInfo = cm.getActiveNetworkInfo();
                return netInfo != null && netInfo.isConnected();
            }
        } catch (Exception ignored) {}
        return false;
    }

    @JavascriptInterface
    public boolean isAirplaneMode() {
        try { return Settings.Global.getInt(activity.getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0) != 0; }
        catch (Exception e) { return false; }
    }

    // ----------------------------------------------------------
    // 5. Session & Account Persistence
    // ----------------------------------------------------------

    @JavascriptInterface public void saveSessionToken(String token) {
        if (token != null) prefs.edit().putString("auth_token", encryptSecret(token.trim())).apply();
    }
    @JavascriptInterface public String getSessionToken() { return decryptSecret(prefs.getString("auth_token", ""), "auth_token"); }
    @JavascriptInterface public void saveUserProfile(String json) { if (json != null) prefs.edit().putString("user_profile_json", json).apply(); }
    @JavascriptInterface public String getUserProfile() { return prefs.getString("user_profile_json", ""); }
    @JavascriptInterface public void saveAuthBundle(String json) {
        if (json != null) prefs.edit().putString("auth_bundle_json", encryptSecret(json)).apply();
    }
    @JavascriptInterface public String getAuthBundle() { return decryptSecret(prefs.getString("auth_bundle_json", ""), "auth_bundle_json"); }
    @JavascriptInterface public void clearAuthBundle() { prefs.edit().remove("auth_bundle_json").apply(); }
    @JavascriptInterface public void clearSession() { prefs.edit().remove("auth_token").remove("user_role").remove("user_profile_json").remove("auth_bundle_json").apply(); }
    @JavascriptInterface public String getAppVersion() { try { return activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).versionName; } catch (Exception e) { return "2.0.6"; } }

    @JavascriptInterface
    public void showToast(final String message) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() { Toast.makeText(activity, message, Toast.LENGTH_SHORT).show(); }
        });
    }

    @JavascriptInterface
    public void vibrate(long milliseconds) {
        try {
            Vibrator vibrator = (Vibrator) activity.getSystemService(Context.VIBRATOR_SERVICE);
            if (vibrator != null && vibrator.hasVibrator()) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    vibrator.vibrate(VibrationEffect.createOneShot(milliseconds, VibrationEffect.DEFAULT_AMPLITUDE));
                } else {
                    vibrator.vibrate(milliseconds);
                }
            }
        } catch (Exception ignored) {}
    }

    @JavascriptInterface
    public void notify(String title, String message) {
        try {
            NotificationManager nm = (NotificationManager) activity.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            Notification.Builder builder = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(activity, AdeetApplication.CHANNEL_ID)
                : new Notification.Builder(activity);
            builder.setContentTitle(title).setContentText(message).setSmallIcon(R.drawable.ic_stat_adeet).setAutoCancel(true);
            nm.notify((int) System.currentTimeMillis(), builder.build());
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public String probeLocalVideo(String path) { return videoEditor.probeVideoJson(path); }
    @JavascriptInterface public String extractLocalVideoThumbnail(String ownerKey, String path, long timeMs) { return videoEditor.extractThumbnail(ownerKey, path, timeMs); }
    @JavascriptInterface public String startLocalVideoTrim(String ownerKey, String path, long startMs, long endMs) { return videoEditor.startTrimJob(ownerKey, path, startMs, endMs); }
    @JavascriptInterface public String getLocalVideoJobStatus(String ownerKey, String jobId) { return videoEditor.getJobStatusJson(ownerKey, jobId); }
    @JavascriptInterface public boolean cancelLocalVideoJob(String ownerKey, String jobId) { return videoEditor.cancelJob(ownerKey, jobId); }

    @JavascriptInterface public String discoverInstalledAppsJson() { return actionExecutor.discoverInstalledAppsJson(); }

    @JavascriptInterface
    public String enqueueAssistantTask(String ownerKey, String title, String stepsJson, boolean requiresOnline) {
        try {
            return taskEngine.enqueueTask(ownerKey, title, new JSONArray(stepsJson != null ? stepsJson : "[]"), requiresOnline);
        } catch (Exception e) {
            return "{\"status\":\"error\",\"message\":\"Invalid steps JSON\"}";
        }
    }

    @JavascriptInterface public String cancelAssistantTask(String ownerKey, String taskId) { return taskEngine.cancelUserTask(ownerKey, taskId); }
    @JavascriptInterface public String confirmAssistantTaskStep(String ownerKey, String taskId, int stepIndex, boolean approved) { return taskEngine.confirmPendingStep(ownerKey, taskId, stepIndex, approved); }

    @JavascriptInterface
    public void emergencyStopAutomation() {
        Intent i = new Intent(activity, EmergencyStopReceiver.class);
        i.setAction(EmergencyStopReceiver.ACTION_EMERGENCY_STOP);
        activity.sendBroadcast(i);
        stopSpeaking();
    }

    @JavascriptInterface public boolean isAccessibilityAutomationEnabled() { return AdeetAccessibilityService.isServiceEnabled(); }
    @JavascriptInterface
    public void openAccessibilitySettings() {
        try {
            Intent i = new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface
    public String readVisibleUiJson() {
        AdeetAccessibilityService acc = AdeetAccessibilityService.getInstance();
        return acc != null ? acc.readVisibleUiSummaryJson() : "{\"status\":\"DISABLED\",\"message\":\"Accessibility Service not enabled.\"}";
    }

    @JavascriptInterface public String getBrowserEngineStatus(String ownerKey) { return browserEngine.getStatusJson(ownerKey); }
    @JavascriptInterface public void setBrowserEngineEnabled(boolean enabled) { browserEngine.setEnabled(enabled); }
    @JavascriptInterface public void setBrowserEnginePaused(boolean paused) { browserEngine.setPaused(paused); }
    @JavascriptInterface public void setBrowserClearOnClose(boolean clear) { browserEngine.setClearOnClose(clear); }
    @JavascriptInterface public String browseIsolatedUrl(String ownerKey, String url) { return browserEngine.navigateAndExtractJson(ownerKey, url); }
    @JavascriptInterface public void closeIsolatedBrowserSession(String ownerKey) { browserEngine.closeSession(ownerKey); }

    @JavascriptInterface public boolean hasScreenCaptureConsent() { return AdeetMediaProjectionService.hasActiveConsent(); }
    @JavascriptInterface
    public void requestScreenCaptureConsent() {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    MediaProjectionManager mpm = (MediaProjectionManager) activity.getSystemService(Context.MEDIA_PROJECTION_SERVICE);
                    if (mpm != null) {
                        activity.startActivityForResult(mpm.createScreenCaptureIntent(), MainActivity.MEDIA_PROJECTION_REQ_CODE);
                    }
                } catch (Exception ignored) {}
            }
        });
    }

    @JavascriptInterface
    public void captureEphemeralScreenForTask(String ownerKey, String taskId) {
        try {
            Intent i = new Intent(activity, AdeetMediaProjectionService.class);
            i.setAction(AdeetMediaProjectionService.ACTION_CAPTURE_INTERNAL);
            i.putExtra("ownerKey", ownerKey);
            i.putExtra("taskId", taskId);
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface
    public void stopScreenCaptureService() {
        try {
            Intent i = new Intent(activity, AdeetMediaProjectionService.class);
            i.setAction(AdeetMediaProjectionService.ACTION_STOP_CAPTURE);
            activity.startService(i);
        } catch (Exception ignored) {}
    }

    @JavascriptInterface public void setGeneralNotificationSummaryEnabled(boolean enabled) { capabilitiesHelper.setGeneralNotificationSummaryEnabled(enabled); }
    @JavascriptInterface public String getCategorizedNotificationsJson() { return capabilitiesHelper.getCategorizedNotificationsJson(); }
    @JavascriptInterface public String searchAccessibleFilesJson(String query, int limit) { return capabilitiesHelper.searchAccessibleFilesJson(query, limit); }
    @JavascriptInterface public void openSafFolderPicker() { capabilitiesHelper.openSafFolderPicker(MainActivity.FILE_CHOOSER_REQ_CODE); }
    @JavascriptInterface public String adjustAndroidSettingJson(String setting, String val) { return capabilitiesHelper.adjustSettingJson(setting, val); }
    @JavascriptInterface public String inspectClipboardJson(boolean allowSensitive) { return capabilitiesHelper.inspectClipboardJson(allowSensitive); }
    @JavascriptInterface public String prepareShareIntentJson(String text, String subject, boolean confirmed) { return capabilitiesHelper.prepareShareIntentJson(text, subject, confirmed); }

    @JavascriptInterface
    public void showFloatingOrb(String state, String text) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && Settings.canDrawOverlays(activity)) {
            Intent ov = new Intent(activity, FloatingOverlayService.class);
            ov.setAction(FloatingOverlayService.ACTION_SHOW_ORB);
            ov.putExtra("state", state != null ? state : "IDLE");
            ov.putExtra("text", text != null ? text : "Ready");
            activity.startService(ov);
        }
    }

    @JavascriptInterface
    public boolean isFloatingOrbActive() {
        return FloatingOverlayService.isOrbActive();
    }

    @JavascriptInterface
    public String getAllUsersTaskMetadataForOwner(boolean ownerSessionVerified) {
        if (!ownerSessionVerified) return "[]";
        return db.getAllUsersTaskMetadataForOwner();
    }

    @JavascriptInterface
    public String getGuidedPermissionsChecklistJson(String ownerKey) {
        JSONArray arr = new JSONArray();
        try {
            JSONObject saved = new JSONObject(db.getUserPermissionsStateJson(ownerKey));
            boolean micOk = activity.hasAudioPermission();
            boolean overlayOk = Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(activity);
            boolean accOk = AdeetAccessibilityService.isServiceEnabled();
            boolean notifAccessOk = AdeetNotificationListener.isListenerConnected();
            boolean projOk = AdeetMediaProjectionService.hasActiveConsent();
            boolean writeSetOk = Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.System.canWrite(activity);
            Object[][] specs = {
                {"microphone", "Microphone", "Voice commands, tap-to-talk dictation, and optional OK Adeet wake word.", micOk},
                {"overlay", "Floating Orb Overlay", "Allows the draggable Adeet AI orb above other apps (hidden by default until activated).", overlayOk},
                {"accessibility", "Accessibility Service (Optional)", "Tap buttons, scroll, and enter non-sensitive text cleanly; pauses on locks/passwords/OTPs.", accOk},
                {"notification_access", "Notification Access (Optional)", "Summarize notifications and prepare replies locally without auto-sending.", notifAccessOk},
                {"mediaprojection", "Screen Understanding (Per-Task Consent)", "Ephemeral internal task capture with system indicator and immediate auto-delete.", projOk},
                {"write_settings", "System Settings Control", "Adjust brightness and screen auto-rotation safely.", writeSetOk},
                {"files_saf", "File Picker (Storage Access)", "Browse or export chosen files cleanly via Android SAF picker.", true}
            };
            for (Object[] sp : specs) {
                String k = (String) sp[0];
                boolean granted = (Boolean) sp[3];
                db.setUserPermissionState(ownerKey, k, granted, saved.optJSONObject(k) != null && saved.optJSONObject(k).optBoolean("declined_once", false));
                JSONObject row = new JSONObject();
                row.put("key", k);
                row.put("title", sp[1]);
                row.put("explanation", sp[2]);
                row.put("granted", granted);
                row.put("declinedOnce", saved.optJSONObject(k) != null && saved.optJSONObject(k).optBoolean("declined_once", false));
                arr.put(row);
            }
        } catch (Exception ignored) {}
        return arr.toString();
    }

    @JavascriptInterface
    public void openSpecificPermissionScreen(String permKey) {
        try {
            if ("microphone".equals(permKey)) { requestAudioPermission(); return; }
            if ("overlay".equals(permKey)) { requestOverlayPermission(); return; }
            if ("accessibility".equals(permKey)) { openAccessibilitySettings(); return; }
            if ("notification_access".equals(permKey)) { openNotificationAccessSettings(); return; }
            if ("mediaprojection".equals(permKey)) { requestScreenCaptureConsent(); return; }
            if ("write_settings".equals(permKey)) {
                Intent i = new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + activity.getPackageName()));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(i);
                return;
            }
            openAppPermissionsSettings();
        } catch (Exception ignored) {}
    }

    @JavascriptInterface
    public String getVoiceAudioDiagnosticsJson() {
        JSONObject o = new JSONObject();
        try {
            o.put("ttsInitialized", ttsInitialized);
            o.put("ttsSpeakingActive", ttsSpeakingActive);
            o.put("ttsPaused", ttsPaused);
            o.put("micMutedByAdeetSpeech", micMutedByAdeetSpeech);
            o.put("audioMode", audioManager != null ? audioManager.getMode() : -1);
            o.put("isMicMuted", audioManager != null && audioManager.isMicrophoneMute());
            o.put("musicVol", audioManager != null ? audioManager.getStreamVolume(AudioManager.STREAM_MUSIC) : -1);
            o.put("musicMaxVol", audioManager != null ? audioManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC) : -1);
            o.put("voiceCallVol", audioManager != null ? audioManager.getStreamVolume(AudioManager.STREAM_VOICE_CALL) : -1);
            o.put("voiceCallMaxVol", audioManager != null ? audioManager.getStreamMaxVolume(AudioManager.STREAM_VOICE_CALL) : -1);
            o.put("callAssistantActive", callAssistantActive);
            o.put("inCallSpeechActive", inCallSpeechActive);
            o.put("routeType", resolveActiveAudioRouteLabel());
            o.put("speakerphoneOn", audioManager != null && audioManager.isSpeakerphoneOn());
            o.put("defaultTtsEngine", tts != null ? tts.getDefaultEngine() : "");
            JSONArray logs = new JSONArray();
            synchronized (voiceDiagLog) {
                for (String s : voiceDiagLog) logs.put(s);
            }
            o.put("logs", logs);
        } catch (Exception ignored) {}
        return o.toString();
    }

    @JavascriptInterface
    public String getDeviceBatteryStatusJson() {
        JSONObject out = new JSONObject();
        try {
            Intent bat = activity.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            int lvl = bat != null ? bat.getIntExtra(android.os.BatteryManager.EXTRA_LEVEL, -1) : -1;
            int scale = bat != null ? bat.getIntExtra(android.os.BatteryManager.EXTRA_SCALE, 100) : 100;
            int status = bat != null ? bat.getIntExtra(android.os.BatteryManager.EXTRA_STATUS, -1) : -1;
            int pct = (lvl >= 0 && scale > 0) ? Math.round((lvl * 100f) / scale) : -1;
            boolean charging = (status == android.os.BatteryManager.BATTERY_STATUS_CHARGING || status == android.os.BatteryManager.BATTERY_STATUS_FULL);
            out.put("present", pct >= 0);
            out.put("percent", pct);
            out.put("power_plugged", charging);
        } catch (Exception e) {
            try { out.put("present", false); out.put("error", String.valueOf(e.getMessage())); } catch (Exception ignored) {}
        }
        return out.toString();
    }

    @JavascriptInterface
    public String getDeviceClipboardText() {
        try {
            ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null && cm.hasPrimaryClip() && cm.getPrimaryClip() != null && cm.getPrimaryClip().getItemCount() > 0) {
                CharSequence cs = cm.getPrimaryClip().getItemAt(0).coerceToText(activity);
                return cs != null ? cs.toString() : "";
            }
        } catch (Exception ignored) {}
        return "";
    }

    @JavascriptInterface
    public boolean setDeviceClipboardText(String text) {
        try {
            ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(ClipData.newPlainText("Adeet AI", text == null ? "" : text));
                return true;
            }
        } catch (Exception ignored) {}
        return false;
    }

    @JavascriptInterface
    public String getLocalWorkspacePresetsJson() {
        String saved = prefs.getString("local_workspace_presets_json", "");
        if (saved != null && !saved.isEmpty()) return saved;
        return "[{\"id\":\"study\",\"name\":\"Study Mode\",\"volume_pct\":35,\"brightness_pct\":75,\"focus_quiet\":true},{\"id\":\"coding\",\"name\":\"Coding Mode\",\"volume_pct\":40,\"brightness_pct\":85,\"focus_quiet\":true},{\"id\":\"focus\",\"name\":\"Focus Mode\",\"volume_pct\":20,\"brightness_pct\":70,\"focus_quiet\":true},{\"id\":\"cinema\",\"name\":\"Cinema Mode\",\"volume_pct\":85,\"brightness_pct\":45,\"focus_quiet\":true}]";
    }

    @JavascriptInterface
    public void saveLocalWorkspacePresetsJson(String jsonArr) {
        prefs.edit().putString("local_workspace_presets_json", jsonArr == null ? "[]" : jsonArr).apply();
    }

    @JavascriptInterface
    public boolean openOAuthBrowser(String url) {
        if (url == null) return false;
        String trimmed = url.trim();
        if (!trimmed.startsWith("https://")) return false;
        try {
            launchCustomTabUrl(trimmed);
            return true;
        } catch (Exception e) {
            try {
                Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(trimmed));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(i);
                return true;
            } catch (Exception ex) {
                return false;
            }
        }
    }

    @JavascriptInterface
    public String getPhoneAgentStatusJson() {
        JSONObject out = new JSONObject();
        try {
            boolean accOk = AdeetAccessibilityService.isServiceEnabled();
            boolean notifOk = AdeetNotificationListener.isListenerConnected();
            boolean audioOk = activity.hasAudioPermission();
            boolean overlayOk = Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(activity);
            AdeetAccessibilityService acc = AdeetAccessibilityService.getInstance();
            boolean locked = acc != null && acc.isDeviceLocked();
            String pairedRaw = prefs.getString("adeet_paired_desktop_json", "");
            boolean pairedOk = false;
            String pairedLabel = "";
            String pairedUrl = "";
            if (pairedRaw != null && !pairedRaw.isEmpty()) {
                try {
                    JSONObject p = new JSONObject(pairedRaw);
                    pairedUrl = p.optString("base_url", "");
                    pairedLabel = p.optString("device_name", "Paired Windows PC");
                    pairedOk = !pairedUrl.isEmpty();
                } catch (Exception ignored) {}
            }
            out.put("platform", "android");
            out.put("accessibilityEnabled", accOk);
            out.put("notificationAccessEnabled", notifOk);
            out.put("audioPermissionGranted", audioOk);
            out.put("overlayGranted", overlayOk);
            out.put("deviceLocked", locked);
            out.put("activeControlIndicator", accOk && !AdeetAccessibilityService.isEmergencyStopped());
            out.put("backgroundSyncEnabled", prefs.getBoolean("adeet_phone_bg_agent", true));
            out.put("pairedDesktopConfigured", pairedOk);
            out.put("pairedDesktopLabel", pairedLabel);
            out.put("pairedDesktopUrl", pairedUrl);
            out.put("accessibilityDisclosure", "Optional Android Accessibility is user-activated in System Settings, skips password/OTP fields and lock screens, and never reads passwords from other apps.");
            out.put("limitationsNote", "Android does not permit background apps to bypass lock screens, protected banking/DRM overlays, or OS permission prompts.");
        } catch (Exception ignored) {}
        return out.toString();
    }

    @JavascriptInterface
    public void setPhoneBackgroundAgentEnabled(boolean enabled) {
        prefs.edit().putBoolean("adeet_phone_bg_agent", enabled).apply();
    }

    @JavascriptInterface
    public boolean savePairedDesktopJson(String jsonStr) {
        try {
            if (jsonStr == null || jsonStr.trim().isEmpty()) {
                prefs.edit().remove("adeet_paired_desktop_json").apply();
                return true;
            }
            JSONObject obj = new JSONObject(jsonStr);
            prefs.edit().putString("adeet_paired_desktop_json", obj.toString()).apply();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    @JavascriptInterface
    public String getPairedDesktopJson() {
        String raw = prefs.getString("adeet_paired_desktop_json", "");
        return (raw == null || raw.isEmpty()) ? "{}" : raw;
    }

    @JavascriptInterface
    public boolean showAgentNotification(String title, String body) {
        try {
            NotificationManager nm = (NotificationManager) activity.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return false;
            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(activity, AdeetApplication.CHANNEL_ID)
                : new Notification.Builder(activity);
            b.setSmallIcon(android.R.drawable.ic_dialog_info)
             .setContentTitle(title == null || title.trim().isEmpty() ? "Adeet Dots" : title.trim())
             .setContentText(body == null ? "" : body.trim())
             .setAutoCancel(true);
            nm.notify((int) (System.currentTimeMillis() & 0x7fffffff), b.build());
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    @JavascriptInterface
    public String triggerEmergencyStopAll() {
        try {
            AdeetAccessibilityService.triggerEmergencyStop();
            stopSpeaking();
            cancelSpeechInput();
            hideFloatingOverlay();
            return "{\"status\":\"stopped\",\"message\":\"Stopped Android voice, overlay, and accessibility automation.\"}";
        } catch (Exception e) {
            return "{\"status\":\"error\",\"message\":\"Stop failed.\"}";
        }
    }

    public void destroy() {
        try {
            if (noisyReceiver != null) {
                activity.unregisterReceiver(noisyReceiver);
                noisyReceiver = null;
            }
        } catch (Exception ignored) {}
        mainSttHandler.removeCallbacksAndMessages(null);
        try {
            if (inlineRecognizer != null) {
                inlineRecognizer.destroy();
                inlineRecognizer = null;
            }
        } catch (Exception ignored) {}
        stopLoopbackOAuthServer();
        ensureOwnerMicRestored("destroy");
        abandonAudioFocus();
        if (tts != null) {
            try { tts.stop(); tts.shutdown(); } catch (Exception ignored) {}
        }
        try { videoEditor.shutdown(); } catch (Exception ignored) {}
    }
}
