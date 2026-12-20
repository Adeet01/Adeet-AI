package com.adeet.ai;

import android.Manifest;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.media.audiofx.AutomaticGainControl;
import android.media.audiofx.NoiseSuppressor;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.telephony.PhoneStateListener;
import android.telephony.TelephonyCallback;
import android.telephony.TelephonyManager;
import android.util.Log;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.Executor;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Privacy-first foreground microphone service for "Hey Adeet" hotword detection.
 * Stage 1: On-device AudioRecord acoustic VAD + NoiseSuppressor + adaptive noise-floor tracking
 *          in volatile RAM (zero disk recording, zero continuous cloud audio streaming).
 * Stage 2: Only on qualified speech burst, releases AudioRecord cleanly and runs on-device/offline
 *          SpeechRecognizer + phonetic Levenshtein matcher to detect "Hey Adeet".
 * Respects Android 16 FGS microphone rules, call pauses, lock-screen OS limits, sensitivity, and cooldown.
 */
public class WakeWordService extends Service {
    private static final String TAG = "AdeetWakeWord";
    public static final String CHANNEL_ID = "adeet_wakeword_channel";
    public static final int NOTIF_ID = 7701;
    public static final String ACTION_START = "com.adeet.ai.WAKEWORD_START";
    public static final String ACTION_STOP = "com.adeet.ai.WAKEWORD_STOP";
    public static final String ACTION_PAUSE_USER = "com.adeet.ai.WAKEWORD_PAUSE_USER";
    public static final String ACTION_RESUME_USER = "com.adeet.ai.WAKEWORD_RESUME_USER";
    public static final String ACTION_TAP_SPEAK = "com.adeet.ai.WAKEWORD_TAP_SPEAK";
    public static final String ACTION_PAUSE_FOR_STT = "com.adeet.ai.WAKEWORD_PAUSE";
    public static final String ACTION_RESUME_AFTER_STT = "com.adeet.ai.WAKEWORD_RESUME";
    public static final String BROADCAST_TRIGGERED = "com.adeet.ai.WAKE_WORD_TRIGGERED";
    public static final String BROADCAST_STATE = "com.adeet.ai.WAKE_WORD_STATE";
    public static final String BROADCAST_CALL_PAUSE = "com.adeet.ai.CALL_PAUSE_TTS";

    private static volatile WakeWordService activeInstance = null;
    private static volatile boolean running = false;
    private static volatile boolean pausedForStt = false;
    private static volatile boolean pausedByUser = false;
    private static volatile boolean pausedForCall = false;
    private static volatile long lastSyncSttPauseMs = 0L;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private Runnable pendingVadResumeTask;
    private SharedPreferences prefs;
    private AudioManager audioManager;
    private SpeechRecognizer recognizer;
    private volatile boolean activeVerifyCycle = false;
    private volatile long lastTriggerMs = 0L;
    private volatile int consecutiveVerifyFailures = 0;

    // On-device Stage-1 AudioRecord VAD state (RAM only)
    private volatile boolean vadLoopActive = false;
    private Thread vadThread;
    private AudioRecord audioRecord;
    private NoiseSuppressor noiseSuppressor;
    private AutomaticGainControl autoGainControl;

    private BroadcastReceiver screenReceiver;
    private TelephonyManager telephonyManager;
    private Object telephonyCallbackObj;
    @SuppressWarnings("deprecation")
    private PhoneStateListener legacyPhoneListener;

    private final Runnable callPollTask = new Runnable() {
        @Override
        public void run() {
            checkAudioModeCallState();
            if (running) {
                mainHandler.postDelayed(this, 1800L);
            }
        }
    };

    public static boolean isRunning() {
        return running && !pausedByUser;
    }

    public static boolean isPausedByUser() {
        return pausedByUser;
    }

    /**
     * Synchronously pauses wake-word AudioRecord/SpeechRecognizer in-process before inline dictation starts,
     * eliminating binder/mic contention races. Returns true if hardware mic/recognizer had to be torn down.
     */
    public static synchronized boolean pauseSynchronouslyForStt() {
        pausedForStt = true;
        lastSyncSttPauseMs = System.currentTimeMillis();
        WakeWordService inst = activeInstance;
        if (inst == null) return false;
        if (inst.pendingVadResumeTask != null) {
            inst.mainHandler.removeCallbacks(inst.pendingVadResumeTask);
            inst.pendingVadResumeTask = null;
        }
        boolean hadActiveCapture = inst.vadLoopActive || inst.activeVerifyCycle || inst.audioRecord != null || inst.recognizer != null;
        try {
            inst.stopVadLoop();
            inst.destroyRecognizer();
            if (running && !pausedByUser && !pausedForCall) {
                inst.emitState("paused", "Listening for command...");
            }
        } catch (Exception ignored) {}
        return hadActiveCapture;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        activeInstance = this;
        prefs = getSharedPreferences("adeet_ai_prefs", MODE_PRIVATE);
        audioManager = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
        ensureChannel();
        registerScreenReceiver();
        registerCallStateObserver();
    }

    private void registerScreenReceiver() {
        if (screenReceiver != null) return;
        screenReceiver = new BroadcastReceiver() {
            @Override
            public void onReceive(Context context, Intent intent) {
                if (intent == null) return;
                String act = intent.getAction();
                if (Intent.ACTION_SCREEN_OFF.equals(act)) {
                    if (running && !pausedByUser) {
                        stopVadLoop();
                        destroyRecognizer();
                        updateNotification("Paused while screen is locked", "Unlock to resume \"Hey Adeet\" mic listener", true);
                        emitState("paused_lock", "Screen locked — microphone listener paused automatically.");
                    }
                    return;
                }
                if (Intent.ACTION_USER_PRESENT.equals(act) || Intent.ACTION_SCREEN_ON.equals(act)) {
                    if (running && !pausedForStt && !pausedByUser && !pausedForCall && !isScreenLocked()) {
                        consecutiveVerifyFailures = 0;
                        updateNotification("Listening for \"Hey Adeet\"", "On-device noise-filtered wake listener active", false);
                        emitState("listening", "Hey Adeet foreground listener active.");
                        ensureVadRunning();
                    }
                }
            }
        };
        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_SCREEN_OFF);
        f.addAction(Intent.ACTION_USER_PRESENT);
        f.addAction(Intent.ACTION_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(screenReceiver, f, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(screenReceiver, f);
        }
    }

    private void registerCallStateObserver() {
        try {
            telephonyManager = (TelephonyManager) getSystemService(Context.TELEPHONY_SERVICE);
            if (telephonyManager == null) return;
            boolean hasPhonePerm = Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || checkSelfPermission(Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED;
            if (!hasPhonePerm) return;

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                TelephonyCallback cb = new CallStateCallbackImpl();
                telephonyCallbackObj = cb;
                Executor exec = new Executor() {
                    @Override public void execute(Runnable command) { mainHandler.post(command); }
                };
                telephonyManager.registerTelephonyCallback(exec, cb);
            } else {
                registerLegacyPhoneListener();
            }
        } catch (Exception e) {
            Log.w(TAG, "Call state listener setup skipped", e);
        }
    }

    private class CallStateCallbackImpl extends TelephonyCallback implements TelephonyCallback.CallStateListener {
        @Override
        public void onCallStateChanged(int state) {
            handleCallStateChange(state);
        }
    }

    @SuppressWarnings("deprecation")
    private void registerLegacyPhoneListener() {
        legacyPhoneListener = new PhoneStateListener() {
            @Override
            public void onCallStateChanged(int state, String phoneNumber) {
                handleCallStateChange(state);
            }
        };
        telephonyManager.listen(legacyPhoneListener, PhoneStateListener.LISTEN_CALL_STATE);
    }

    private void handleCallStateChange(int callState) {
        boolean inCall = (callState == TelephonyManager.CALL_STATE_RINGING || callState == TelephonyManager.CALL_STATE_OFFHOOK);
        boolean callAssistPref = prefs.getBoolean("call_convo_enabled", false) || prefs.getBoolean("call_recording_pref", false);
        if (callAssistPref) {
            if (callState == TelephonyManager.CALL_STATE_RINGING) {
                Intent ci = new Intent(this, CallAssistantService.class);
                ci.setAction(CallAssistantService.ACTION_PHONE_RINGING);
                ci.putExtra("call_source", "SIM Call");
                ci.putExtra("is_voip", false);
                CallStateReceiver.startCallServiceSafely(this, ci, true);
            } else if (callState == TelephonyManager.CALL_STATE_OFFHOOK) {
                Intent co = new Intent(this, CallAssistantService.class);
                co.setAction(CallAssistantService.ACTION_PHONE_OFFHOOK);
                CallStateReceiver.startCallServiceSafely(this, co, false);
            } else {
                Intent cd = new Intent(this, CallAssistantService.class);
                cd.setAction(CallAssistantService.ACTION_PHONE_IDLE);
                CallStateReceiver.startCallServiceSafely(this, cd, false);
            }
        }
        if (inCall && !pausedForCall) {
            pausedForCall = true;
            stopVadLoop();
            destroyRecognizer();
            Intent cp = new Intent(BROADCAST_CALL_PAUSE);
            cp.setPackage(getPackageName());
            cp.putExtra("in_call", true);
            sendBroadcast(cp);
            updateNotification("Paused during phone call", "Will resume automatically when call ends", true);
            emitState("paused_call", "Paused automatically during phone call.");
        } else if (!inCall && pausedForCall) {
            pausedForCall = false;
            Intent cp = new Intent(BROADCAST_CALL_PAUSE);
            cp.setPackage(getPackageName());
            cp.putExtra("in_call", false);
            sendBroadcast(cp);
            if (running && !pausedByUser && !pausedForStt) {
                mainHandler.postDelayed(new Runnable() {
                    @Override
                    public void run() {
                        if (running && !pausedByUser && !pausedForCall && !pausedForStt) {
                            updateNotification("Listening for \"Hey Adeet\"", "Resumed after phone call", false);
                            emitState("listening", "Hey Adeet resumed after phone call.");
                            ensureVadRunning();
                        }
                    }
                }, 900L);
            }
        }
    }

    private void checkAudioModeCallState() {
        if (audioManager == null) return;
        try {
            int mode = audioManager.getMode();
            boolean inCallAudio = (mode == AudioManager.MODE_IN_CALL || mode == AudioManager.MODE_RINGTONE || mode == AudioManager.MODE_IN_COMMUNICATION);
            if (inCallAudio && !pausedForCall) {
                handleCallStateChange(TelephonyManager.CALL_STATE_OFFHOOK);
            } else if (!inCallAudio && pausedForCall) {
                boolean hasTelInCall = false;
                try {
                    if (telephonyManager != null && checkSelfPermission(Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED) {
                        int st = telephonyManager.getCallState();
                        hasTelInCall = (st != TelephonyManager.CALL_STATE_IDLE);
                    }
                } catch (Exception ignored) {}
                if (!hasTelInCall) {
                    handleCallStateChange(TelephonyManager.CALL_STATE_IDLE);
                }
            }
        } catch (Exception ignored) {}
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent != null ? intent.getAction() : ACTION_START;
        if (ACTION_STOP.equals(action)) {
            stopCleanly("stopped", "Hey Adeet listening stopped.");
            return START_NOT_STICKY;
        }
        if (ACTION_PAUSE_USER.equals(action)) {
            pausedByUser = true;
            stopVadLoop();
            destroyRecognizer();
            updateNotification("Hey Adeet Paused", "Tap Resume or Open to listen again", true);
            emitState("paused_user", "Wake-word listening paused.");
            return START_STICKY;
        }
        if (ACTION_RESUME_USER.equals(action)) {
            pausedByUser = false;
            consecutiveVerifyFailures = 0;
            if (running && !pausedForCall && !pausedForStt) {
                updateNotification("Listening for \"Hey Adeet\"", "On-device noise-filtered wake listener active", false);
                emitState("listening", "Hey Adeet resumed.");
                ensureVadRunning();
            }
            return START_STICKY;
        }
        if (ACTION_TAP_SPEAK.equals(action)) {
            dispatchWakeTrigger("", "Adeet");
            return START_STICKY;
        }
        if (ACTION_PAUSE_FOR_STT.equals(action)) {
            pausedForStt = true;
            lastSyncSttPauseMs = System.currentTimeMillis();
            if (pendingVadResumeTask != null) {
                mainHandler.removeCallbacks(pendingVadResumeTask);
                pendingVadResumeTask = null;
            }
            stopVadLoop();
            destroyRecognizer();
            emitState("paused", "Listening for command...");
            return START_STICKY;
        }
        if (ACTION_RESUME_AFTER_STT.equals(action)) {
            if (System.currentTimeMillis() - lastSyncSttPauseMs < 450L) {
                return START_STICKY;
            }
            pausedForStt = false;
            if (pendingVadResumeTask != null) {
                mainHandler.removeCallbacks(pendingVadResumeTask);
            }
            if (running && !pausedByUser && !pausedForCall) {
                pendingVadResumeTask = new Runnable() {
                    @Override public void run() {
                        pendingVadResumeTask = null;
                        if (running && !pausedByUser && !pausedForCall && !pausedForStt && !isScreenLocked()) {
                            ensureVadRunning();
                        }
                    }
                };
                mainHandler.postDelayed(pendingVadResumeTask, 600L);
            }
            return START_STICKY;
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
            checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            emitState("permission_needed", "Microphone permission required for Hey Adeet. Enable Microphone in Android Settings.");
            stopSelf();
            return START_NOT_STICKY;
        }

        try {
            Notification notif = buildNotification("Listening for \"Hey Adeet\"", "On-device noise-filtered wake listener active", false);
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } else {
                startForeground(NOTIF_ID, notif);
            }
        } catch (Exception e) {
            Log.w(TAG, "Failed to enter foreground microphone service", e);
            emitState("unavailable", "Android blocked background microphone service start: " + e.getMessage() + ". Open Adeet AI and tap Enable again.");
            stopSelf();
            return START_NOT_STICKY;
        }

        running = true;
        pausedByUser = false;
        pausedForStt = false;
        consecutiveVerifyFailures = 0;
        prefs.edit().putBoolean("wake_word_enabled", true).apply();
        emitState("listening", "Hey Adeet foreground listener active.");
        ensureVadRunning();
        mainHandler.removeCallbacks(callPollTask);
        mainHandler.postDelayed(callPollTask, 1800L);
        return START_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        activeInstance = null;
        running = false;
        pausedForStt = false;
        pausedForCall = false;
        mainHandler.removeCallbacksAndMessages(null);
        stopVadLoop();
        destroyRecognizer();
        try {
            if (screenReceiver != null) {
                unregisterReceiver(screenReceiver);
                screenReceiver = null;
            }
        } catch (Exception ignored) {}
        try {
            if (telephonyManager != null) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && telephonyCallbackObj instanceof TelephonyCallback) {
                    telephonyManager.unregisterTelephonyCallback((TelephonyCallback) telephonyCallbackObj);
                } else if (legacyPhoneListener != null) {
                    unregisterLegacyPhoneListener();
                }
            }
        } catch (Exception ignored) {}
        super.onDestroy();
    }

    @SuppressWarnings("deprecation")
    private void unregisterLegacyPhoneListener() {
        telephonyManager.listen(legacyPhoneListener, PhoneStateListener.LISTEN_NONE);
    }

    private void stopCleanly(String state, String msg) {
        running = false;
        pausedForStt = false;
        pausedByUser = false;
        pausedForCall = false;
        mainHandler.removeCallbacksAndMessages(null);
        stopVadLoop();
        destroyRecognizer();
        prefs.edit().putBoolean("wake_word_enabled", false).apply();
        emitState(state, msg);
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(STOP_FOREGROUND_REMOVE);
            } else {
                stopForeground(true);
            }
        } catch (Exception ignored) {}
        stopSelf();
    }

    private void ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID,
                    "Hey Adeet Voice Listener",
                    NotificationManager.IMPORTANCE_LOW
                );
                ch.setDescription("Visible notification while Hey Adeet microphone listener is active.");
                nm.createNotificationChannel(ch);
            }
        }
    }

    private void updateNotification(String title, String content, boolean paused) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) {
                nm.notify(NOTIF_ID, buildNotification(title, content, paused));
            }
        } catch (Exception ignored) {}
    }

    private Notification buildNotification(String title, String content, boolean isPaused) {
        int piFlags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
            ? PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            : PendingIntent.FLAG_UPDATE_CURRENT;

        Intent openIntent = new Intent(this, MainActivity.class);
        openIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent openPi = PendingIntent.getActivity(this, 10, openIntent, piFlags);

        Intent speakIntent = new Intent(this, WakeWordService.class);
        speakIntent.setAction(ACTION_TAP_SPEAK);
        PendingIntent speakPi = PendingIntent.getService(this, 13, speakIntent, piFlags);

        Intent toggleIntent = new Intent(this, WakeWordService.class);
        toggleIntent.setAction(isPaused ? ACTION_RESUME_USER : ACTION_PAUSE_USER);
        PendingIntent togglePi = PendingIntent.getService(this, 12, toggleIntent, piFlags);

        Intent stopIntent = new Intent(this, WakeWordService.class);
        stopIntent.setAction(ACTION_STOP);
        PendingIntent stopPi = PendingIntent.getService(this, 11, stopIntent, piFlags);

        Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        b.setContentTitle(title)
            .setContentText(content)
            .setSmallIcon(R.drawable.ic_stat_adeet)
            .setOngoing(true)
            .setContentIntent(openPi);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.KITKAT_WATCH) {
            b.addAction(0, "Speak", speakPi);
            b.addAction(0, isPaused ? "Resume" : "Pause", togglePi);
            b.addAction(0, "Stop", stopPi);
        }
        return b.build();
    }

    // ----------------------------------------------------------
    // Stage 1: On-Device Local Acoustic VAD & Noise Filtering
    // ----------------------------------------------------------

    private synchronized void ensureVadRunning() {
        if (!running || pausedForStt || pausedByUser || pausedForCall || activeVerifyCycle) return;
        if (WebAppInterface.isGlobalMicSessionActive()) return;
        if (isScreenLocked()) {
            updateNotification("Paused while screen is locked", "Unlock to resume \"Hey Adeet\" mic listener", true);
            emitState("paused_lock", "Screen locked — microphone listener paused automatically.");
            return;
        }
        if (vadLoopActive && vadThread != null && vadThread.isAlive()) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
            checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            stopCleanly("permission_needed", "Microphone permission denied.");
            return;
        }
        vadLoopActive = true;
        vadThread = new Thread(new Runnable() {
            @Override public void run() { runLocalVadLoop(); }
        }, "AdeetWakeVadThread");
        vadThread.start();
    }

    private synchronized void stopVadLoop() {
        vadLoopActive = false;
        releaseAudioRecord();
        Thread t = vadThread;
        if (t != null) {
            try { t.interrupt(); } catch (Exception ignored) {}
            if (Thread.currentThread() != t) {
                try { t.join(220L); } catch (InterruptedException ignored) {}
            }
            vadThread = null;
        }
    }

    private void releaseAudioRecord() {
        if (noiseSuppressor != null) {
            try { noiseSuppressor.release(); } catch (Exception ignored) {}
            noiseSuppressor = null;
        }
        if (autoGainControl != null) {
            try { autoGainControl.release(); } catch (Exception ignored) {}
            autoGainControl = null;
        }
        if (audioRecord != null) {
            try { audioRecord.stop(); } catch (Exception ignored) {}
            try { audioRecord.release(); } catch (Exception ignored) {}
            audioRecord = null;
        }
    }

    private boolean isScreenLocked() {
        try {
            PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
            if (pm != null && !pm.isInteractive()) return true;
            KeyguardManager km = (KeyguardManager) getSystemService(Context.KEYGUARD_SERVICE);
            if (km != null && km.isKeyguardLocked()) return true;
        } catch (Exception ignored) {}
        return false;
    }

    private void runLocalVadLoop() {
        final int sampleRate = 16000;
        final int frameSamples = 512; // 32ms windows
        final int minBuf = Math.max(
            AudioRecord.getMinBufferSize(sampleRate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT),
            frameSamples * 8
        );

        AudioRecord rec = null;
        try {
            rec = new AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                minBuf
            );
            if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
                mainHandler.post(new Runnable() {
                    @Override public void run() { emitState("unavailable", "Microphone busy or unavailable on device."); }
                });
                releaseAudioRecord();
                vadLoopActive = false;
                return;
            }
            audioRecord = rec;
            int sid = rec.getAudioSessionId();
            try {
                if (NoiseSuppressor.isAvailable()) {
                    noiseSuppressor = NoiseSuppressor.create(sid);
                    if (noiseSuppressor != null) noiseSuppressor.setEnabled(true);
                }
                if (AutomaticGainControl.isAvailable()) {
                    autoGainControl = AutomaticGainControl.create(sid);
                    if (autoGainControl != null) autoGainControl.setEnabled(true);
                }
            } catch (Exception ignored) {}

            rec.startRecording();
            short[] buf = new short[frameSamples];
            double emaNoiseFloor = 180.0;
            int speechStreak = 0;
            int zeroReadStreak = 0;

            while (vadLoopActive && running && !pausedForStt && !pausedByUser && !pausedForCall && !activeVerifyCycle) {
                int read = rec.read(buf, 0, frameSamples);
                if (read <= 0) {
                    zeroReadStreak++;
                    if (zeroReadStreak >= 20) {
                        final boolean locked = isScreenLocked();
                        vadLoopActive = false;
                        mainHandler.post(new Runnable() {
                            @Override
                            public void run() {
                                releaseAudioRecord();
                                if (locked) {
                                    updateNotification("Paused while screen is locked", "Android 16 restricts mic while locked — unlock to resume", true);
                                    emitState("paused_lock", "Android restricted background microphone while screen is locked. Unlock device to resume Hey Adeet.");
                                } else {
                                    updateNotification("Mic paused by Android policy", "Tap Resume when mic is free", true);
                                    emitState("paused_os_limit", "Microphone temporarily blocked by another app or Android privacy control.");
                                }
                            }
                        });
                        return;
                    }
                    Thread.sleep(60L);
                    continue;
                }

                // Detect Android sensor/lockscreen zeroed PCM stream cleanly
                long sumSq = 0L;
                int zcr = 0;
                short prev = buf[0];
                for (int i = 0; i < read; i++) {
                    short s = buf[i];
                    sumSq += (long) s * s;
                    if ((prev >= 0 && s < 0) || (prev < 0 && s >= 0)) zcr++;
                    prev = s;
                }
                if (sumSq == 0L) {
                    zeroReadStreak++;
                    if (zeroReadStreak >= 35) {
                        final boolean locked = isScreenLocked();
                        vadLoopActive = false;
                        mainHandler.post(new Runnable() {
                            @Override
                            public void run() {
                                releaseAudioRecord();
                                if (locked) {
                                    updateNotification("Paused while screen is locked", "Android privacy policy blocks mic while locked — unlock to resume", true);
                                    emitState("paused_lock", "Android blocked microphone capture while locked. Listening resumes automatically after unlock.");
                                } else {
                                    emitState("paused_os_limit", "Microphone sensor muted or blocked by OS privacy toggle.");
                                }
                            }
                        });
                        return;
                    }
                    continue;
                }
                zeroReadStreak = 0;

                double rms = Math.sqrt((double) sumSq / read);
                double zcrRate = (double) zcr / read;
                int sens = Math.max(1, Math.min(10, prefs.getInt("wake_sensitivity", 7)));
                int falseOffset = Math.max(0, Math.min(350, prefs.getInt("wake_false_offset", 0)));
                // Higher sensitivity -> lower SNR multiplier & threshold
                double snrMult = 2.9 - ((sens - 1) * 0.16); // 2.9x at sens=1 .. 1.46x at sens=10
                double minSpeechRms = Math.max(220.0, (900.0 - sens * 62.0) + falseOffset);
                double dynThreshold = Math.max(minSpeechRms, emaNoiseFloor * snrMult + 140.0);

                // Human speech ZCR band filters out steady TV sub-bass hum and sharp static spikes
                boolean speechBand = zcrRate >= 0.025 && zcrRate <= 0.42;
                if (rms > dynThreshold && speechBand) {
                    speechStreak++;
                } else {
                    speechStreak = Math.max(0, speechStreak - 1);
                    // Slowly adapt background floor to TV / room / music noise
                    emaNoiseFloor = (emaNoiseFloor * 0.96) + (Math.min(rms, dynThreshold) * 0.04);
                    emaNoiseFloor = Math.max(60.0, Math.min(3200.0, emaNoiseFloor));
                }

                long cooldownMs = Math.max(1500L, prefs.getInt("wake_cooldown_sec", 4) * 1000L);
                if (speechStreak >= 4 && (System.currentTimeMillis() - lastTriggerMs) >= cooldownMs) {
                    // Qualified foreground speech burst detected -> release AudioRecord cleanly & verify wake phrase locally
                    speechStreak = 0;
                    vadLoopActive = false;
                    releaseAudioRecord();
                    mainHandler.post(new Runnable() {
                        @Override public void run() { startLocalPhraseVerify(); }
                    });
                    return;
                }
            }
        } catch (InterruptedException ignored) {
        } catch (Exception e) {
            Log.w(TAG, "Local VAD loop warning", e);
        } finally {
            vadLoopActive = false;
            releaseAudioRecord();
        }
    }

    // ----------------------------------------------------------
    // Stage 2: Focused Local Speech Phrase Verification
    // ----------------------------------------------------------

    private void destroyRecognizer() {
        activeVerifyCycle = false;
        if (recognizer != null) {
            try { recognizer.cancel(); } catch (Exception ignored) {}
            try { recognizer.destroy(); } catch (Exception ignored) {}
            recognizer = null;
        }
    }

    private void startLocalPhraseVerify() {
        if (!running || pausedForStt || pausedByUser || pausedForCall || activeVerifyCycle) {
            ensureVadRunning();
            return;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
            checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            stopCleanly("permission_needed", "Microphone permission revoked.");
            return;
        }
        try {
            destroyRecognizer();
            boolean useOnDevice = Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(getApplicationContext());
            if (useOnDevice) {
                recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(getApplicationContext());
            } else if (SpeechRecognizer.isRecognitionAvailable(getApplicationContext())) {
                recognizer = SpeechRecognizer.createSpeechRecognizer(getApplicationContext());
            } else {
                emitState("unavailable", "Speech recognition unavailable for Hey Adeet verification.");
                return;
            }
            activeVerifyCycle = true;
            recognizer.setRecognitionListener(new RecognitionListener() {
                @Override public void onReadyForSpeech(Bundle params) {}
                @Override public void onBeginningOfSpeech() {}
                @Override public void onRmsChanged(float rmsdB) {}
                @Override public void onBufferReceived(byte[] buffer) {}
                @Override public void onEndOfSpeech() {}

                @Override
                public void onError(int error) {
                    activeVerifyCycle = false;
                    destroyRecognizer();
                    if (!running || pausedForStt || pausedByUser || pausedForCall) return;
                    if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                        stopCleanly("permission_needed", "Microphone permission denied.");
                        return;
                    }
                    if (error == SpeechRecognizer.ERROR_CLIENT || error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY) {
                        consecutiveVerifyFailures++;
                        if (consecutiveVerifyFailures >= 5 && isScreenLocked()) {
                            updateNotification("Wake-word paused while locked", "Android limits recognition from lock screen — tap to resume", true);
                            emitState("paused_lock", "Android blocked phrase verification while locked.");
                            return;
                        }
                    } else {
                        consecutiveVerifyFailures = 0;
                    }
                    long backoff = Math.min(8000L, 450L + (consecutiveVerifyFailures * 1100L));
                    mainHandler.postDelayed(new Runnable() {
                        @Override public void run() { ensureVadRunning(); }
                    }, backoff);
                }

                @Override
                public void onPartialResults(Bundle partialResults) {
                    checkMatches(partialResults);
                }

                @Override
                public void onResults(Bundle results) {
                    activeVerifyCycle = false;
                    consecutiveVerifyFailures = 0;
                    boolean fired = checkMatches(results);
                    destroyRecognizer();
                    if (!fired && running && !pausedForStt && !pausedByUser && !pausedForCall) {
                        mainHandler.postDelayed(new Runnable() {
                            @Override public void run() { ensureVadRunning(); }
                        }, 300L);
                    }
                }

                @Override public void onEvent(int eventType, Bundle params) {}
            });

            Intent recIntent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            recIntent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            recIntent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN");
            recIntent.putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true);
            recIntent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            recIntent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 5);
            recIntent.putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 950L);
            recognizer.startListening(recIntent);
        } catch (Exception e) {
            activeVerifyCycle = false;
            Log.w(TAG, "Local phrase verify warning", e);
            mainHandler.postDelayed(new Runnable() {
                @Override public void run() { ensureVadRunning(); }
            }, 1800L);
        }
    }

    private List<String> getEnabledCustomWakePhrases() {
        List<String> out = new ArrayList<>();
        try {
            String raw = prefs != null ? prefs.getString("custom_wake_words_json", "[]") : "[]";
            JSONArray arr = new JSONArray(raw);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o == null || !o.optBoolean("enabled", true)) continue;
                String p = o.optString("phrase", "").trim();
                if (!p.isEmpty()) out.add(p);
            }
        } catch (Exception ignored) {}
        return out;
    }

    private boolean checkMatches(Bundle bundle) {
        if (bundle == null || !running || pausedForStt || pausedByUser || pausedForCall) return false;
        ArrayList<String> list = bundle.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        if (list == null) return false;
        long cooldownMs = Math.max(1500L, prefs.getInt("wake_cooldown_sec", 4) * 1000L);
        List<String> customPhrases = getEnabledCustomWakePhrases();
        for (String item : list) {
            if (item == null) continue;
            String normalized = item.toLowerCase(Locale.US).replaceAll("[^a-z0-9\\s]", " ").replaceAll("\\s+", " ").trim();
            if ("stop adeet".equals(normalized) || normalized.startsWith("stop adeet ") || "adeet stop".equals(normalized)) {
                Intent emg = new Intent(this, EmergencyStopReceiver.class);
                emg.setAction(EmergencyStopReceiver.ACTION_EMERGENCY_STOP);
                sendBroadcast(emg);
                emitState("interrupted", "Emergency voice command \"Stop Adeet\" executed.");
                return true;
            }
            WakeMatchResult wm = extractWakeMatch(normalized, customPhrases);
            if (wm != null) {
                long now = System.currentTimeMillis();
                if (now - lastTriggerMs < cooldownMs) return true;
                lastTriggerMs = now;
                dispatchWakeTrigger(wm.trailingCommand, wm.matchedPhrase);
                return true;
            }
        }
        return false;
    }

    public static class WakeMatchResult {
        public final String matchedPhrase;
        public final String trailingCommand;
        public WakeMatchResult(String matchedPhrase, String trailingCommand) {
            this.matchedPhrase = matchedPhrase;
            this.trailingCommand = trailingCommand;
        }
    }

    private static final Set<String> GREETING_WORDS = new HashSet<>(Arrays.asList(
        "hey", "hi", "hello", "ok", "okay", "suno", "oye", "aye", "ae", "a", "eh"
    ));

    private static final Set<String> THIRD_PERSON_CONTEXT_WORDS = new HashSet<>(Arrays.asList(
        "about", "told", "tell", "said", "say", "asked", "ask", "named", "called",
        "for", "with", "from", "to", "like", "mention", "mentioned", "than", "of"
    ));

    private static int editDistance(String a, String b) {
        int[][] dp = new int[a.length() + 1][b.length() + 1];
        for (int i = 0; i <= a.length(); i++) dp[i][0] = i;
        for (int j = 0; j <= b.length(); j++) dp[0][j] = j;
        for (int i = 1; i <= a.length(); i++) {
            for (int j = 1; j <= b.length(); j++) {
                int cost = a.charAt(i - 1) == b.charAt(j - 1) ? 0 : 1;
                dp[i][j] = Math.min(dp[i - 1][j - 1] + cost, Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1));
            }
        }
        return dp[a.length()][b.length()];
    }

    private static boolean isContextualMentionFalsePositive(String[] tokens, int phraseStartIdx, int phraseEndIdx) {
        // Check if preceded by third-person reference words ("talking about Adeet", "I told Adeet", "named Adeet")
        if (phraseStartIdx > 0) {
            String prev = tokens[phraseStartIdx - 1];
            if (THIRD_PERSON_CONTEXT_WORDS.contains(prev)) {
                return true;
            }
            // Indirect conversational sentence mention in the middle of a longer narrative without a greeting
            if (phraseStartIdx >= 2 && !GREETING_WORDS.contains(prev) && phraseEndIdx + 1 >= tokens.length) {
                return true;
            }
        }
        if (phraseStartIdx > 1 && "baare".equals(tokens[phraseStartIdx - 2]) && ("mein".equals(tokens[phraseStartIdx - 1]) || "me".equals(tokens[phraseStartIdx - 1]))) {
            return true;
        }
        return false;
    }

    public static String extractTrailingCommand(String normalized) {
        WakeMatchResult r = extractWakeMatch(normalized, null);
        return r != null ? r.trailingCommand : null;
    }

    public static WakeMatchResult extractWakeMatch(String normalized, List<String> customPhrases) {
        if (normalized == null || normalized.trim().isEmpty()) return null;
        String clean = normalized.toLowerCase(Locale.US).replaceAll("[^a-z0-9\\s]", " ").replaceAll("\\s+", " ").trim();
        if (clean.isEmpty()) return null;
        String[] tokens = clean.split(" ");

        // 1. Check user custom wake phrases first (single words, short phrases, custom letters, abbreviations)
        if (customPhrases != null) {
            for (String rawCustom : customPhrases) {
                if (rawCustom == null) continue;
                String cClean = rawCustom.toLowerCase(Locale.US).replaceAll("[^a-z0-9\\s]", " ").replaceAll("\\s+", " ").trim();
                if (cClean.isEmpty()) continue;
                String[] cTokens = cClean.split(" ");
                for (int i = 0; i <= tokens.length - cTokens.length; i++) {
                    boolean match = true;
                    for (int k = 0; k < cTokens.length; k++) {
                        if (!tokens[i + k].equals(cTokens[k])) {
                            match = false;
                            break;
                        }
                    }
                    if (match) {
                        if (isContextualMentionFalsePositive(tokens, i, i + cTokens.length - 1)) continue;
                        StringBuilder sb = new StringBuilder();
                        for (int tail = i + cTokens.length; tail < tokens.length; tail++) {
                            if (sb.length() > 0) sb.append(' ');
                            sb.append(tokens[tail]);
                        }
                        return new WakeMatchResult(rawCustom.trim(), sb.toString());
                    }
                }
            }
        }

        // 2. Built-in permanent Adeet wake word & exact-token ASR variants (Aditya/Aditi explicitly removed)
        String[] triggers = {
            "hey adeet", "ok adeet", "okay adeet", "suno adeet", "hello adeet", "hi adeet",
            "oye adeet", "aye adeet", "hey adit", "hey edit", "hey audit", "hey adith",
            "hey aadeet", "heyadeet"
        };
        for (String trig : triggers) {
            String[] tTok = trig.split(" ");
            for (int i = 0; i <= tokens.length - tTok.length; i++) {
                boolean match = true;
                for (int k = 0; k < tTok.length; k++) {
                    if (!tokens[i + k].equals(tTok[k])) {
                        match = false;
                        break;
                    }
                }
                if (match) {
                    if (isContextualMentionFalsePositive(tokens, i, i + tTok.length - 1)) continue;
                    StringBuilder sb = new StringBuilder();
                    for (int tail = i + tTok.length; tail < tokens.length; tail++) {
                        if (sb.length() > 0) sb.append(' ');
                        sb.append(tokens[tail]);
                    }
                    return new WakeMatchResult("Adeet", sb.toString());
                }
            }
        }

        // 3. Single built-in "adeet" at start or direct address with context check
        for (int i = 0; i < tokens.length; i++) {
            String tok = tokens[i];
            if ("aditya".equals(tok) || "aditi".equals(tok)) continue; // Explicitly unwanted name
            boolean isAdeetWord = "adeet".equals(tok) || "aadeet".equals(tok);
            boolean isGreetingPlusFuzzy = (i > 0 && GREETING_WORDS.contains(tokens[i - 1])
                && tok.length() >= 3 && (editDistance(tok, "adeet") <= 2 || editDistance(tok, "adit") <= 1));
            if (isAdeetWord || isGreetingPlusFuzzy) {
                int startIdx = isGreetingPlusFuzzy ? (i - 1) : i;
                if (isContextualMentionFalsePositive(tokens, startIdx, i)) continue;
                // Require standalone "adeet" without greeting to either start the phrase or carry a trailing command
                if (!isGreetingPlusFuzzy && startIdx > 0 && i == tokens.length - 1) continue;
                StringBuilder sb = new StringBuilder();
                for (int k = i + 1; k < tokens.length; k++) {
                    if (sb.length() > 0) sb.append(' ');
                    sb.append(tokens[k]);
                }
                return new WakeMatchResult("Adeet", sb.toString());
            }
        }
        return null;
    }

    private void dispatchWakeTrigger(String trailingCommand, String matchedPhrase) {
        pausedForStt = true;
        stopVadLoop();
        destroyRecognizer();

        Intent b = new Intent(BROADCAST_TRIGGERED);
        b.setPackage(getPackageName());
        b.putExtra("command", trailingCommand != null ? trailingCommand : "");
        b.putExtra("wake_phrase", matchedPhrase != null ? matchedPhrase : "Adeet");
        sendBroadcast(b);

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && Settings.canDrawOverlays(this)) {
            try {
                Intent ov = new Intent(this, FloatingOverlayService.class);
                ov.setAction(FloatingOverlayService.ACTION_SHOW);
                ov.putExtra("state", "Listening");
                ov.putExtra("text", (trailingCommand != null && !trailingCommand.isEmpty()) ? trailingCommand : "Listening for your command...");
                startService(ov);
            } catch (Exception ignored) {}
        }

        try {
            Intent launch = new Intent(this, MainActivity.class);
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
            launch.putExtra("wake_word_triggered", true);
            launch.putExtra("wake_command", trailingCommand != null ? trailingCommand : "");
            launch.putExtra("wake_phrase", matchedPhrase != null ? matchedPhrase : "Adeet");
            startActivity(launch);
        } catch (Exception e) {
            Log.w(TAG, "Background activity launch notice (Android 14+)", e);
        }

        mainHandler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (running && pausedForStt && !pausedByUser && !pausedForCall && !WebAppInterface.isGlobalMicSessionActive()) {
                    pausedForStt = false;
                    ensureVadRunning();
                }
            }
        }, 12000L);
    }

    private void emitState(String state, String message) {
        Intent i = new Intent(BROADCAST_STATE);
        i.setPackage(getPackageName());
        i.putExtra("state", state);
        i.putExtra("message", message);
        sendBroadcast(i);
    }
}
