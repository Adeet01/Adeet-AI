package com.adeet.ai;

import android.app.Activity;
import android.app.AlarmManager;
import android.app.DownloadManager;
import android.app.PendingIntent;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.provider.AlarmClock;
import android.provider.CalendarContract;
import android.provider.MediaStore;
import android.provider.Settings;
import android.view.KeyEvent;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Executes confirmation-gated Android phone control actions via safe public Intents
 * and AudioManager APIs. Returns structured status:
 * SUCCESS | CANCELLED | PERMISSION_REQUIRED | FAILED
 */
public class AndroidActionExecutor {

    private final Activity activity;
    private final AdeetLocalDatabase db;

    public AndroidActionExecutor(Activity activity, AdeetLocalDatabase db) {
        this.activity = activity;
        this.db = db;
    }

    public static boolean isSensitiveAction(String actionType) {
        String t = actionType != null ? actionType.trim().toLowerCase(Locale.US) : "";
        return "send_message".equals(t) || "make_call".equals(t) || "delete_file".equals(t)
            || "share_info".equals(t) || "payment".equals(t) || "purchase".equals(t)
            || "cancel_alarm".equals(t) || "dismiss_alarm".equals(t) || "delete_reminder".equals(t)
            || "whatsapp_send_business".equals(t) || "whatsapp_open_chat".equals(t)
            || "send_calendar_invite".equals(t) || "post_content".equals(t) || "comment".equals(t)
            || "submit_form".equals(t) || "change_account_setting".equals(t) || "send_email".equals(t);
    }

    public static String getCapabilitiesJson() {
        JSONArray arr = new JSONArray();
        String[][] specs = {
            {"open_google", "Open Google homepage", "false"},
            {"open_chrome", "Open Chrome browser (optional URL)", "false"},
            {"open_url", "Open website URL in browser", "false"},
            {"search_web_browser", "Search Google in browser", "false"},
            {"open_first_result", "Open top web result or Chrome start page", "false"},
            {"open_youtube", "Open YouTube or search videos on YouTube", "false"},
            {"search_youtube", "Search YouTube videos for a topic", "false"},
            {"open_app", "Launch an installed Android app by name", "false"},
            {"open_calculator", "Open Android Calculator", "false"},
            {"open_camera", "Open Android Camera", "false"},
            {"open_gallery", "Open Android Photos / Gallery", "false"},
            {"open_phone", "Open Android Phone Dialer", "false"},
            {"open_settings", "Open Android Settings (wifi, bluetooth, sound, display, apps, battery, location)", "false"},
            {"media_control", "Control playback and volume (play, pause, next, previous, volume_up, volume_down, mute)", "false"},
            {"open_maps", "Open Google Maps or search a place", "false"},
            {"navigate_maps", "Start turn-by-turn navigation in Maps", "false"},
            {"set_timer", "Start a Clock countdown timer", "false"},
            {"set_alarm", "Set a Clock alarm", "false"},
            {"snooze_alarm", "Snooze active Clock alarm", "false"},
            {"show_alarms", "Open Clock alarms list", "false"},
            {"show_timers", "Open Clock timers list", "false"},
            {"schedule_reminder", "Schedule a local notification reminder", "false"},
            {"create_calendar_event", "Open Calendar event composer", "false"},
            {"create_note", "Save a note to local Adeet AI memory", "false"},
            {"open_downloads", "Open Android Downloads viewer", "false"},
            {"send_message", "Compose an SMS message (confirmation required)", "true"},
            {"make_call", "Prepare a phone call in Dialer (confirmation required)", "true"},
            {"whatsapp_open_chat", "Draft a personal WhatsApp message (confirmation required)", "true"},
            {"whatsapp_send_business", "Send WhatsApp Business message (confirmation required)", "true"},
            {"ui_tap", "Tap visible UI element via user-enabled Accessibility Service", "false"},
            {"ui_scroll", "Scroll screen via user-enabled Accessibility Service", "false"},
            {"ui_type", "Type non-sensitive text into focused field via Accessibility Service", "false"},
            {"ui_read", "Read non-password visible UI layout via Accessibility Service", "false"},
            {"grant_permission", "Open Android permission settings screen (confirmation required)", "true"}
        };
        try {
            for (String[] sp : specs) {
                JSONObject o = new JSONObject();
                o.put("action", sp[0]);
                o.put("description", sp[1]);
                o.put("sensitive", Boolean.parseBoolean(sp[2]));
                arr.put(o);
            }
        } catch (Exception ignored) {}
        return arr.toString();
    }

    public String executeConfirmedAction(String actionType, String paramsJson) {
        try {
            JSONObject params = (paramsJson != null && !paramsJson.trim().isEmpty())
                ? new JSONObject(paramsJson)
                : new JSONObject();
            String type = actionType != null ? actionType.trim().toLowerCase(Locale.US) : "";

            switch (type) {
                case "open_google":
                    return openUrl("https://www.google.com", "Google");
                case "open_chrome":
                    return openChrome(params.optString("url", ""));
                case "open_url":
                    return openUrl(params.optString("url", "https://www.google.com"), "Web Page");
                case "search_web_browser":
                    return searchInBrowser(params.optString("query", ""));
                case "open_first_result":
                    return openFirstSearchResult(params.optString("query", ""));
                case "open_youtube":
                case "search_youtube":
                    return openYouTube(params.optString("query", ""));
                case "open_app":
                    return openInstalledApp(params.optString("app", ""));
                case "open_calculator":
                    return openCalculatorApp();
                case "open_camera":
                    return openCameraApp();
                case "open_gallery":
                case "open_photos":
                    return openGalleryApp();
                case "open_phone":
                    return openPhoneDialer(params.optString("number", ""));
                case "open_settings":
                    return openSettings(params.optString("section", "main"));
                case "media_control":
                    return controlMedia(params.optString("command", "play_pause"));
                case "open_maps":
                    return openMaps(params.optString("query", ""), false);
                case "navigate_maps":
                    return openMaps(params.optString("query", params.optString("destination", "")), true);
                case "set_timer":
                    return setTimer(params.optInt("seconds", 60), params.optString("label", "Adeet AI Timer"));
                case "set_alarm":
                    return setAlarm(
                        params.optInt("hour", 8),
                        params.optInt("minute", 0),
                        params.optString("label", "Adeet AI Alarm"),
                        params.optString("days", "")
                    );
                case "cancel_alarm":
                case "dismiss_alarm":
                    return dismissOrShowAlarm(params.optString("label", ""));
                case "snooze_alarm":
                    return snoozeAlarm(params.optInt("minutes", 10));
                case "show_alarms":
                    return showAlarms();
                case "show_timers":
                    return showTimers();
                case "schedule_reminder":
                    return scheduleLocalReminder(
                        params.optString("title", "Adeet Reminder"),
                        params.optString("body", ""),
                        params.optInt("delay_minutes", params.optInt("minutes", 15)),
                        params.optLong("trigger_at_ms", 0L)
                    );
                case "create_calendar_event":
                case "send_calendar_invite":
                    return createCalendarEvent(
                        params.optString("title", "Meeting"),
                        params.optString("description", ""),
                        params.optString("location", ""),
                        params.optLong("start_ms", 0L),
                        params.optLong("end_ms", 0L),
                        params.optString("attendees", "")
                    );
                case "whatsapp_open_chat":
                    return new WhatsAppManager(activity, activity.getSharedPreferences("adeet_ai_prefs", Context.MODE_PRIVATE))
                        .openPersonalWhatsAppDraft(params.optString("phone", params.optString("to", "")), params.optString("text", params.optString("body", "")));
                case "create_note":
                case "save_reminder":
                    return saveLocalNoteOrReminder(params.optString("title", "Note"), params.optString("content", ""));
                case "open_downloads":
                    return openDownloadsFolder();
                case "send_message":
                    return openSmsCompose(params.optString("to", ""), params.optString("body", ""));
                case "make_call":
                    return openPhoneDialer(params.optString("number", ""));
                default:
                    return pack("FAILED", type, "Unsupported Android action: " + type);
            }
        } catch (Exception e) {
            return pack("FAILED", actionType != null ? actionType : "unknown", "Action failed: " + e.getMessage());
        }
    }

    private String openSmsCompose(String to, String body) {
        try {
            String target = to != null ? to.trim() : "";
            Intent intent = new Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + Uri.encode(target)));
            if (body != null && !body.trim().isEmpty()) {
                intent.putExtra("sms_body", body.trim());
            }
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return pack("SUCCESS", "send_message", "Opened messaging compose screen" + (target.isEmpty() ? "." : " for " + target + "."));
        } catch (Exception e) {
            return pack("FAILED", "send_message", "No SMS app available: " + e.getMessage());
        }
    }

    private String openPhoneDialer(String number) {
        try {
            String num = number != null ? number.replaceAll("[^0-9+*#]", "") : "";
            Intent intent = new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + num));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return pack("SUCCESS", "make_call", "Opened Phone dialer" + (num.isEmpty() ? "." : " for " + num + "."));
        } catch (Exception e) {
            return pack("FAILED", "make_call", "Dialer unavailable: " + e.getMessage());
        }
    }

    private String openUrl(String rawUrl, String label) {
        String url = rawUrl != null ? rawUrl.trim() : "";
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            if (!url.isEmpty() && !url.contains("://")) {
                url = "https://" + url;
            } else {
                return pack("FAILED", "open_url", "Only http/https web URLs are allowed.");
            }
        }
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return pack("SUCCESS", "open_url", "Opened " + label + " (" + url + ")");
        } catch (ActivityNotFoundException e) {
            return pack("FAILED", "open_url", "No browser found to open " + url);
        }
    }

    private String openChrome(String rawUrl) {
        String target = (rawUrl != null && !rawUrl.trim().isEmpty()) ? rawUrl.trim() : "https://www.google.com";
        if (!target.startsWith("http://") && !target.startsWith("https://")) target = "https://" + target;
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(target));
            i.setPackage("com.android.chrome");
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return pack("SUCCESS", "open_chrome", "Opened Chrome.");
        } catch (Exception e) {
            return openUrl(target, "Browser (Chrome unavailable)");
        }
    }

    private String searchInBrowser(String query) {
        String q = query != null ? query.trim() : "";
        if (q.isEmpty()) return openUrl("https://www.google.com", "Google");
        String url = "https://www.google.com/search?q=" + Uri.encode(q);
        return openUrl(url, "Google Search: " + q);
    }

    private String openFirstSearchResult(String query) {
        String q = query != null ? query.trim() : "";
        if (q.isEmpty()) return openChrome("https://www.google.com");
        String url = "https://www.google.com/search?q=" + Uri.encode(q) + "&btnI=1";
        return openChrome(url);
    }

    private String openInstalledApp(String appName) {
        String target = appName != null ? appName.trim().toLowerCase(Locale.US) : "";
        if (target.isEmpty()) return pack("FAILED", "open_app", "No app name specified.");
        if ("browser".equals(target) || "web browser".equals(target) || "internet".equals(target)) {
            return openChrome("https://www.google.com");
        }
        if ("calculator".equals(target) || "calc".equals(target)) return openCalculatorApp();
        if ("camera".equals(target)) return openCameraApp();
        if ("gallery".equals(target) || "photos".equals(target) || "google photos".equals(target)) return openGalleryApp();
        if ("phone".equals(target) || "dialer".equals(target) || "call".equals(target)) return openPhoneDialer("");
        if ("messages".equals(target) || "sms".equals(target) || "messaging".equals(target)) return openSmsCompose("", "");
        if ("downloads".equals(target) || "download".equals(target)) return openDownloadsFolder();
        if ("music".equals(target) || "songs".equals(target) || "music player".equals(target)) {
            PackageManager pmMusic = activity.getPackageManager();
            for (String mp : new String[]{"com.spotify.music", "com.google.android.apps.youtube.music", "com.amazon.mp3", "com.gaana", "com.jio.media.jiobeats"}) {
                Intent l = pmMusic.getLaunchIntentForPackage(mp);
                if (l != null) { l.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK); activity.startActivity(l); return pack("SUCCESS", "open_app", "Launched music app."); }
            }
            try {
                Intent mi = Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_MUSIC);
                mi.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(mi);
                return pack("SUCCESS", "open_app", "Launched music player.");
            } catch (Exception ignored) {}
        }

        Map<String, String> knownPackages = new HashMap<>();
        knownPackages.put("chrome", "com.android.chrome");
        knownPackages.put("google", "com.google.android.googlequicksearchbox");
        knownPackages.put("youtube", "com.google.android.youtube");
        knownPackages.put("yt", "com.google.android.youtube");
        knownPackages.put("whatsapp", "com.whatsapp");
        knownPackages.put("spotify", "com.spotify.music");
        knownPackages.put("maps", "com.google.android.apps.maps");
        knownPackages.put("google maps", "com.google.android.apps.maps");
        knownPackages.put("gmail", "com.google.android.gm");
        knownPackages.put("camera", "com.android.camera");
        knownPackages.put("play store", "com.android.vending");
        knownPackages.put("instagram", "com.instagram.android");
        knownPackages.put("telegram", "org.telegram.messenger");
        knownPackages.put("youtube music", "com.google.android.apps.youtube.music");
        knownPackages.put("linkedin", "com.linkedin.android");
        knownPackages.put("twitter", "com.twitter.android");
        knownPackages.put("x", "com.twitter.android");
        knownPackages.put("facebook", "com.facebook.katana");
        knownPackages.put("reddit", "com.reddit.frontpage");
        knownPackages.put("amazon", "in.amazon.mShop.android.shopping");
        knownPackages.put("clock", "com.google.android.deskclock");
        knownPackages.put("calendar", "com.google.android.calendar");
        knownPackages.put("contacts", "com.google.android.contacts");
        knownPackages.put("files", "com.google.android.apps.nbu.files");

        PackageManager pm = activity.getPackageManager();
        String mappedPkg = knownPackages.get(target);
        if (mappedPkg != null) {
            Intent launch = pm.getLaunchIntentForPackage(mappedPkg);
            if (launch != null) {
                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(launch);
                return pack("SUCCESS", "open_app", "Launched " + appName + ".");
            }
            if ("google".equals(target)) return openUrl("https://www.google.com", "Google");
            if ("chrome".equals(target)) return openUrl("https://www.google.com", "Default Browser");
        }

        Intent mainIntent = new Intent(Intent.ACTION_MAIN, null);
        mainIntent.addCategory(Intent.CATEGORY_LAUNCHER);
        List<ResolveInfo> resolved = pm.queryIntentActivities(mainIntent, 0);
        for (ResolveInfo ri : resolved) {
            CharSequence cs = ri.loadLabel(pm);
            String label = cs != null ? cs.toString().toLowerCase(Locale.US) : "";
            String pkg = ri.activityInfo != null ? ri.activityInfo.packageName : "";
            if (label.equals(target) || label.contains(target)) {
                Intent launch = pm.getLaunchIntentForPackage(pkg);
                if (launch != null) {
                    launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(launch);
                    return pack("SUCCESS", "open_app", "Launched " + (cs != null ? cs.toString() : pkg) + ".");
                }
            }
        }

        if ("settings".equals(target) || "setting".equals(target)) {
            return openSettings("main");
        }
        return pack("FAILED", "open_app", "App \"" + appName + "\" is not installed on this device.");
    }

    private String openSettings(String section) {
        String s = section != null ? section.trim().toLowerCase(Locale.US) : "main";
        String action = Settings.ACTION_SETTINGS;
        if (s.contains("wifi") || s.contains("wi-fi")) action = Settings.ACTION_WIFI_SETTINGS;
        else if (s.contains("bluetooth")) action = Settings.ACTION_BLUETOOTH_SETTINGS;
        else if (s.contains("sound") || s.contains("volume")) action = Settings.ACTION_SOUND_SETTINGS;
        else if (s.contains("display") || s.contains("brightness")) action = Settings.ACTION_DISPLAY_SETTINGS;
        else if (s.contains("app")) action = Settings.ACTION_APPLICATION_SETTINGS;
        else if (s.contains("battery")) action = Settings.ACTION_BATTERY_SAVER_SETTINGS;
        else if (s.contains("notif")) action = Settings.ACTION_APP_NOTIFICATION_SETTINGS;
        else if (s.contains("location") || s.contains("gps")) action = Settings.ACTION_LOCATION_SOURCE_SETTINGS;
        else if (s.contains("security")) action = Settings.ACTION_SECURITY_SETTINGS;
        else if (s.contains("privacy")) action = Settings.ACTION_PRIVACY_SETTINGS;
        else if (s.contains("date") || s.contains("time")) action = Settings.ACTION_DATE_SETTINGS;
        else if (s.contains("lang")) action = Settings.ACTION_LOCALE_SETTINGS;
        else if (s.contains("access")) action = Settings.ACTION_ACCESSIBILITY_SETTINGS;
        else if (s.contains("storage")) action = Settings.ACTION_INTERNAL_STORAGE_SETTINGS;
        else if (s.contains("network") || s.contains("mobile") || s.contains("data")) action = Settings.ACTION_WIRELESS_SETTINGS;

        try {
            Intent i = new Intent(action);
            if (Settings.ACTION_APP_NOTIFICATION_SETTINGS.equals(action)) {
                i.putExtra(Settings.EXTRA_APP_PACKAGE, activity.getPackageName());
            }
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return pack("SUCCESS", "open_settings", "Opened Android Settings (" + s + ").");
        } catch (Exception e) {
            return pack("FAILED", "open_settings", "Could not open Settings: " + e.getMessage());
        }
    }

    private String controlMedia(String command) {
        String cmd = command != null ? command.trim().toLowerCase(Locale.US) : "play_pause";
        AudioManager am = (AudioManager) activity.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) return pack("FAILED", "media_control", "AudioManager unavailable.");

        try {
            if ("volume_up".equals(cmd)) {
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
                return pack("SUCCESS", "media_control", "Media volume increased.");
            }
            if ("volume_down".equals(cmd)) {
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
                return pack("SUCCESS", "media_control", "Media volume decreased.");
            }
            if ("mute".equals(cmd)) {
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
                return pack("SUCCESS", "media_control", "Media audio muted.");
            }

            int keyCode = KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE;
            if ("play".equals(cmd) || "resume".equals(cmd)) keyCode = KeyEvent.KEYCODE_MEDIA_PLAY;
            else if ("pause".equals(cmd) || "stop".equals(cmd)) keyCode = KeyEvent.KEYCODE_MEDIA_PAUSE;
            else if ("next".equals(cmd) || "skip".equals(cmd)) keyCode = KeyEvent.KEYCODE_MEDIA_NEXT;
            else if ("previous".equals(cmd) || "prev".equals(cmd)) keyCode = KeyEvent.KEYCODE_MEDIA_PREVIOUS;

            am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, keyCode));
            am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, keyCode));
            return pack("SUCCESS", "media_control", "Dispatched media command: " + cmd);
        } catch (Exception e) {
            return pack("FAILED", "media_control", "Media action failed: " + e.getMessage());
        }
    }

    private String openYouTube(String query) {
        String q = query != null ? query.trim() : "";
        String url = q.isEmpty() ? "https://www.youtube.com" : "https://www.youtube.com/results?search_query=" + Uri.encode(q);
        try {
            Intent yt = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            yt.setPackage("com.google.android.youtube");
            yt.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (yt.resolveActivity(activity.getPackageManager()) != null) {
                activity.startActivity(yt);
                return pack("SUCCESS", q.isEmpty() ? "open_youtube" : "search_youtube",
                    q.isEmpty() ? "Opened YouTube." : "Opened YouTube search for: " + q);
            }
        } catch (Exception ignored) {}
        return openUrl(url, q.isEmpty() ? "YouTube" : "YouTube: " + q);
    }

    private String openCalculatorApp() {
        try {
            Intent i = Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_CALCULATOR);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return pack("SUCCESS", "open_calculator", "Opened Calculator.");
        } catch (Exception e) {
            PackageManager pm = activity.getPackageManager();
            for (String p : new String[]{"com.google.android.calculator", "com.android.calculator2", "com.coloros.calculator", "com.oneplus.calculator"}) {
                Intent l = pm.getLaunchIntentForPackage(p);
                if (l != null) { l.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK); activity.startActivity(l); return pack("SUCCESS", "open_calculator", "Opened Calculator."); }
            }
            return pack("FAILED", "open_calculator", "Calculator app unavailable: " + e.getMessage());
        }
    }

    private String openCameraApp() {
        try {
            Intent i = new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (i.resolveActivity(activity.getPackageManager()) != null) {
                activity.startActivity(i);
                return pack("SUCCESS", "open_camera", "Opened Camera.");
            }
        } catch (Exception ignored) {}
        try {
            Intent i2 = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            i2.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i2);
            return pack("SUCCESS", "open_camera", "Opened Camera capture.");
        } catch (Exception e) {
            return pack("FAILED", "open_camera", "Camera unavailable: " + e.getMessage());
        }
    }

    private String openGalleryApp() {
        try {
            Intent i = Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_GALLERY);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return pack("SUCCESS", "open_gallery", "Opened Gallery.");
        } catch (Exception e) {
            try {
                Intent pv = new Intent(Intent.ACTION_VIEW, MediaStore.Images.Media.EXTERNAL_CONTENT_URI);
                pv.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(pv);
                return pack("SUCCESS", "open_gallery", "Opened Photos.");
            } catch (Exception e2) {
                return pack("FAILED", "open_gallery", "Gallery app unavailable: " + e2.getMessage());
            }
        }
    }

    private String openMaps(String query, boolean navigate) {
        String q = query != null ? query.trim() : "";
        try {
            Uri uri;
            if (navigate && !q.isEmpty()) {
                uri = Uri.parse("google.navigation:q=" + Uri.encode(q));
            } else {
                uri = q.isEmpty() ? Uri.parse("geo:0,0") : Uri.parse("geo:0,0?q=" + Uri.encode(q));
            }
            Intent mapIntent = new Intent(Intent.ACTION_VIEW, uri);
            mapIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(mapIntent);
            String act = navigate ? "navigate_maps" : "open_maps";
            return pack("SUCCESS", act, q.isEmpty() ? "Opened Maps." : ((navigate ? "Started navigation to: " : "Opened Maps for: ") + q));
        } catch (Exception e) {
            return openUrl("https://maps.google.com/?q=" + Uri.encode(q), "Google Maps Web");
        }
    }

    private String setTimer(int seconds, String label) {
        try {
            Intent intent = new Intent(AlarmClock.ACTION_SET_TIMER);
            intent.putExtra(AlarmClock.EXTRA_LENGTH, Math.max(1, seconds));
            intent.putExtra(AlarmClock.EXTRA_MESSAGE, label);
            intent.putExtra(AlarmClock.EXTRA_SKIP_UI, false);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return pack("SUCCESS", "set_timer", "Opened Clock timer for " + Math.max(1, seconds) + "s.");
        } catch (Exception e) {
            return pack("FAILED", "set_timer", "Clock timer intent unavailable: " + e.getMessage());
        }
    }

    private String setAlarm(int hour, int minute, String label, String daysRaw) {
        try {
            int h = Math.max(0, Math.min(23, hour));
            int m = Math.max(0, Math.min(59, minute));
            Intent intent = new Intent(AlarmClock.ACTION_SET_ALARM);
            intent.putExtra(AlarmClock.EXTRA_HOUR, h);
            intent.putExtra(AlarmClock.EXTRA_MINUTES, m);
            intent.putExtra(AlarmClock.EXTRA_MESSAGE, (label != null && !label.trim().isEmpty()) ? label.trim() : "Adeet AI Alarm");
            intent.putExtra(AlarmClock.EXTRA_SKIP_UI, false);
            ArrayList<Integer> dayList = parseAlarmDays(daysRaw);
            if (!dayList.isEmpty()) {
                intent.putIntegerArrayListExtra(AlarmClock.EXTRA_DAYS, dayList);
            }
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (intent.resolveActivity(activity.getPackageManager()) == null) {
                return pack("FAILED", "set_alarm", "No Clock app found on device to set alarm.");
            }
            activity.startActivity(intent);
            return pack("SUCCESS", "set_alarm",
                String.format(Locale.US, "Opened Clock alarm for %02d:%02d%s.", h, m, dayList.isEmpty() ? "" : " (repeating)"));
        } catch (Exception e) {
            return pack("FAILED", "set_alarm", "Clock alarm intent unavailable: " + e.getMessage());
        }
    }

    private String dismissOrShowAlarm(String label) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                Intent dismiss = new Intent(AlarmClock.ACTION_DISMISS_ALARM);
                if (label != null && !label.trim().isEmpty()) {
                    dismiss.putExtra(AlarmClock.EXTRA_ALARM_SEARCH_MODE, AlarmClock.ALARM_SEARCH_MODE_LABEL);
                    dismiss.putExtra(AlarmClock.EXTRA_MESSAGE, label.trim());
                } else {
                    dismiss.putExtra(AlarmClock.EXTRA_ALARM_SEARCH_MODE, AlarmClock.ALARM_SEARCH_MODE_NEXT);
                }
                dismiss.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                if (dismiss.resolveActivity(activity.getPackageManager()) != null) {
                    activity.startActivity(dismiss);
                    return pack("SUCCESS", "cancel_alarm", "Sent alarm dismiss request to Clock app.");
                }
            }
            return showAlarms();
        } catch (Exception e) {
            return pack("FAILED", "cancel_alarm", "Could not dismiss alarm: " + e.getMessage());
        }
    }

    private String snoozeAlarm(int minutes) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                Intent snooze = new Intent(AlarmClock.ACTION_SNOOZE_ALARM);
                snooze.putExtra(AlarmClock.EXTRA_ALARM_SNOOZE_DURATION, Math.max(1, Math.min(60, minutes)));
                snooze.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                if (snooze.resolveActivity(activity.getPackageManager()) != null) {
                    activity.startActivity(snooze);
                    return pack("SUCCESS", "snooze_alarm", "Snoozed active alarm for " + minutes + " minutes.");
                }
            }
            return pack("FAILED", "snooze_alarm", "Snooze intent requires an active ringing alarm supported by Clock app.");
        } catch (Exception e) {
            return pack("FAILED", "snooze_alarm", "Could not snooze alarm: " + e.getMessage());
        }
    }

    private String showAlarms() {
        try {
            Intent i = new Intent(AlarmClock.ACTION_SHOW_ALARMS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return pack("SUCCESS", "show_alarms", "Opened Clock alarms list.");
        } catch (Exception e) {
            return pack("FAILED", "show_alarms", "Could not open Clock alarms: " + e.getMessage());
        }
    }

    private String showTimers() {
        try {
            Intent i = new Intent(Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ? AlarmClock.ACTION_SHOW_TIMERS : AlarmClock.ACTION_SHOW_ALARMS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(i);
            return pack("SUCCESS", "show_timers", "Opened Clock timers list.");
        } catch (Exception e) {
            return pack("FAILED", "show_timers", "Could not open Clock timers: " + e.getMessage());
        }
    }

    private String scheduleLocalReminder(String title, String body, int delayMinutes, long explicitTriggerMs) {
        try {
            long now = System.currentTimeMillis();
            long triggerAt = (explicitTriggerMs > now) ? explicitTriggerMs : (now + Math.max(1, delayMinutes) * 60000L);
            String cleanTitle = (title != null && !title.trim().isEmpty()) ? title.trim() : "Adeet AI Reminder";
            String cleanBody = (body != null && !body.trim().isEmpty()) ? body.trim() : cleanTitle;

            AlarmManager am = (AlarmManager) activity.getSystemService(Context.ALARM_SERVICE);
            if (am == null) {
                return pack("FAILED", "schedule_reminder", "Android AlarmManager unavailable.");
            }
            int reqId = (int) ((triggerAt / 1000L) & 0x7FFFF);
            Intent i = new Intent(activity, ScheduledReminderReceiver.class);
            i.putExtra("title", cleanTitle);
            i.putExtra("body", cleanBody);
            i.putExtra("notif_id", reqId);
            int flags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                ? PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                : PendingIntent.FLAG_UPDATE_CURRENT;
            PendingIntent pi = PendingIntent.getBroadcast(activity, reqId, i, flags);

            boolean exactUsed = false;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                if (am.canScheduleExactAlarms()) {
                    am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi);
                    exactUsed = true;
                } else {
                    am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi);
                }
            } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi);
                exactUsed = true;
            } else {
                am.set(AlarmManager.RTC_WAKEUP, triggerAt, pi);
                exactUsed = true;
            }

            if (db != null) {
                db.upsertMemoryFact("reminder", cleanTitle + " (" + new java.util.Date(triggerAt).toString() + ")");
            }
            String whenStr = new java.text.SimpleDateFormat("hh:mm a, MMM d", Locale.getDefault()).format(new java.util.Date(triggerAt));
            return pack("SUCCESS", "schedule_reminder",
                "Reminder scheduled for " + whenStr + (exactUsed ? " (exact alarm)." : " (battery-saver inexact window; allow Exact Alarms for second-level timing)."));
        } catch (Exception e) {
            return pack("FAILED", "schedule_reminder", "Failed to schedule reminder: " + e.getMessage());
        }
    }

    private String createCalendarEvent(String title, String description, String location, long startMs, long endMs, String attendees) {
        try {
            long begin = startMs > 0 ? startMs : (System.currentTimeMillis() + 3600000L);
            long end = (endMs > begin) ? endMs : (begin + 1800000L);
            Intent intent = new Intent(Intent.ACTION_INSERT)
                .setData(CalendarContract.Events.CONTENT_URI)
                .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, begin)
                .putExtra(CalendarContract.EXTRA_EVENT_END_TIME, end)
                .putExtra(CalendarContract.Events.TITLE, (title != null && !title.trim().isEmpty()) ? title.trim() : "Adeet AI Event")
                .putExtra(CalendarContract.Events.DESCRIPTION, description != null ? description : "")
                .putExtra(CalendarContract.Events.EVENT_LOCATION, location != null ? location : "");
            if (attendees != null && !attendees.trim().isEmpty()) {
                intent.putExtra(Intent.EXTRA_EMAIL, attendees.trim());
            }
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return pack("SUCCESS", "create_calendar_event", "Opened Calendar event composer for \"" + title + "\".");
        } catch (Exception e) {
            return pack("FAILED", "create_calendar_event", "Calendar app intent unavailable: " + e.getMessage());
        }
    }

    private static ArrayList<Integer> parseAlarmDays(String raw) {
        ArrayList<Integer> list = new ArrayList<Integer>();
        if (raw == null || raw.trim().isEmpty()) return list;
        String low = raw.toLowerCase(Locale.US);
        if (low.contains("sun")) list.add(Calendar.SUNDAY);
        if (low.contains("mon")) list.add(Calendar.MONDAY);
        if (low.contains("tue")) list.add(Calendar.TUESDAY);
        if (low.contains("wed")) list.add(Calendar.WEDNESDAY);
        if (low.contains("thu")) list.add(Calendar.THURSDAY);
        if (low.contains("fri")) list.add(Calendar.FRIDAY);
        if (low.contains("sat")) list.add(Calendar.SATURDAY);
        if (low.contains("weekday")) {
            list.clear();
            list.add(Calendar.MONDAY); list.add(Calendar.TUESDAY); list.add(Calendar.WEDNESDAY);
            list.add(Calendar.THURSDAY); list.add(Calendar.FRIDAY);
        } else if (low.contains("everyday") || low.contains("daily")) {
            list.clear();
            list.add(Calendar.SUNDAY); list.add(Calendar.MONDAY); list.add(Calendar.TUESDAY);
            list.add(Calendar.WEDNESDAY); list.add(Calendar.THURSDAY); list.add(Calendar.FRIDAY);
            list.add(Calendar.SATURDAY);
        }
        return list;
    }

    private String saveLocalNoteOrReminder(String title, String content) {
        String text = (title != null && !title.isEmpty() ? title + ": " : "") + (content != null ? content : "");
        if (db != null) {
            db.upsertMemoryFact("note", text.trim());
        }
        return pack("SUCCESS", "create_note", "Saved note to local Adeet AI memory: " + text.trim());
    }

    private String openDownloadsFolder() {
        try {
            Intent intent = new Intent(DownloadManager.ACTION_VIEW_DOWNLOADS);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
            return pack("SUCCESS", "open_downloads", "Opened Android Downloads viewer.");
        } catch (Exception e) {
            return pack("FAILED", "open_downloads", "Downloads viewer unavailable: " + e.getMessage());
        }
    }

    public String discoverInstalledAppsJson() {
        JSONArray arr = new JSONArray();
        try {
            PackageManager pm = activity.getPackageManager();
            Intent mainIntent = new Intent(Intent.ACTION_MAIN, null);
            mainIntent.addCategory(Intent.CATEGORY_LAUNCHER);
            List<ResolveInfo> resolved = pm.queryIntentActivities(mainIntent, 0);
            java.util.Set<String> seen = new java.util.HashSet<>();
            for (ResolveInfo ri : resolved) {
                if (ri.activityInfo == null) continue;
                String pkg = ri.activityInfo.packageName;
                if (pkg == null || seen.contains(pkg)) continue;
                seen.add(pkg);
                JSONObject o = new JSONObject();
                o.put("package", pkg);
                CharSequence lbl = ri.loadLabel(pm);
                o.put("label", lbl != null ? lbl.toString() : pkg);
                arr.put(o);
            }
        } catch (Exception ignored) {}
        return arr.toString();
    }

    private static String pack(String status, String action, String message) {
        try {
            JSONObject obj = new JSONObject();
            obj.put("status", status);
            obj.put("action", action);
            obj.put("message", message);
            return obj.toString();
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"action\":\"" + action + "\",\"message\":\"JSON serialization error\"}";
        }
    }
}
