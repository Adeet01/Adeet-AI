package com.adeet.ai;

import android.app.Notification;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Official opt-in NotificationListenerService used ONLY when the user explicitly grants
 * Android Notification Access:
 * 1) Detects incoming WhatsApp / VoIP call notifications (never auto-answers VoIP calls).
 * 2) Captures recent WhatsApp messages into a private local ring buffer for Personal WhatsApp
 *    reading & draft assistance when user explicitly enables Personal WhatsApp Messages access.
 */
public class AdeetNotificationListener extends NotificationListenerService {
    private static final String PREF_RECENT_WA = "wa_recent_notifications_json";
    private static final String PREF_GENERAL_NOTIFS = "adeet_general_notifs_json";
    private static final int MAX_CACHED_MESSAGES = 30;
    private static volatile boolean connected = false;

    public static boolean isListenerConnected() {
        return connected;
    }

    @Override
    public void onListenerConnected() {
        super.onListenerConnected();
        connected = true;
    }

    @Override
    public void onListenerDisconnected() {
        connected = false;
        super.onListenerDisconnected();
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (sbn == null) return;
        String pkg = sbn.getPackageName();
        Notification n = sbn.getNotification();
        if (n == null || n.extras == null) return;

        SharedPreferences prefs = getSharedPreferences("adeet_ai_prefs", MODE_PRIVATE);
        Bundle ex = n.extras;
        String title = safeStr(ex.getCharSequence(Notification.EXTRA_TITLE));
        String text = safeStr(ex.getCharSequence(Notification.EXTRA_TEXT));
        String bigText = safeStr(ex.getCharSequence(Notification.EXTRA_BIG_TEXT));
        String body = !bigText.isEmpty() ? bigText : text;

        if (!"com.whatsapp".equals(pkg) && !"com.whatsapp.w4b".equals(pkg)) {
            if (!"com.adeet.ai".equals(pkg) && prefs.getBoolean("notif_summary_enabled", false) && !title.isEmpty()) {
                saveGeneralNotificationPreview(prefs, pkg, n.category != null ? n.category : "other", title, body, sbn.getPostTime());
            }
            return;
        }
        String sourceLabel = "com.whatsapp.w4b".equals(pkg) ? "WhatsApp Business Call" : "WhatsApp Call";
        String lowBody = body.toLowerCase(java.util.Locale.US);
        String cat = n.category != null ? n.category : "";

        boolean looksLikeCall = Notification.CATEGORY_CALL.equals(cat)
            || lowBody.contains("incoming voice call")
            || lowBody.contains("incoming video call")
            || lowBody.contains("whatsapp voice call")
            || lowBody.contains("whatsapp video call");

        if (looksLikeCall) {
            boolean callAssistOn = prefs.getBoolean("call_convo_enabled", false);
            if (!callAssistOn) return;
            try {
                Intent svc = new Intent(this, CallAssistantService.class);
                svc.setAction(CallAssistantService.ACTION_PHONE_RINGING);
                svc.putExtra("caller", !title.isEmpty() ? title : sourceLabel);
                svc.putExtra("caller_number", "");
                svc.putExtra("call_source", sourceLabel);
                svc.putExtra("is_voip", true);
                CallStateReceiver.startCallServiceSafely(this, svc, true);
            } catch (Exception ignored) {}
            return;
        }

        // Personal WhatsApp message capture (strictly opt-in + local-only)
        boolean waOn = prefs.getBoolean("wa_personal_enabled", false) && prefs.getBoolean("wa_perm_messages", false);
        if (!waOn || title.isEmpty() || body.isEmpty()) return;
        if ("WhatsApp".equalsIgnoreCase(title) && (lowBody.contains("checking for new messages") || lowBody.contains("backup"))) {
            return;
        }
        saveIncomingWhatsAppPreview(prefs, title, body, sourceLabel.replace(" Call", ""), sbn.getPostTime());
    }

    @Override
    public void onNotificationRemoved(StatusBarNotification sbn) {
        if (sbn == null) return;
        String pkg = sbn.getPackageName();
        if (!"com.whatsapp".equals(pkg) && !"com.whatsapp.w4b".equals(pkg)) return;
        Notification n = sbn.getNotification();
        if (n == null) return;
        String cat = n.category != null ? n.category : "";
        String body = (n.extras != null) ? safeStr(n.extras.getCharSequence(Notification.EXTRA_TEXT)).toLowerCase(java.util.Locale.US) : "";
        if (Notification.CATEGORY_CALL.equals(cat) || body.contains("incoming voice call") || body.contains("incoming video call")) {
            try {
                Intent svc = new Intent(this, CallAssistantService.class);
                svc.setAction(CallAssistantService.ACTION_PHONE_IDLE);
                CallStateReceiver.startCallServiceSafely(this, svc, false);
            } catch (Exception ignored) {}
        }
    }

    private void saveIncomingWhatsAppPreview(SharedPreferences prefs, String sender, String message, String appLabel, long ts) {
        try {
            JSONArray arr = new JSONArray(prefs.getString(PREF_RECENT_WA, "[]"));
            JSONArray next = new JSONArray();
            JSONObject item = new JSONObject();
            item.put("sender", sender);
            item.put("message", message);
            item.put("app", appLabel);
            item.put("timestamp", ts > 0 ? ts : System.currentTimeMillis());
            next.put(item);
            for (int i = 0; i < arr.length() && next.length() < MAX_CACHED_MESSAGES; i++) {
                JSONObject prev = arr.optJSONObject(i);
                if (prev != null) next.put(prev);
            }
            prefs.edit().putString(PREF_RECENT_WA, next.toString()).apply();
        } catch (Exception ignored) {}
    }

    private void saveGeneralNotificationPreview(SharedPreferences prefs, String pkg, String rawCat, String title, String body, long ts) {
        try {
            String bucket = Notification.CATEGORY_EMAIL.equals(rawCat) ? "email"
                    : (Notification.CATEGORY_MESSAGE.equals(rawCat) ? "messages"
                    : (Notification.CATEGORY_SOCIAL.equals(rawCat) ? "social"
                    : (Notification.CATEGORY_ALARM.equals(rawCat) || Notification.CATEGORY_EVENT.equals(rawCat) || Notification.CATEGORY_REMINDER.equals(rawCat) ? "reminders" : "other")));
            JSONArray arr = new JSONArray(prefs.getString(PREF_GENERAL_NOTIFS, "[]"));
            JSONArray next = new JSONArray();
            JSONObject item = new JSONObject();
            item.put("package", pkg);
            item.put("category", bucket);
            item.put("title", title.length() > 120 ? title.substring(0, 120) : title);
            item.put("preview", body.length() > 260 ? body.substring(0, 260) : body);
            item.put("timestamp", ts > 0 ? ts : System.currentTimeMillis());
            next.put(item);
            for (int i = 0; i < arr.length() && next.length() < MAX_CACHED_MESSAGES; i++) {
                JSONObject prev = arr.optJSONObject(i);
                if (prev != null) next.put(prev);
            }
            prefs.edit().putString(PREF_GENERAL_NOTIFS, next.toString()).apply();
        } catch (Exception ignored) {}
    }

    private static String safeStr(CharSequence cs) {
        return cs != null ? cs.toString().trim() : "";
    }
}
