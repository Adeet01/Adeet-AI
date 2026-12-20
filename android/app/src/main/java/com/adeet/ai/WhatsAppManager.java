package com.adeet.ai;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.ContactsContract;
import android.provider.Settings;
import android.text.TextUtils;
import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Official dual-path WhatsApp integration:
 * Method A — Personal WhatsApp (Linked Devices explanation + Opt-in Android NotificationListener for reading recent messages + official Android Intent handoff for prefilled drafts). Never uses unauthorized automation or reverse-engineered WhatsApp Web protocols.
 * Method B — WhatsApp Business Platform (Official Meta Cloud API v21.0 with encrypted Access Token & Phone Number ID).
 */
public class WhatsAppManager {
    private static final String GRAPH_BASE = "https://graph.facebook.com/v21.0/";
    private final Activity activity;
    private final SharedPreferences prefs;

    public WhatsAppManager(Activity activity, SharedPreferences prefs) {
        this.activity = activity;
        this.prefs = prefs;
    }

    public boolean isNotificationListenerEnabled() {
        try {
            String flat = Settings.Secure.getString(activity.getContentResolver(), "enabled_notification_listeners");
            if (TextUtils.isEmpty(flat)) return false;
            ComponentName cn = new ComponentName(activity, AdeetNotificationListener.class);
            return flat.contains(cn.flattenToString()) || flat.contains(cn.flattenToShortString());
        } catch (Exception e) {
            return false;
        }
    }

    public void openNotificationListenerSettings() {
        try {
            Intent i = new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
        } catch (Exception ignored) {}
    }

    public boolean isWhatsAppInstalled() {
        PackageManager pm = activity.getPackageManager();
        for (String pkg : new String[]{"com.whatsapp", "com.whatsapp.w4b"}) {
            try {
                pm.getPackageInfo(pkg, 0);
                return true;
            } catch (Exception ignored) {}
        }
        return false;
    }

    public String getStatusJson() {
        JSONObject o = new JSONObject();
        try {
            o.put("whatsappInstalled", isWhatsAppInstalled());
            o.put("personalEnabled", prefs.getBoolean("wa_personal_enabled", false));
            o.put("businessEnabled", prefs.getBoolean("wa_business_enabled", false));
            o.put("permMessages", prefs.getBoolean("wa_perm_messages", false));
            o.put("permContacts", prefs.getBoolean("wa_perm_contacts", false));
            o.put("permCalls", prefs.getBoolean("wa_perm_calls", false));
            o.put("notificationAccessGranted", isNotificationListenerEnabled());
            o.put("contactsPermGranted", Build.VERSION.SDK_INT < Build.VERSION_CODES.M || activity.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED);
            String phoneId = prefs.getString("wa_biz_phone_id", "");
            boolean hasToken = !prefs.getString("wa_biz_token_enc", "").isEmpty();
            o.put("businessPhoneNumberId", phoneId);
            o.put("businessTokenSaved", hasToken);
            o.put("businessVerifiedName", prefs.getString("wa_biz_verified_name", ""));
            o.put("businessDisplayPhone", prefs.getString("wa_biz_display_phone", ""));
            o.put("voipLimitation", "WhatsApp voice/video calls cannot be programmatically answered by third-party Android apps; Adeet detects incoming call notifications when Notification Access is enabled and hands off cleanly.");
        } catch (Exception ignored) {}
        return o.toString();
    }

    public String getRecentPersonalMessagesJson() {
        if (!prefs.getBoolean("wa_personal_enabled", false) || !prefs.getBoolean("wa_perm_messages", false)) {
            return "[]";
        }
        return prefs.getString("wa_recent_notifications_json", "[]");
    }

    public void clearPersonalMessages() {
        prefs.edit().remove("wa_recent_notifications_json").apply();
    }

    public String findContactsJson(String query) {
        JSONArray out = new JSONArray();
        if (!prefs.getBoolean("wa_perm_contacts", false)) return out.toString();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
            activity.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            return out.toString();
        }
        Cursor c = null;
        try {
            String q = query != null ? query.trim() : "";
            String sel = q.isEmpty() ? null : ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " LIKE ?";
            String[] args = q.isEmpty() ? null : new String[]{"%" + q + "%"};
            c = activity.getContentResolver().query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                new String[]{
                    ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                    ContactsContract.CommonDataKinds.Phone.NUMBER
                },
                sel, args, ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " ASC"
            );
            java.util.Set<String> seen = new java.util.HashSet<String>();
            while (c != null && c.moveToNext() && out.length() < 15) {
                String name = c.getString(0);
                String num = c.getString(1);
                if (name == null || num == null) continue;
                String key = name.trim().toLowerCase(java.util.Locale.US) + "|" + num.replaceAll("\\s+", "");
                if (seen.contains(key)) continue;
                seen.add(key);
                JSONObject item = new JSONObject();
                item.put("name", name.trim());
                item.put("phone", num.trim());
                out.put(item);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return out.toString();
    }

    public String openPersonalWhatsAppDraft(String rawPhone, String text) {
        try {
            if (!isWhatsAppInstalled()) {
                return "{\"status\":\"FAILED\",\"message\":\"WhatsApp is not installed on this Android phone.\"}";
            }
            String digits = rawPhone != null ? rawPhone.replaceAll("[^0-9]", "") : "";
            String encodedText = text != null ? Uri.encode(text) : "";
            String url = !digits.isEmpty()
                ? ("https://api.whatsapp.com/send?phone=" + digits + (encodedText.isEmpty() ? "" : "&text=" + encodedText))
                : ("https://api.whatsapp.com/send" + (encodedText.isEmpty() ? "" : "?text=" + encodedText));
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return "{\"status\":\"SUCCESS\",\"message\":\"Opened WhatsApp with draft message ready for your tap to send.\"}";
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":\"Could not open WhatsApp: " + String.valueOf(e.getMessage()).replace("\"", "'") + "\"}";
        }
    }

    public String testBusinessApi(String phoneNumberId, String accessToken) {
        if (phoneNumberId == null || phoneNumberId.trim().isEmpty() || accessToken == null || accessToken.trim().isEmpty()) {
            return "{\"ok\":false,\"error\":\"Phone Number ID and Cloud API Access Token are required.\"}";
        }
        try {
            URL url = new URL(GRAPH_BASE + Uri.encode(phoneNumberId.trim()) + "?fields=display_phone_number,verified_name,quality_rating");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(12000);
            conn.setRequestProperty("Authorization", "Bearer " + accessToken.trim());
            int code = conn.getResponseCode();
            String body = readStream(code >= 400 ? conn.getErrorStream() : conn.getInputStream());
            conn.disconnect();
            JSONObject resp = new JSONObject(body.isEmpty() ? "{}" : body);
            if (code >= 200 && code < 300) {
                prefs.edit()
                    .putString("wa_biz_verified_name", resp.optString("verified_name", ""))
                    .putString("wa_biz_display_phone", resp.optString("display_phone_number", ""))
                    .apply();
                resp.put("ok", true);
                return resp.toString();
            }
            String errMsg = resp.has("error") ? resp.getJSONObject("error").optString("message", "HTTP " + code) : ("HTTP " + code);
            JSONObject err = new JSONObject();
            err.put("ok", false);
            err.put("error", errMsg);
            return err.toString();
        } catch (Exception e) {
            return "{\"ok\":false,\"error\":" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "Network error") + "}";
        }
    }

    public String sendBusinessMessage(String phoneNumberId, String accessToken, String toPhone, String text, String templateName) {
        if (!prefs.getBoolean("wa_business_enabled", false) || !prefs.getBoolean("wa_perm_messages", false)) {
            return "{\"status\":\"FAILED\",\"message\":\"Enable WhatsApp Business & Messages permission in WhatsApp Settings first.\"}";
        }
        if (phoneNumberId == null || phoneNumberId.trim().isEmpty() || accessToken == null || accessToken.trim().isEmpty()) {
            return "{\"status\":\"FAILED\",\"message\":\"Missing WhatsApp Business Phone Number ID or Access Token.\"}";
        }
        String digitsTo = toPhone != null ? toPhone.replaceAll("[^0-9]", "") : "";
        if (digitsTo.length() < 7) {
            return "{\"status\":\"FAILED\",\"message\":\"Valid recipient phone number with country code is required for Cloud API.\"}";
        }
        try {
            JSONObject payload = new JSONObject();
            payload.put("messaging_product", "whatsapp");
            payload.put("to", digitsTo);
            if (templateName != null && !templateName.trim().isEmpty()) {
                payload.put("type", "template");
                JSONObject tpl = new JSONObject();
                tpl.put("name", templateName.trim());
                JSONObject lang = new JSONObject();
                lang.put("code", "en_US");
                tpl.put("language", lang);
                payload.put("template", tpl);
            } else {
                payload.put("type", "text");
                JSONObject txtObj = new JSONObject();
                txtObj.put("preview_url", false);
                txtObj.put("body", text != null ? text : "");
                payload.put("text", txtObj);
            }

            URL url = new URL(GRAPH_BASE + Uri.encode(phoneNumberId.trim()) + "/messages");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(12000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Authorization", "Bearer " + accessToken.trim());
            conn.setRequestProperty("Content-Type", "application/json");
            byte[] outBytes = payload.toString().getBytes(StandardCharsets.UTF_8);
            OutputStream os = conn.getOutputStream();
            os.write(outBytes);
            os.flush();
            os.close();

            int code = conn.getResponseCode();
            String body = readStream(code >= 400 ? conn.getErrorStream() : conn.getInputStream());
            conn.disconnect();
            JSONObject resp = new JSONObject(body.isEmpty() ? "{}" : body);
            if (code >= 200 && code < 300) {
                return "{\"status\":\"SUCCESS\",\"action\":\"whatsapp_send_business\",\"message\":\"Sent via official WhatsApp Business Cloud API.\"}";
            }
            String errMsg = resp.has("error") ? resp.getJSONObject("error").optString("message", "HTTP " + code) : ("HTTP " + code);
            return "{\"status\":\"FAILED\",\"action\":\"whatsapp_send_business\",\"message\":" + JSONObject.quote(errMsg) + "}";
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"action\":\"whatsapp_send_business\",\"message\":" + JSONObject.quote(e.getMessage() != null ? e.getMessage() : "Send failed") + "}";
        }
    }

    public void disconnectPersonal() {
        prefs.edit()
            .putBoolean("wa_personal_enabled", false)
            .remove("wa_recent_notifications_json")
            .apply();
    }

    public void disconnectBusiness() {
        prefs.edit()
            .putBoolean("wa_business_enabled", false)
            .remove("wa_biz_phone_id")
            .remove("wa_biz_token_enc")
            .remove("wa_biz_verified_name")
            .remove("wa_biz_display_phone")
            .apply();
    }

    private static String readStream(InputStream is) throws Exception {
        if (is == null) return "";
        BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = br.readLine()) != null) sb.append(line);
        br.close();
        return sb.toString();
    }
}
