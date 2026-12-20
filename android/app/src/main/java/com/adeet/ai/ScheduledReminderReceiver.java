package com.adeet.ai;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/**
 * Delivers local scheduled reminders created by Adeet AI via AlarmManager.
 */
public class ScheduledReminderReceiver extends BroadcastReceiver {
    public static final String CHANNEL_ID = "adeet_reminders_channel";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        String title = intent.getStringExtra("title");
        String body = intent.getStringExtra("body");
        int notifId = intent.getIntExtra("notif_id", (int) (System.currentTimeMillis() & 0x7FFF));
        if (title == null || title.trim().isEmpty()) title = "Adeet AI Reminder";
        if (body == null || body.trim().isEmpty()) body = "Scheduled reminder due now.";

        try {
            NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && nm.getNotificationChannel(CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "Adeet AI Reminders", NotificationManager.IMPORTANCE_HIGH);
                ch.setDescription("User-requested local alarms & reminders from Adeet AI.");
                nm.createNotificationChannel(ch);
            }
            Intent openI = new Intent(context, MainActivity.class);
            openI.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            int flags = Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                ? PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
                : PendingIntent.FLAG_UPDATE_CURRENT;
            PendingIntent pi = PendingIntent.getActivity(context, notifId, openI, flags);

            Notification.Builder b = (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                ? new Notification.Builder(context, CHANNEL_ID)
                : new Notification.Builder(context);
            b.setContentTitle(title)
                .setContentText(body)
                .setSmallIcon(R.drawable.ic_stat_adeet)
                .setAutoCancel(true)
                .setContentIntent(pi);
            nm.notify(notifId, b.build());
        } catch (Exception ignored) {}
    }
}
