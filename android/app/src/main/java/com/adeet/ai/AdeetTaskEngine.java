package com.adeet.ai;

import android.app.KeyguardManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Single-active-task + queued Android Task Execution Engine.
 * Strictly isolated per owner_key in AdeetLocalDatabase.
 * - Hybrid execution: routine steps auto-run; sensitive steps wait for task-owner confirmation.
 * - Offline resilience: online tasks pause honestly when offline and resume on reconnect
 *   unless emergency-stopped (emergency stop never auto-resumes).
 * - Notifications strictly limited to Started, Approval Required, Error, Completed (+ Emergency Stop button).
 */
public class AdeetTaskEngine {

    private static final String CHANNEL_ID = "adeet_task_events_v1";
    private static final int TASK_NOTIF_ID = 4401;
    private static volatile AdeetTaskEngine instance;

    private final Context context;
    private final AdeetLocalDatabase db;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final Deque<JSONObject> queue = new ArrayDeque<>();
    private final Set<String> executedStepIdempotency = new HashSet<>();

    private volatile JSONObject activeTask = null;
    private volatile boolean emergencyStopActive = false;
    private volatile TaskStepDelegate stepDelegate = null;

    public interface TaskStepDelegate {
        JSONObject executeStep(String ownerKey, JSONObject stepObj) throws Exception;
    }

    public static synchronized AdeetTaskEngine getInstance(Context ctx) {
        if (instance == null) {
            instance = new AdeetTaskEngine(ctx.getApplicationContext());
        }
        return instance;
    }

    private AdeetTaskEngine(Context context) {
        this.context = context;
        this.db = new AdeetLocalDatabase(context);
        ensureChannel();
        registerConnectivityCallback();
    }

    public void setStepDelegate(TaskStepDelegate delegate) {
        this.stepDelegate = delegate;
    }

    private void ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "Adeet Assistant Tasks", NotificationManager.IMPORTANCE_DEFAULT);
            NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private void registerConnectivityCallback() {
        try {
            ConnectivityManager cm = (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return;
            NetworkRequest req = new NetworkRequest.Builder()
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build();
            cm.registerNetworkCallback(req, new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    mainHandler.post(new Runnable() {
                        @Override
                        public void run() {
                            resumePausedOfflineIfAllowed();
                        }
                    });
                }
            });
        } catch (Exception ignored) {}
    }

    public boolean isOnline() {
        try {
            ConnectivityManager cm = (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            Network active = cm.getActiveNetwork();
            if (active == null) return false;
            NetworkCapabilities nc = cm.getNetworkCapabilities(active);
            return nc != null && nc.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);
        } catch (Exception ignored) {
            return false;
        }
    }

    private boolean isPhoneLocked() {
        try {
            KeyguardManager km = (KeyguardManager) context.getSystemService(Context.KEYGUARD_SERVICE);
            return km != null && km.isKeyguardLocked();
        } catch (Exception ignored) {
            return false;
        }
    }

    public synchronized String enqueueTask(String ownerKey, String title, JSONArray steps, boolean requiresOnline) {
        String cleanOwner = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (cleanOwner.isEmpty()) return "{\"status\":\"error\",\"message\":\"Authenticated account required.\"}";
        emergencyStopActive = false;
        AdeetAccessibilityService.resetEmergencyStop();

        String taskId = "tsk_" + System.currentTimeMillis();
        JSONObject task = new JSONObject();
        try {
            task.put("id", taskId);
            task.put("owner_key", cleanOwner);
            task.put("title", title != null ? title : "Assistant Task");
            task.put("steps", steps != null ? steps : new JSONArray());
            task.put("state", "queued");
            task.put("current_step", 0);
            task.put("requires_online", requiresOnline);
            task.put("confirmed_steps", new JSONObject());
            persistTask(task, "", "", false, "", "");
            queue.addLast(task);
            pumpNextIfIdle();
            JSONObject res = new JSONObject();
            res.put("status", "success");
            res.put("task_id", taskId);
            res.put("state", activeTask == task ? "running" : "queued");
            return res.toString();
        } catch (Exception e) {
            return "{\"status\":\"error\",\"message\":\"Failed to queue task\"}";
        }
    }

    public synchronized String cancelUserTask(String ownerKey, String taskId) {
        String cleanOwner = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (cleanOwner.isEmpty()) return "{\"status\":\"error\",\"message\":\"Forbidden\"}";
        if (activeTask != null && taskId.equals(activeTask.optString("id"))) {
            if (!cleanOwner.equals(activeTask.optString("owner_key"))) {
                return "{\"status\":\"error\",\"message\":\"Cannot cancel another user's task.\"}";
            }
            try {
                activeTask.put("state", "cancelled");
                persistTask(activeTask, "", "Cancelled", false, "", "Task cancelled by owner.");
            } catch (Exception ignored) {}
            activeTask = null;
            pumpNextIfIdle();
            return "{\"status\":\"success\",\"message\":\"Active task cancelled.\"}";
        }
        for (JSONObject qTask : queue) {
            if (taskId.equals(qTask.optString("id"))) {
                if (!cleanOwner.equals(qTask.optString("owner_key"))) {
                    return "{\"status\":\"error\",\"message\":\"Cannot cancel another user's task.\"}";
                }
                queue.remove(qTask);
                try {
                    qTask.put("state", "cancelled");
                    persistTask(qTask, "", "Cancelled", false, "", "Queued task cancelled.");
                } catch (Exception ignored) {}
                return "{\"status\":\"success\",\"message\":\"Queued task cancelled.\"}";
            }
        }
        return "{\"status\":\"error\",\"message\":\"Task not found or already completed.\"}";
    }

    public synchronized String confirmPendingStep(String ownerKey, String taskId, int stepIndex, boolean approved) {
        String cleanOwner = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (activeTask == null || !taskId.equals(activeTask.optString("id"))) {
            return "{\"status\":\"error\",\"message\":\"No awaiting task matching ID.\"}";
        }
        if (!cleanOwner.equals(activeTask.optString("owner_key"))) {
            return "{\"status\":\"error\",\"message\":\"Forbidden: Only the task owner account may confirm sensitive actions.\"}";
        }
        try {
            if (!approved) {
                activeTask.put("state", "cancelled");
                persistTask(activeTask, "", "", false, "User declined sensitive action.", "Stopped before sensitive step.");
                activeTask = null;
                pumpNextIfIdle();
                return "{\"status\":\"cancelled\",\"message\":\"Action declined and task stopped.\"}";
            }
            JSONObject confirmed = activeTask.optJSONObject("confirmed_steps");
            if (confirmed == null) confirmed = new JSONObject();
            confirmed.put(String.valueOf(stepIndex), true);
            activeTask.put("confirmed_steps", confirmed);
            activeTask.put("state", "running");
            persistTask(activeTask, "", "Approved", false, "", "");
            runActiveTaskStepLoop(activeTask);
            return "{\"status\":\"success\",\"message\":\"Step approved; resuming task.\"}";
        } catch (Exception e) {
            return "{\"status\":\"error\",\"message\":\"Confirmation error.\"}";
        }
    }

    public synchronized void emergencyStopAll() {
        emergencyStopActive = true;
        AdeetAccessibilityService.triggerEmergencyStop();
        if (activeTask != null) {
            try {
                activeTask.put("state", "interrupted");
                persistTask(activeTask, "", "Emergency Stopped", false, "Stopped by Emergency Stop.", "Interrupted by user; will not auto-resume.");
                sendTaskEventNotification("Error", activeTask.optString("title"), "Task emergency-stopped.");
            } catch (Exception ignored) {}
            activeTask = null;
        }
        while (!queue.isEmpty()) {
            JSONObject qt = queue.pollFirst();
            if (qt != null) {
                try {
                    qt.put("state", "interrupted");
                    persistTask(qt, "", "", false, "Cancelled by Emergency Stop.", "Interrupted.");
                } catch (Exception ignored) {}
            }
        }
    }

    private synchronized void resumePausedOfflineIfAllowed() {
        if (emergencyStopActive || activeTask == null) return;
        if ("paused_offline".equals(activeTask.optString("state")) && isOnline()) {
            try {
                activeTask.put("state", "running");
                persistTask(activeTask, "", "Resumed after reconnection", false, "", "");
                runActiveTaskStepLoop(activeTask);
            } catch (Exception ignored) {}
        }
    }

    private synchronized void pumpNextIfIdle() {
        if (emergencyStopActive || activeTask != null || queue.isEmpty()) return;
        activeTask = queue.pollFirst();
        if (activeTask == null) return;
        try {
            activeTask.put("state", "running");
            persistTask(activeTask, "", "Starting", false, "", "");
            sendTaskEventNotification("Started", activeTask.optString("title"), "Started task");
            runActiveTaskStepLoop(activeTask);
        } catch (Exception ignored) {}
    }

    private void runActiveTaskStepLoop(final JSONObject task) {
        executor.submit(new Runnable() {
            @Override
            public void run() {
                try {
                    String ownerKey = task.optString("owner_key");
                    JSONArray steps = task.optJSONArray("steps");
                    if (steps == null) steps = new JSONArray();
                    int idx = task.optInt("current_step", 0);
                    while (idx < steps.length()) {
                        if (emergencyStopActive || "cancelled".equals(task.optString("state")) || "interrupted".equals(task.optString("state"))) {
                            return;
                        }
                        if (task.optBoolean("requires_online", false) && !isOnline()) {
                            task.put("state", "paused_offline");
                            persistTask(task, "", "Waiting for network connection", false, "Offline: task paused until connection returns.", "");
                            sendTaskEventNotification("Error", task.optString("title"), "Paused offline — waiting for connection.");
                            return;
                        }
                        JSONObject step = steps.getJSONObject(idx);
                        String action = step.optString("action", "");
                        String appName = step.optString("app", "");
                        boolean visualStep = step.optBoolean("visual", false);
                        if (visualStep && isPhoneLocked()) {
                            task.put("state", "paused_locked");
                            persistTask(task, appName, "Paused while device locked", false, "Unlock phone to resume visual automation.", "");
                            sendTaskEventNotification("Error", task.optString("title"), "Paused because device is locked.");
                            return;
                        }

                        boolean sensitive = AndroidActionExecutor.isSensitiveAction(action) || step.optBoolean("sensitive", false);
                        JSONObject confirmed = task.optJSONObject("confirmed_steps");
                        if (sensitive && (confirmed == null || !confirmed.optBoolean(String.valueOf(idx), false))) {
                            task.put("state", "awaiting_confirmation");
                            task.put("current_step", idx);
                            persistTask(task, appName, step.optString("label", action), true, "", "");
                            sendTaskEventNotification("Approval Required", task.optString("title"), "Confirm: " + step.optString("label", action));
                            return;
                        }

                        // Idempotency key check so network retries never duplicate external actions
                        String idemKey = task.optString("id") + "::" + idx + "::" + action;
                        if (!executedStepIdempotency.contains(idemKey)) {
                            task.put("current_step", idx);
                            persistTask(task, appName, step.optString("label", action), false, "", "");
                            JSONObject stepRes = stepDelegate != null
                                    ? stepDelegate.executeStep(ownerKey, step)
                                    : new JSONObject("{\"status\":\"FAILED\",\"message\":\"No action delegate bound.\"}");
                            String st = stepRes.optString("status", "FAILED");
                            if (!"SUCCESS".equalsIgnoreCase(st)) {
                                String err = stepRes.optString("message", stepRes.optString("reason", "Step failed"));
                                task.put("state", "PAUSED".equalsIgnoreCase(st) ? "paused_locked" : "failed");
                                persistTask(task, appName, action, false, err, "");
                                sendTaskEventNotification("Error", task.optString("title"), err);
                                if (!"PAUSED".equalsIgnoreCase(st)) {
                                    synchronized (AdeetTaskEngine.this) {
                                        activeTask = null;
                                        pumpNextIfIdle();
                                    }
                                }
                                return;
                            }
                            executedStepIdempotency.add(idemKey);
                        }
                        idx++;
                        task.put("current_step", idx);
                    }
                    task.put("state", "completed");
                    String summary = "Completed " + steps.length() + " step(s): " + task.optString("title");
                    persistTask(task, "", "Done", false, "", summary);
                    sendTaskEventNotification("Completed", task.optString("title"), summary);
                    synchronized (AdeetTaskEngine.this) {
                        activeTask = null;
                        pumpNextIfIdle();
                    }
                } catch (Exception e) {
                    try {
                        task.put("state", "failed");
                        String err = e.getMessage() != null ? e.getMessage() : "Execution error";
                        persistTask(task, "", "", false, err, "");
                        sendTaskEventNotification("Error", task.optString("title"), err);
                    } catch (Exception ignored) {}
                    synchronized (AdeetTaskEngine.this) {
                        activeTask = null;
                        pumpNextIfIdle();
                    }
                }
            }
        });
    }

    private void persistTask(JSONObject task, String app, String action, boolean needsConfirm, String errorMsg, String summary) {
        db.upsertUserTask(
                task.optString("owner_key"),
                task.optString("id"),
                task.optString("title"),
                task.toString(),
                task.optJSONArray("steps") != null ? task.optJSONArray("steps").toString() : "[]",
                task.optString("state", "queued"),
                task.optInt("current_step", 0),
                app,
                action,
                needsConfirm,
                errorMsg,
                summary
        );
    }

    private void sendTaskEventNotification(String eventKind, String title, String text) {
        try {
            Intent stopIntent = new Intent(context, EmergencyStopReceiver.class);
            stopIntent.setAction(EmergencyStopReceiver.ACTION_EMERGENCY_STOP);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? PendingIntent.FLAG_IMMUTABLE : 0);
            PendingIntent stopPi = PendingIntent.getBroadcast(context, 441, stopIntent, flags);

            android.app.Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                    ? new android.app.Notification.Builder(context, CHANNEL_ID)
                    : new android.app.Notification.Builder(context);
            b.setSmallIcon(R.drawable.ic_stat_adeet)
                    .setContentTitle("Adeet Task [" + eventKind + "]: " + title)
                    .setContentText(text)
                    .setAutoCancel(!"Started".equals(eventKind) && !"Approval Required".equals(eventKind))
                    .addAction(android.R.drawable.ic_menu_close_clear_cancel, "Emergency Stop", stopPi);

            NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.notify(TASK_NOTIF_ID, b.build());
        } catch (Exception ignored) {}
    }
}
