package com.adeet.ai;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.telecom.TelecomManager;
import android.telephony.TelephonyManager;
import android.util.Log;
import org.json.JSONObject;

/**
 * Owner-controlled incoming call approval, 30s owner-instruction wait timer,
 * and post-call summary coordinator.
 * Rules enforced:
 * - Never auto-answers any call. Phone rings untouched unless owner explicitly taps Approve.
 * - Mandatory AI self-identification: "Hello, I'm Adeet, the AI assistant."
 * - 30-second no-instruction flow: prompts owner privately ("What should I say to the caller?"),
 *   tells caller "Please wait a moment while I check.", and after 30s says
 *   "They are unavailable right now. They'll call you back."
 * - Stops speaking immediately when call disconnects.
 */
public class CallAssistantService extends Service {
    private static final String TAG = "AdeetCallAssist";
    public static final String CHANNEL_ID = "adeet_call_assistant_channel";
    public static final int NOTIF_INCOMING_ID = 7710;
    public static final int NOTIF_POSTCALL_ID = 7711;
    public static final int NOTIF_RECORDING_ID = 7712;
    public static final int NOTIF_OWNER_WAIT_ID = 7713;

    public static final String ACTION_PHONE_RINGING = "com.adeet.ai.CALL_RINGING";
    public static final String ACTION_PHONE_OFFHOOK = "com.adeet.ai.CALL_OFFHOOK";
    public static final String ACTION_PHONE_IDLE = "com.adeet.ai.CALL_IDLE";
    public static final String ACTION_APPROVE_ANSWER = "com.adeet.ai.CALL_APPROVE_ANSWER";
    public static final String ACTION_IGNORE_RINGING = "com.adeet.ai.CALL_IGNORE_RINGING";
    public static final String ACTION_DECLINE_CALL = "com.adeet.ai.CALL_DECLINE_CALL";
    public static final String ACTION_SHOW_REC_ACTIVE = "com.adeet.ai.CALL_SHOW_REC_ACTIVE";
    public static final String ACTION_NOTIFY_POST_CALL = "com.adeet.ai.CALL_NOTIFY_POST_CALL";
    public static final String ACTION_START_OWNER_WAIT = "com.adeet.ai.CALL_START_OWNER_WAIT";
    public static final String ACTION_OWNER_INSTRUCTION = "com.adeet.ai.CALL_OWNER_INSTRUCTION";
    public static final String ACTION_OWNER_REPLY_NOTIF = "com.adeet.ai.CALL_OWNER_REPLY";
    public static final String ACTION_OWNER_AVAILABLE = "com.adeet.ai.CALL_OWNER_AVAILABLE";
    public static final String ACTION_NOTIFY_OWNER_PRIVATE = "com.adeet.ai.CALL_NOTIFY_OWNER_PRIVATE";
    public static final String BROADCAST_CALL_UI = "com.adeet.ai.CALL_UI_EVENT";
    public static final String BROADCAST_FORCE_STOP_TTS = "com.adeet.ai.FORCE_STOP_TTS";

    public static final String KEY_PRIVATE_REPLY = "adeet_owner_reply";
    public static final String MANDATORY_AI_CALL_INTRO = "Hello, I'm Adeet, the AI assistant. How can I help you?";
    public static final String CALLER_WAIT_PHRASE = "Please wait a moment while I check.";
    public static final String CALLER_TIMEOUT_PHRASE = "They are unavailable right now. They'll call you back.";

    private SharedPreferences prefs;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Runnable ownerWaitTimeoutTask;
    private Runnable verifyOffhookTask;
    private String activeCaller = "Incoming Call";
    private String activeNumber = "";
    private String activeSource = "SIM Call";
    private boolean activeIsVoip = false;
    private volatile boolean callCurrentlyActive = false;
    private volatile boolean waitingForOwner = false;
    private long lastRingingAtMs = 0L;
    private String lastRingingSig = "";

    @Override
    public void onCreate() {
        super.onCreate();
        prefs = getSharedPreferences("adeet_ai_prefs", Context.MODE_PRIVATE);
        ensureChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) return START_NOT_STICKY;
        String action = intent.getAction();
        boolean launchedAsFgs = intent.getBooleanExtra("is_fgs", false);

        String caller = intent.getStringExtra("caller");
        String number = intent.getStringExtra("caller_number");
        String source = intent.getStringExtra("call_source");
        boolean isVoip = intent.getBooleanExtra("is_voip", false);
        if (caller == null || caller.trim().isEmpty()) {
            caller = (number != null && !number.trim().isEmpty()) ? number.trim() : activeCaller;
        }
        if (caller == null || caller.trim().isEmpty()) caller = "Incoming Call";
        if (number == null) number = "";
        if (source == null || source.trim().isEmpty()) source = isVoip ? "WhatsApp Call" : "SIM Call";

        if (launchedAsFgs) {
            promoteToShortForeground(NOTIF_INCOMING_ID, buildIncomingNotification(caller, number, source, isVoip));
        }

        if (ACTION_PHONE_RINGING.equals(action)) {
            boolean enabled = prefs.getBoolean("call_convo_enabled", false) || prefs.getBoolean("call_recording_pref", false);
            if (!enabled) {
                if (launchedAsFgs) stopForegroundSafely();
                return START_NOT_STICKY;
            }
            long nowMs = System.currentTimeMillis();
            String sig = caller + "|" + number + "|" + source + "|" + isVoip;
            if (sig.equals(lastRingingSig) && (nowMs - lastRingingAtMs) < 2500L) {
                if (launchedAsFgs) stopForegroundSafely();
                return START_NOT_STICKY;
            }
            lastRingingAtMs = nowMs;
            lastRingingSig = sig;
            activeCaller = caller;
            activeNumber = number;
            activeSource = source;
            activeIsVoip = isVoip;
            callCurrentlyActive = true;

            Notification incomingNotif = buildIncomingNotification(caller, number, source, isVoip);
            if (launchedAsFgs) {
                promoteToShortForeground(NOTIF_INCOMING_ID, incomingNotif);
            } else {
                postNotif(NOTIF_INCOMING_ID, incomingNotif);
            }
            showIncomingOverlay(caller, number, source, isVoip);
            emitCallUiEvent("ringing", caller, number, source, isVoip, false,
                "Incoming " + source + " detected (" + caller + "). Waiting for explicit owner approval.");
            return START_NOT_STICKY;
        }

        if (ACTION_IGNORE_RINGING.equals(action)) {
            cancelTimers();
            cancelNotif(NOTIF_INCOMING_ID);
            stopForegroundSafely();
            hideOverlay();
            emitCallUiEvent("ignored", activeCaller, activeNumber, activeSource, activeIsVoip, false,
                "Owner declined AI answering — call left untouched.");
            return START_NOT_STICKY;
        }

        if (ACTION_DECLINE_CALL.equals(action)) {
            cancelTimers();
            cancelNotif(NOTIF_INCOMING_ID);
            stopForegroundSafely();
            hideOverlay();
            boolean rejected = !activeIsVoip && tryEndOrRejectCall();
            emitCallUiEvent("declined", activeCaller, activeNumber, activeSource, activeIsVoip, rejected,
                rejected ? "Call declined with owner approval." : "AI answering dismissed.");
            return START_NOT_STICKY;
        }

        if (ACTION_APPROVE_ANSWER.equals(action)) {
            cancelNotif(NOTIF_INCOMING_ID);
            stopForegroundSafely();
            hideOverlay();
            activeCaller = caller;
            if (!number.isEmpty()) activeNumber = number;
            if (!source.isEmpty()) activeSource = source;
            activeIsVoip = isVoip;
            callCurrentlyActive = true;

            if (activeIsVoip) {
                emitCallUiEvent("voip_handoff", activeCaller, activeNumber, activeSource, true, false,
                    activeSource + " calls cannot be answered programmatically by third-party Android apps. Tap Answer in " + activeSource + ", then speak/use Adeet Full-Screen Call Assistant.");
                launchCallUiActivity("voip_handoff", activeCaller, activeNumber, activeSource, true);
                return START_NOT_STICKY;
            }

            final boolean acceptDispatched = tryOwnerApprovedAnswer();
            if (acceptDispatched) {
                emitCallUiEvent("approved_answering", activeCaller, activeNumber, activeSource, false, true,
                    "Owner approved answer — connecting call via Telecom...");
                verifyOffhookTask = new Runnable() {
                    @Override
                    public void run() {
                        boolean connected = isTelephonyOffhook();
                        emitCallUiEvent("approved_answer", activeCaller, activeNumber, activeSource, false, connected,
                            connected
                                ? "Call connected with owner approval. Mandatory intro ready: \"" + MANDATORY_AI_CALL_INTRO + "\"."
                                : "Telecom answer requested; if carrier/screen kept ringing, tap Answer on screen. Full-Screen Assistant is ready.");
                    }
                };
                handler.postDelayed(verifyOffhookTask, 850L);
            } else {
                emitCallUiEvent("approved_answer", activeCaller, activeNumber, activeSource, false, false,
                    "Missing Answer Phone Calls permission or Android blocked Telecom accept. Please grant Call Permissions or answer in Phone app; Full-Screen Assistant is ready.");
            }
            launchCallUiActivity("approved_answer", activeCaller, activeNumber, activeSource, false);
            return START_NOT_STICKY;
        }

        if (ACTION_PHONE_OFFHOOK.equals(action)) {
            cancelNotif(NOTIF_INCOMING_ID);
            stopForegroundSafely();
            hideOverlay();
            callCurrentlyActive = true;
            if (!caller.equals("Incoming Call")) activeCaller = caller;
            if (!number.isEmpty()) activeNumber = number;
            boolean enabled = prefs.getBoolean("call_convo_enabled", false) || prefs.getBoolean("call_recording_pref", false);
            if (enabled) {
                emitCallUiEvent("offhook", activeCaller, activeNumber, activeSource, activeIsVoip, true,
                    "Call active. Adeet stays in standby/consent mode unless owner instructs or starts Call Assistant.");
            }
            return START_NOT_STICKY;
        }

        if (ACTION_START_OWNER_WAIT.equals(action)) {
            if (!callCurrentlyActive && !isTelephonyOffhook()) {
                return START_NOT_STICKY;
            }
            startOwnerWait30s(activeCaller);
            return START_NOT_STICKY;
        }

        if (ACTION_OWNER_INSTRUCTION.equals(action) || ACTION_OWNER_REPLY_NOTIF.equals(action)) {
            String instr = intent.getStringExtra("instruction");
            if ((instr == null || instr.trim().isEmpty()) && Build.VERSION.SDK_INT >= Build.VERSION_CODES.KITKAT_WATCH) {
                android.os.Bundle remoteResults = RemoteInput.getResultsFromIntent(intent);
                if (remoteResults != null) {
                    CharSequence cs = remoteResults.getCharSequence(KEY_PRIVATE_REPLY);
                    if (cs != null) instr = cs.toString();
                }
            }
            cancelOwnerWait();
            cancelNotif(NOTIF_OWNER_WAIT_ID);
            hideOverlay();
            if (instr != null && !instr.trim().isEmpty()) {
                String clean = instr.trim();
                String low = clean.toLowerCase(java.util.Locale.US);
                if (low.contains("available") || low.contains("transfer") || low.contains("connect me") || low.contains("i will talk") || low.contains("i'll talk") || low.equals("yes") || low.equals("haan")) {
                    emitCallUiEvent("owner_transfer_prompt", activeCaller, activeNumber, activeSource, activeIsVoip, true, clean);
                } else {
                    emitCallUiEvent("owner_instruction", activeCaller, activeNumber, activeSource, activeIsVoip, true, clean);
                }
            }
            return START_NOT_STICKY;
        }

        if (ACTION_OWNER_AVAILABLE.equals(action)) {
            cancelOwnerWait();
            cancelNotif(NOTIF_OWNER_WAIT_ID);
            hideOverlay();
            emitCallUiEvent("owner_transfer_prompt", activeCaller, activeNumber, activeSource, activeIsVoip, true,
                "Owner indicated availability. Confirm transfer to you?");
            launchCallUiActivity("owner_transfer_prompt", activeCaller, activeNumber, activeSource, activeIsVoip);
            return START_NOT_STICKY;
        }

        if (ACTION_NOTIFY_OWNER_PRIVATE.equals(action)) {
            String pTitle = intent.getStringExtra("title");
            String pMsg = intent.getStringExtra("message");
            showPrivateOwnerInfoNotification(
                pTitle != null ? pTitle : ("Adeet Private Alert · " + activeCaller),
                pMsg != null ? pMsg : "Owner attention requested on active call."
            );
            return START_NOT_STICKY;
        }

        if (ACTION_PHONE_IDLE.equals(action)) {
            callCurrentlyActive = false;
            cancelTimers();
            cancelNotif(NOTIF_INCOMING_ID);
            cancelNotif(NOTIF_RECORDING_ID);
            cancelNotif(NOTIF_OWNER_WAIT_ID);
            stopForegroundSafely();
            hideOverlay();
            restoreCallSpeakerAudio();
            try {
                Intent st = new Intent(BROADCAST_FORCE_STOP_TTS);
                st.setPackage(getPackageName());
                sendBroadcast(st);
            } catch (Exception ignored) {}
            emitCallUiEvent("ended", activeCaller, activeNumber, activeSource, activeIsVoip, false,
                "Call disconnected. Adeet stopped call audio immediately.");
            activeCaller = "Incoming Call";
            activeNumber = "";
            activeIsVoip = false;
            return START_NOT_STICKY;
        }

        if (ACTION_SHOW_REC_ACTIVE.equals(action)) {
            boolean show = intent.getBooleanExtra("active", false);
            if (show) {
                showRecordingActiveNotification(caller);
            } else {
                cancelNotif(NOTIF_RECORDING_ID);
            }
            return START_NOT_STICKY;
        }

        if (ACTION_NOTIFY_POST_CALL.equals(action)) {
            String summaryLine = intent.getStringExtra("summary");
            showPostCallNotification(caller, summaryLine != null ? summaryLine : "Tap to view call summary & local recording.");
            return START_NOT_STICKY;
        }

        if (launchedAsFgs) stopForegroundSafely();
        return START_NOT_STICKY;
    }

    private void startOwnerWait30s(final String caller) {
        cancelOwnerWait();
        waitingForOwner = true;
        showOwnerWaitNotification(caller);
        showOwnerWaitOverlay(caller);
        emitCallUiEvent("owner_wait_start", caller, activeNumber, activeSource, activeIsVoip, true, CALLER_WAIT_PHRASE);

        ownerWaitTimeoutTask = new Runnable() {
            @Override
            public void run() {
                if (!waitingForOwner || !callCurrentlyActive) return;
                waitingForOwner = false;
                cancelNotif(NOTIF_OWNER_WAIT_ID);
                hideOverlay();
                emitCallUiEvent("owner_wait_timeout", caller, activeNumber, activeSource, activeIsVoip, false, CALLER_TIMEOUT_PHRASE);
            }
        };
        handler.postDelayed(ownerWaitTimeoutTask, 30000L);
    }

    private void cancelOwnerWait() {
        waitingForOwner = false;
        if (ownerWaitTimeoutTask != null) {
            handler.removeCallbacks(ownerWaitTimeoutTask);
            ownerWaitTimeoutTask = null;
        }
    }

    private void cancelTimers() {
        cancelOwnerWait();
        if (verifyOffhookTask != null) {
            handler.removeCallbacks(verifyOffhookTask);
            verifyOffhookTask = null;
        }
    }

    private boolean isTelephonyOffhook() {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
                checkSelfPermission(android.Manifest.permission.READ_PHONE_STATE) != PackageManager.PERMISSION_GRANTED) {
                return callCurrentlyActive;
            }
            TelephonyManager tm = (TelephonyManager) getSystemService(Context.TELEPHONY_SERVICE);
            if (tm != null) {
                return tm.getCallState() == TelephonyManager.CALL_STATE_OFFHOOK;
            }
        } catch (Exception ignored) {}
        return false;
    }

    private boolean tryOwnerApprovedAnswer() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return false;
        if (checkSelfPermission(android.Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED) {
            return false;
        }
        try {
            TelecomManager tm = (TelecomManager) getSystemService(Context.TELECOM_SERVICE);
            if (tm != null) {
                tm.acceptRingingCall();
                return true;
            }
        } catch (Exception e) {
            Log.w(TAG, "acceptRingingCall failed on device", e);
        }
        return false;
    }

    @SuppressWarnings("deprecation")
    private boolean tryEndOrRejectCall() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return false;
        if (checkSelfPermission(android.Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED) {
            return false;
        }
        try {
            TelecomManager tm = (TelecomManager) getSystemService(Context.TELECOM_SERVICE);
            if (tm != null) {
                return tm.endCall();
            }
        } catch (Exception e) {
            Log.w(TAG, "endCall failed on device", e);
        }
        return false;
    }

    private void restoreCallSpeakerAudio() {
        try {
            AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
            if (am != null && prefs.getBoolean("call_speaker_temp_on", false)) {
                if (Build.VERSION.SDK_INT >= 31) {
                    try { am.clearCommunicationDevice(); } catch (Exception ignored) {}
                }
                am.setSpeakerphoneOn(false);
                prefs.edit().putBoolean("call_speaker_temp_on", false).apply();
            }
            if (am != null && am.isMicrophoneMute()) {
                try { am.setMicrophoneMute(false); } catch (Exception ignored) {}
            }
        } catch (Exception ignored) {}
    }

    private void promoteToShortForeground(int notifId, Notification n) {
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(notifId, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SHORT_SERVICE);
            } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForeground(notifId, n);
            }
        } catch (Exception e) {
            Log.w(TAG, "startForeground shortService fallback failed", e);
            postNotif(notifId, n);
        }
    }

    private void stopForegroundSafely() {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(STOP_FOREGROUND_DETACH);
            } else {
                stopForeground(false);
            }
        } catch (Exception ignored) {}
    }

    private void showIncomingOverlay(String caller, String number, String source, boolean isVoip) {
        try {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(this)) {
                Intent ov = new Intent(this, FloatingOverlayService.class);
                ov.setAction(FloatingOverlayService.ACTION_INCOMING_CALL);
                ov.putExtra("caller", caller);
                ov.putExtra("caller_number", number);
                ov.putExtra("call_source", source);
                ov.putExtra("is_voip", isVoip);
                startService(ov);
            }
        } catch (Exception e) {
            Log.w(TAG, "Floating incoming overlay unavailable", e);
        }
    }

    private void showOwnerWaitOverlay(String caller) {
        try {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(this)) {
                Intent ov = new Intent(this, FloatingOverlayService.class);
                ov.setAction(FloatingOverlayService.ACTION_OWNER_WAIT_PROMPT);
                ov.putExtra("caller", caller);
                ov.putExtra("text", "What should I say to the caller?");
                startService(ov);
            }
        } catch (Exception ignored) {}
    }

    private void hideOverlay() {
        try {
            Intent ov = new Intent(this, FloatingOverlayService.class);
            ov.setAction(FloatingOverlayService.ACTION_HIDE);
            startService(ov);
        } catch (Exception ignored) {}
    }

    private void launchCallUiActivity(String state, String caller, String number, String source, boolean isVoip) {
        try {
            Intent i = new Intent(this, MainActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            i.putExtra("call_assistant_state", state);
            i.putExtra("call_assistant_caller", caller);
            i.putExtra("call_assistant_number", number);
            i.putExtra("call_assistant_source", source);
            i.putExtra("call_assistant_voip", isVoip);
            startActivity(i);
        } catch (Exception ignored) {}
    }

    private void ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID,
                    "Adeet Call Assistant & Recordings",
                    NotificationManager.IMPORTANCE_HIGH
                );
                ch.setDescription("Owner approval prompts, private caller instructions, consented recording indicators, and post-call summaries.");
                nm.createNotificationChannel(ch);
            }
        }
    }

    private int piFlags() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
            ? PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            : PendingIntent.FLAG_UPDATE_CURRENT;
    }

    private Notification buildIncomingNotification(String caller, String number, String source, boolean isVoip) {
        Intent fullI = new Intent(this, MainActivity.class);
        fullI.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        fullI.putExtra("call_assistant_state", "ringing");
        fullI.putExtra("call_assistant_caller", caller);
        fullI.putExtra("call_assistant_number", number);
        fullI.putExtra("call_assistant_source", source);
        fullI.putExtra("call_assistant_voip", isVoip);
        PendingIntent fullPi = PendingIntent.getActivity(this, 20, fullI, piFlags());

        Intent approveI = new Intent(this, CallAssistantService.class);
        approveI.setAction(ACTION_APPROVE_ANSWER);
        approveI.putExtra("caller", caller);
        approveI.putExtra("caller_number", number);
        approveI.putExtra("call_source", source);
        approveI.putExtra("is_voip", isVoip);
        PendingIntent approvePi = PendingIntent.getService(this, 21, approveI, piFlags());

        Intent ignoreI = new Intent(this, CallAssistantService.class);
        ignoreI.setAction(ACTION_IGNORE_RINGING);
        PendingIntent ignorePi = PendingIntent.getService(this, 22, ignoreI, piFlags());

        Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        String subtitle = (!number.isEmpty() && !number.equals(caller)) ? (caller + " (" + number + ")") : caller;
        b.setContentTitle("Incoming " + source + " — Should I talk?")
            .setContentText(subtitle + (isVoip ? " · Tap Open for WhatsApp handoff" : " · Will NOT answer without Approve"))
            .setSmallIcon(R.drawable.ic_stat_adeet)
            .setOngoing(true)
            .setAutoCancel(true)
            .setContentIntent(fullPi)
            .setFullScreenIntent(fullPi, true);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            b.setCategory(Notification.CATEGORY_CALL);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.KITKAT_WATCH) {
            b.addAction(0, isVoip ? "Open Assistant" : "Approve", approvePi);
            b.addAction(0, "Decline", ignorePi);
            b.addAction(0, "Full Screen", fullPi);
        }
        return b.build();
    }

    private void showOwnerWaitNotification(String caller) {
        try {
            Intent openI = new Intent(this, MainActivity.class);
            openI.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            openI.putExtra("call_assistant_state", "owner_wait_start");
            openI.putExtra("call_assistant_caller", caller);
            PendingIntent openPi = PendingIntent.getActivity(this, 25, openI, piFlags());

            Intent busyI = new Intent(this, CallAssistantService.class);
            busyI.setAction(ACTION_OWNER_INSTRUCTION);
            busyI.putExtra("instruction", "I'm busy right now, I'll call you back soon.");
            PendingIntent busyPi = PendingIntent.getService(this, 26, busyI, piFlags());

            Intent availI = new Intent(this, CallAssistantService.class);
            availI.setAction(ACTION_OWNER_AVAILABLE);
            PendingIntent availPi = PendingIntent.getService(this, 27, availI, piFlags());

            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
            b.setContentTitle("What should I say to the caller? (" + caller + ")")
                .setContentText("Owner private alert · 30s timeout active. Reply here, tap Available, or Busy.")
                .setSmallIcon(R.drawable.ic_stat_adeet)
                .setAutoCancel(true)
                .setContentIntent(openPi);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                RemoteInput ri = new RemoteInput.Builder(KEY_PRIVATE_REPLY)
                    .setLabel("Private reply for Adeet...")
                    .build();
                Intent replyI = new Intent(this, CallAssistantService.class);
                replyI.setAction(ACTION_OWNER_REPLY_NOTIF);
                int rFlags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                    ? (PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE)
                    : PendingIntent.FLAG_UPDATE_CURRENT;
                PendingIntent replyPi = PendingIntent.getService(this, 28, replyI, rFlags);
                Notification.Action replyAct = new Notification.Action.Builder(0, "Reply", replyPi)
                    .addRemoteInput(ri)
                    .build();
                b.addAction(replyAct);
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.KITKAT_WATCH) {
                b.addAction(0, "Available", availPi);
                b.addAction(0, "I'm Busy", busyPi);
            }
            postNotif(NOTIF_OWNER_WAIT_ID, b.build());
        } catch (Exception ignored) {}
    }

    private void showPrivateOwnerInfoNotification(String title, String message) {
        try {
            Intent openI = new Intent(this, MainActivity.class);
            openI.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            openI.putExtra("call_assistant_state", "offhook");
            openI.putExtra("call_assistant_caller", activeCaller);
            PendingIntent openPi = PendingIntent.getActivity(this, 29, openI, piFlags());

            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
            b.setContentTitle(title)
                .setContentText(message)
                .setStyle(new Notification.BigTextStyle().bigText(message))
                .setSmallIcon(R.drawable.ic_stat_adeet)
                .setAutoCancel(true)
                .setContentIntent(openPi);
            postNotif(NOTIF_OWNER_WAIT_ID, b.build());
        } catch (Exception ignored) {}
    }

    private void showRecordingActiveNotification(String caller) {
        Intent openI = new Intent(this, MainActivity.class);
        openI.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent openPi = PendingIntent.getActivity(this, 23, openI, piFlags());

        Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        b.setContentTitle("Call Recording Active (Consent Given)")
            .setContentText("Stored locally on device only for 7 days · " + caller)
            .setSmallIcon(R.drawable.ic_stat_adeet)
            .setOngoing(true)
            .setContentIntent(openPi);
        postNotif(NOTIF_RECORDING_ID, b.build());
    }

    private void showPostCallNotification(String caller, String summaryLine) {
        Intent openI = new Intent(this, MainActivity.class);
        openI.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        openI.putExtra("open_call_recordings", true);
        PendingIntent openPi = PendingIntent.getActivity(this, 24, openI, piFlags());

        Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        b.setContentTitle("Call Summary & Recording Ready: " + caller)
            .setContentText(summaryLine)
            .setSmallIcon(R.drawable.ic_stat_adeet)
            .setAutoCancel(true)
            .setContentIntent(openPi);
        postNotif(NOTIF_POSTCALL_ID, b.build());
    }

    private void postNotif(int id, Notification n) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null && n != null) nm.notify(id, n);
        } catch (Exception ignored) {}
    }

    private void cancelNotif(int id) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.cancel(id);
        } catch (Exception ignored) {}
    }

    private void emitCallUiEvent(String type, String caller, String number, String source, boolean isVoip, boolean flag, String msg) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", type);
            o.put("caller", caller != null ? caller : "Incoming Call");
            o.put("number", number != null ? number : "");
            o.put("sourceApp", source != null ? source : "SIM Call");
            o.put("isVoip", isVoip);
            o.put("flag", flag);
            o.put("message", msg != null ? msg : "");
            Intent i = new Intent(BROADCAST_CALL_UI);
            i.setPackage(getPackageName());
            i.putExtra("payload", o.toString());
            sendBroadcast(i);
        } catch (Exception ignored) {}
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        cancelTimers();
        super.onDestroy();
    }
}
