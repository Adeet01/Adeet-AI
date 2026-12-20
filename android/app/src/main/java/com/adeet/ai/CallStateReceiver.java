package com.adeet.ai;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.ContactsContract;
import android.telephony.TelephonyManager;

/**
 * Listens for Android PHONE_STATE broadcasts when READ_PHONE_STATE is granted,
 * safely promoting CallAssistantService via foreground shortService if invoked from background,
 * and never answering any call automatically.
 */
public class CallStateReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        if (!TelephonyManager.ACTION_PHONE_STATE_CHANGED.equals(intent.getAction())) return;

        SharedPreferences prefs = context.getSharedPreferences("adeet_ai_prefs", Context.MODE_PRIVATE);
        if (!prefs.getBoolean("call_convo_enabled", false) && !prefs.getBoolean("call_recording_pref", false)) {
            return;
        }

        String state = intent.getStringExtra(TelephonyManager.EXTRA_STATE);
        String rawNumber = intent.getStringExtra(TelephonyManager.EXTRA_INCOMING_NUMBER);
        String cleanNumber = rawNumber != null ? rawNumber.trim() : "";
        String contactName = lookupContactName(context, cleanNumber);
        String callerLabel = !contactName.isEmpty() ? contactName : (!cleanNumber.isEmpty() ? cleanNumber : "Incoming Call");

        try {
            Intent svc = new Intent(context, CallAssistantService.class);
            svc.putExtra("caller", callerLabel);
            svc.putExtra("caller_number", cleanNumber);
            svc.putExtra("call_source", "SIM Call");
            svc.putExtra("is_voip", false);

            if (TelephonyManager.EXTRA_STATE_RINGING.equals(state)) {
                svc.setAction(CallAssistantService.ACTION_PHONE_RINGING);
                startCallServiceSafely(context, svc, true);
            } else if (TelephonyManager.EXTRA_STATE_OFFHOOK.equals(state)) {
                svc.setAction(CallAssistantService.ACTION_PHONE_OFFHOOK);
                startCallServiceSafely(context, svc, false);
            } else if (TelephonyManager.EXTRA_STATE_IDLE.equals(state)) {
                svc.setAction(CallAssistantService.ACTION_PHONE_IDLE);
                startCallServiceSafely(context, svc, false);
            }
        } catch (Exception ignored) {}
    }

    public static void startCallServiceSafely(Context ctx, Intent svc, boolean allowFgsFallback) {
        try {
            ctx.startService(svc);
        } catch (Exception bgEx) {
            if (allowFgsFallback && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                try {
                    svc.putExtra("is_fgs", true);
                    ctx.startForegroundService(svc);
                } catch (Exception ignored) {}
            }
        }
    }

    public static String lookupContactName(Context ctx, String number) {
        if (ctx == null || number == null || number.trim().isEmpty()) return "";
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
                ctx.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
                return "";
            }
            Uri lookupUri = Uri.withAppendedPath(ContactsContract.PhoneLookup.CONTENT_FILTER_URI, Uri.encode(number));
            Cursor c = ctx.getContentResolver().query(lookupUri, new String[]{ContactsContract.PhoneLookup.DISPLAY_NAME}, null, null, null);
            if (c != null) {
                try {
                    if (c.moveToFirst()) {
                        String name = c.getString(0);
                        if (name != null && !name.trim().isEmpty()) return name.trim();
                    }
                } finally {
                    c.close();
                }
            }
        } catch (Exception ignored) {}
        return "";
    }
}
