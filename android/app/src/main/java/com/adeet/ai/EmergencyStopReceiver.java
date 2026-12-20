package com.adeet.ai;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * Receives Emergency Stop clicks from Android Task / MediaProjection / Overlay notifications.
 * Immediately stops active automation, mic/wakeword listening, and active speech output.
 */
public class EmergencyStopReceiver extends BroadcastReceiver {
    public static final String ACTION_EMERGENCY_STOP = "com.adeet.ai.ACTION_EMERGENCY_STOP";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || !ACTION_EMERGENCY_STOP.equals(intent.getAction())) return;
        AdeetAccessibilityService.triggerEmergencyStop();
        AdeetTaskEngine.getInstance(context).emergencyStopAll();
        try {
            Intent ww = new Intent(context, WakeWordService.class);
            ww.setAction(WakeWordService.ACTION_STOP);
            context.startService(ww);
        } catch (Exception ignored) {}
        try {
            Intent ov = new Intent(context, FloatingOverlayService.class);
            ov.setAction(FloatingOverlayService.ACTION_UPDATE);
            ov.putExtra("state", "Interrupted");
            ov.putExtra("text", "Emergency stopped.");
            context.startService(ov);
        } catch (Exception ignored) {}
        try {
            Intent mp = new Intent(context, AdeetMediaProjectionService.class);
            mp.setAction(AdeetMediaProjectionService.ACTION_STOP_CAPTURE);
            context.startService(mp);
        } catch (Exception ignored) {}
    }
}
