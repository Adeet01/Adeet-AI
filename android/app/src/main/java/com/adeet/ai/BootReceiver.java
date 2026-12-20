package com.adeet.ai;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

/**
 * Handles BOOT_COMPLETED and package updates cleanly under Android 14-16 rules:
 * Never starts a foreground microphone service silently after reboot; instead posts
 * a visible notification inviting the user to resume "Hey Adeet" with one tap.
 */
public class BootReceiver extends BroadcastReceiver {
    private static final String CHANNEL_ID = "adeet_wakeword_channel";
    private static final int REBOOT_NOTIF_ID = 7702;

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        String act = intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(act) && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(act)) {
            return;
        }
        SharedPreferences prefs = context.getSharedPreferences("adeet_ai_prefs", Context.MODE_PRIVATE);
        if (!prefs.getBoolean("wake_word_enabled", false)) {
            return;
        }

        try {
            NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && nm.getNotificationChannel(CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID,
                    "Hey Adeet Voice Listener",
                    NotificationManager.IMPORTANCE_LOW
                );
                ch.setDescription("Visible notifications for Hey Adeet voice listening status.");
                nm.createNotificationChannel(ch);
            }

            int piFlags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                ? PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                : PendingIntent.FLAG_UPDATE_CURRENT;

            Intent startUi = new Intent(context, MainActivity.class);
            startUi.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startUi.putExtra("start_wake_after_boot", true);
            PendingIntent startPi = PendingIntent.getActivity(context, 71, startUi, piFlags);

            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(context, CHANNEL_ID)
                : new Notification.Builder(context);
            b.setContentTitle("Resume \"Hey Adeet\" Listening?")
                .setContentText("Android paused background mic after restart. Tap Start to resume voice wake-word.")
                .setSmallIcon(R.drawable.ic_stat_adeet)
                .setAutoCancel(true)
                .setContentIntent(startPi);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.KITKAT_WATCH) {
                b.addAction(0, "Start Listening", startPi);
            }
            nm.notify(REBOOT_NOTIF_ID, b.build());
        } catch (Exception ignored) {}
    }
}
