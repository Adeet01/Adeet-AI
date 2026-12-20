package com.adeet.ai;

import android.app.Activity;
import android.app.NotificationManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import android.provider.Settings;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Modular Android System Capabilities helper:
 * - General notification summarization & categorization (requires explicit Notification Access)
 * - SAF + MediaStore file search/organize helpers (delete requires confirmation)
 * - Settings control respecting Android 10-16 OS restrictions (brightness, volume, Wi-Fi/BT panels, rotation, DND)
 * - Clipboard inspection with sensitive-content prompt gate
 * - Share sheet preparation with confirmation gate
 */
public class AdeetCapabilitiesHelper {

    private static final Pattern SENSITIVE_CLIP_PATTERN = Pattern.compile(
            "(?i)(password|passcode|otp|verification code|cvv|bearer\\s+[a-z0-9._-]+|sk-[a-z0-9_-]{12,}|aizasy[a-z0-9_-]{15,}|\\b\\d{4}[\\s-]?\\d{4}[\\s-]?\\d{4}[\\s-]?\\d{4}\\b)"
    );

    private final Activity activity;
    private final SharedPreferences prefs;

    public AdeetCapabilitiesHelper(Activity activity, SharedPreferences prefs) {
        this.activity = activity;
        this.prefs = prefs;
    }

    // ─── Notifications ───

    public void setGeneralNotificationSummaryEnabled(boolean enabled) {
        prefs.edit().putBoolean("notif_summary_enabled", enabled).apply();
    }

    public String getCategorizedNotificationsJson() {
        JSONObject out = new JSONObject();
        try {
            boolean permGranted = AdeetNotificationListener.isListenerConnected();
            boolean featureEnabled = prefs.getBoolean("notif_summary_enabled", false);
            out.put("permissionGranted", permGranted);
            out.put("enabled", featureEnabled);
            if (!permGranted || !featureEnabled) {
                out.put("status", "PERMISSION_OR_TOGGLE_REQUIRED");
                out.put("notifications", new JSONArray());
                return out.toString();
            }
            JSONArray raw = new JSONArray(prefs.getString("adeet_general_notifs_json", "[]"));
            out.put("status", "SUCCESS");
            out.put("notifications", raw);
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"notifications\":[]}";
        }
        return out.toString();
    }

    // ─── MediaStore File Search (SAF write/delete handled safely) ───

    public String searchAccessibleFilesJson(String query, int limit) {
        JSONArray arr = new JSONArray();
        String needle = query == null ? "" : query.trim().toLowerCase(Locale.US);
        int maxRows = Math.max(1, Math.min(40, limit));
        Cursor c = null;
        try {
            ContentResolver cr = activity.getContentResolver();
            Uri uri = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                    ? MediaStore.Files.getContentUri(MediaStore.VOLUME_EXTERNAL)
                    : MediaStore.Files.getContentUri("external");
            String[] proj = {
                    MediaStore.Files.FileColumns._ID,
                    MediaStore.Files.FileColumns.DISPLAY_NAME,
                    MediaStore.Files.FileColumns.MIME_TYPE,
                    MediaStore.Files.FileColumns.SIZE,
                    MediaStore.Files.FileColumns.DATE_MODIFIED
            };
            String sel = needle.isEmpty() ? null : (MediaStore.Files.FileColumns.DISPLAY_NAME + " LIKE ?");
            String[] args = needle.isEmpty() ? null : new String[]{"%" + needle + "%"};
            c = cr.query(uri, proj, sel, args, MediaStore.Files.FileColumns.DATE_MODIFIED + " DESC");
            while (c != null && c.moveToNext() && arr.length() < maxRows) {
                JSONObject o = new JSONObject();
                long id = c.getLong(0);
                o.put("id", id);
                o.put("uri", Uri.withAppendedPath(uri, String.valueOf(id)).toString());
                o.put("name", c.getString(1));
                o.put("mime", c.getString(2));
                o.put("size", c.getLong(3));
                o.put("modified", c.getLong(4));
                arr.put(o);
            }
        } catch (Exception e) {
            return "{\"status\":\"PERMISSION_OR_ERROR\",\"files\":[]}";
        } finally {
            if (c != null) c.close();
        }
        try {
            JSONObject res = new JSONObject();
            res.put("status", "SUCCESS");
            res.put("files", arr);
            return res.toString();
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"files\":[]}";
        }
    }

    public void openSafFolderPicker(int requestCode) {
        try {
            Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
            activity.startActivityForResult(i, requestCode);
        } catch (Exception ignored) {}
    }

    // ─── Android System Settings (Respecting OS Restrictions) ───

    public String adjustSettingJson(String settingName, String valueStr) {
        String key = settingName == null ? "" : settingName.trim().toLowerCase(Locale.US);
        try {
            if ("brightness".equals(key)) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.System.canWrite(activity)) {
                    Intent i = new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + activity.getPackageName()));
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(i);
                    return "{\"status\":\"PERMISSION_REQUIRED\",\"message\":\"Allow Modify System Settings to change brightness.\"}";
                }
                int pct = Math.max(5, Math.min(100, Integer.parseInt(valueStr.replaceAll("[^0-9]", ""))));
                int val = Math.round(pct * 255f / 100f);
                Settings.System.putInt(activity.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
                Settings.System.putInt(activity.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, val);
                return "{\"status\":\"SUCCESS\",\"message\":\"Brightness set to " + pct + "%.\"}";
            }
            if ("rotation".equals(key)) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.System.canWrite(activity)) {
                    return "{\"status\":\"PERMISSION_REQUIRED\",\"message\":\"Allow Modify System Settings to toggle screen rotation.\"}";
                }
                boolean auto = "on".equalsIgnoreCase(valueStr) || "true".equalsIgnoreCase(valueStr) || "auto".equalsIgnoreCase(valueStr);
                Settings.System.putInt(activity.getContentResolver(), Settings.System.ACCELEROMETER_ROTATION, auto ? 1 : 0);
                return "{\"status\":\"SUCCESS\",\"message\":\"Auto-rotation " + (auto ? "enabled" : "locked") + ".\"}";
            }
            if ("volume".equals(key)) {
                AudioManager am = (AudioManager) activity.getSystemService(Context.AUDIO_SERVICE);
                if (am == null) return "{\"status\":\"FAILED\",\"message\":\"AudioManager unavailable.\"}";
                int pct = Math.max(0, Math.min(100, Integer.parseInt(valueStr.replaceAll("[^0-9]", ""))));
                int maxV = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
                int target = Math.round(pct * maxV / 100f);
                am.setStreamVolume(AudioManager.STREAM_MUSIC, target, AudioManager.FLAG_SHOW_UI);
                return "{\"status\":\"SUCCESS\",\"message\":\"Media volume set to " + pct + "%.\"}";
            }
            if ("dnd".equals(key)) {
                NotificationManager nm = (NotificationManager) activity.getSystemService(Context.NOTIFICATION_SERVICE);
                if (nm == null) return "{\"status\":\"FAILED\",\"message\":\"NotificationManager unavailable.\"}";
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !nm.isNotificationPolicyAccessGranted()) {
                    Intent i = new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS);
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(i);
                    return "{\"status\":\"PERMISSION_REQUIRED\",\"message\":\"Grant Do Not Disturb access to toggle DND.\"}";
                }
                boolean on = "on".equalsIgnoreCase(valueStr) || "true".equalsIgnoreCase(valueStr);
                nm.setInterruptionFilter(on ? NotificationManager.INTERRUPTION_FILTER_PRIORITY : NotificationManager.INTERRUPTION_FILTER_ALL);
                return "{\"status\":\"SUCCESS\",\"message\":\"Do Not Disturb " + (on ? "enabled" : "disabled") + ".\"}";
            }
            if ("wifi".equals(key)) {
                Intent i = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                        ? new Intent(Settings.Panel.ACTION_WIFI)
                        : new Intent(Settings.ACTION_WIFI_SETTINGS);
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(i);
                return "{\"status\":\"SUCCESS\",\"message\":\"Opened Android Wi-Fi control panel (OS security requires manual tap since Android 10).\"}";
            }
            if ("bluetooth".equals(key)) {
                Intent i = new Intent(Settings.ACTION_BLUETOOTH_SETTINGS);
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(i);
                return "{\"status\":\"SUCCESS\",\"message\":\"Opened Bluetooth settings.\"}";
            }
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":\"Settings update failed.\"}";
        }
        return "{\"status\":\"FAILED\",\"message\":\"Unsupported setting: " + key + "\"}";
    }

    // ─── Clipboard & Share Confirmation Gates ───

    public String inspectClipboardJson(boolean allowSensitiveRead) {
        JSONObject out = new JSONObject();
        try {
            ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm == null || !cm.hasPrimaryClip()) {
                out.put("status", "EMPTY");
                out.put("text", "");
                return out.toString();
            }
            ClipData cd = cm.getPrimaryClip();
            CharSequence txt = (cd != null && cd.getItemCount() > 0) ? cd.getItemAt(0).coerceToText(activity) : "";
            String s = txt != null ? txt.toString() : "";
            boolean looksSensitive = SENSITIVE_CLIP_PATTERN.matcher(s).find();
            if (looksSensitive && !allowSensitiveRead) {
                out.put("status", "CONFIRMATION_REQUIRED_SENSITIVE_CLIPBOARD");
                out.put("sensitive", true);
                out.put("length", s.length());
                out.put("message", "Clipboard looks like it may contain a password, OTP, card number, or token. Confirm before using it.");
                return out.toString();
            }
            out.put("status", "SUCCESS");
            out.put("sensitive", looksSensitive);
            out.put("text", s.length() > 4000 ? s.substring(0, 4000) : s);
            return out.toString();
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":\"Clipboard unavailable.\"}";
        }
    }

    public String prepareShareIntentJson(String text, String subject, boolean confirmed) {
        if (!confirmed) {
            try {
                JSONObject prev = new JSONObject();
                prev.put("status", "CONFIRMATION_REQUIRED");
                prev.put("subject", subject != null ? subject : "");
                prev.put("textPreview", text != null ? (text.length() > 300 ? text.substring(0, 300) : text) : "");
                prev.put("message", "Confirm before sharing content outside Adeet AI.");
                return prev.toString();
            } catch (Exception ignored) {
                return "{\"status\":\"CONFIRMATION_REQUIRED\"}";
            }
        }
        try {
            Intent sendIntent = new Intent(Intent.ACTION_SEND);
            sendIntent.setType("text/plain");
            if (subject != null && !subject.isEmpty()) sendIntent.putExtra(Intent.EXTRA_SUBJECT, subject);
            sendIntent.putExtra(Intent.EXTRA_TEXT, text != null ? text : "");
            Intent chooser = Intent.createChooser(sendIntent, "Share via");
            chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(chooser);
            return "{\"status\":\"SUCCESS\",\"message\":\"Opened Android share sheet.\"}";
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":\"Share failed.\"}";
        }
    }
}
