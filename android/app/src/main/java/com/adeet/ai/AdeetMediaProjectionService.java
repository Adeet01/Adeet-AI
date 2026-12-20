package com.adeet.ai;

import android.app.Activity;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.view.WindowManager;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.ByteBuffer;

/**
 * Authorized Ephemeral Screenshot Service via Android MediaProjection.
 * - Requires user consent via MediaProjectionManager.createScreenCaptureIntent().
 * - Preserves mandatory Android persistent system capture notification + Emergency Stop action.
 * - Avoids locked, password, and OTP screens and respects Android FLAG_SECURE surfaces.
 * - Captures ONLY internally for temporary task reasoning, NEVER displays screenshots/annotations
 *   to the user, maintains ZERO screenshot history, and deletes temp bytes immediately post-capture.
 */
public class AdeetMediaProjectionService extends Service {

    public static final String ACTION_INIT_PROJECTION = "com.adeet.ai.ACTION_INIT_PROJECTION";
    public static final String ACTION_CAPTURE_INTERNAL = "com.adeet.ai.ACTION_CAPTURE_INTERNAL";
    public static final String ACTION_STOP_CAPTURE = "com.adeet.ai.ACTION_STOP_CAPTURE";

    private static final String CHANNEL_ID = "adeet_capture_indicator_v1";
    private static final int NOTIF_ID = 4601;

    private static volatile MediaProjection mediaProjection;
    private static volatile InternalVisionConsumer internalConsumer;
    private final Handler handler = new Handler(Looper.getMainLooper());

    public interface InternalVisionConsumer {
        void onInternalScreenCaptured(byte[] ephemeralJpegBytes, String ownerKey, String taskId);
        void onCaptureSkippedOrFailed(String reason);
    }

    public static void setInternalVisionConsumer(InternalVisionConsumer consumer) {
        internalConsumer = consumer;
    }

    public static boolean hasActiveConsent() {
        return mediaProjection != null;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        ensureChannel();
    }

    private void ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "Adeet Screen Understanding", NotificationManager.IMPORTANCE_LOW);
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private Notification buildIndicatorNotification() {
        Intent stopIntent = new Intent(this, EmergencyStopReceiver.class);
        stopIntent.setAction(EmergencyStopReceiver.ACTION_EMERGENCY_STOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? PendingIntent.FLAG_IMMUTABLE : 0);
        PendingIntent stopPi = PendingIntent.getBroadcast(this, 462, stopIntent, flags);

        Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        return b.setSmallIcon(R.drawable.ic_stat_adeet)
                .setContentTitle("Adeet Visual Task Active")
                .setContentText("Screen capture active temporarily for authorized automation")
                .setOngoing(true)
                .addAction(android.R.drawable.ic_menu_close_clear_cancel, "Emergency Stop", stopPi)
                .build();
    }

    private void startForegroundWithProjectionType() {
        Notification n = buildIndicatorNotification();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        } else {
            startForeground(NOTIF_ID, n);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) return START_NOT_STICKY;
        String action = intent.getAction();
        if (ACTION_STOP_CAPTURE.equals(action)) {
            releaseProjection();
            stopForeground(true);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (ACTION_INIT_PROJECTION.equals(action)) {
            startForegroundWithProjectionType();
            int resCode = intent.getIntExtra("resultCode", Activity.RESULT_CANCELED);
            Intent resData = intent.getParcelableExtra("resultData");
            if (resCode == Activity.RESULT_OK && resData != null) {
                MediaProjectionManager mpm = (MediaProjectionManager) getSystemService(Context.MEDIA_PROJECTION_SERVICE);
                if (mpm != null) {
                    releaseProjection();
                    mediaProjection = mpm.getMediaProjection(resCode, resData);
                }
            }
            return START_NOT_STICKY;
        }
        if (ACTION_CAPTURE_INTERNAL.equals(action)) {
            final String ownerKey = intent.getStringExtra("ownerKey");
            final String taskId = intent.getStringExtra("taskId");
            performEphemeralCapture(ownerKey, taskId);
        }
        return START_NOT_STICKY;
    }

    private void performEphemeralCapture(final String ownerKey, final String taskId) {
        if (mediaProjection == null) {
            if (internalConsumer != null) internalConsumer.onCaptureSkippedOrFailed("MEDIAPROJECTION_CONSENT_REQUIRED");
            return;
        }
        try {
            KeyguardManager km = (KeyguardManager) getSystemService(Context.KEYGUARD_SERVICE);
            if (km != null && km.isKeyguardLocked()) {
                if (internalConsumer != null) internalConsumer.onCaptureSkippedOrFailed("PAUSED_DEVICE_LOCKED");
                return;
            }
        } catch (Exception ignored) {}

        AdeetAccessibilityService acc = AdeetAccessibilityService.getInstance();
        if (acc != null && acc.hasSensitiveAuthScreen()) {
            if (internalConsumer != null) internalConsumer.onCaptureSkippedOrFailed("PAUSED_SENSITIVE_SCREEN");
            return;
        }

        DisplayMetrics dm = new DisplayMetrics();
        WindowManager wm = (WindowManager) getSystemService(Context.WINDOW_SERVICE);
        if (wm != null && wm.getDefaultDisplay() != null) {
            wm.getDefaultDisplay().getRealMetrics(dm);
        } else {
            dm.widthPixels = 720;
            dm.heightPixels = 1280;
            dm.densityDpi = 320;
        }
        final int w = Math.max(360, dm.widthPixels / 2);
        final int h = Math.max(640, dm.heightPixels / 2);

        final ImageReader reader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 2);
        final VirtualDisplay vDisplay = mediaProjection.createVirtualDisplay(
                "AdeetEphemeralScreen", w, h, dm.densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.getSurface(), null, handler);

        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                File tmp = null;
                Image img = null;
                Bitmap bmp = null;
                try {
                    img = reader.acquireLatestImage();
                    if (img == null) {
                        if (internalConsumer != null) internalConsumer.onCaptureSkippedOrFailed("NO_FRAME_AVAILABLE");
                        return;
                    }
                    Image.Plane[] planes = img.getPlanes();
                    ByteBuffer buf = planes[0].getBuffer();
                    int pixelStride = planes[0].getPixelStride();
                    int rowStride = planes[0].getRowStride();
                    int rowPadding = rowStride - pixelStride * w;
                    bmp = Bitmap.createBitmap(w + rowPadding / pixelStride, h, Bitmap.Config.ARGB_8888);
                    bmp.copyPixelsFromBuffer(buf);

                    tmp = File.createTempFile("adeet_ephem_", ".jpg", getCacheDir());
                    ByteArrayOutputStream baos = new ByteArrayOutputStream();
                    Bitmap cropped = Bitmap.createBitmap(bmp, 0, 0, w, h);
                    cropped.compress(Bitmap.CompressFormat.JPEG, 70, baos);
                    byte[] bytes = baos.toByteArray();
                    try (FileOutputStream fos = new FileOutputStream(tmp)) {
                        fos.write(bytes);
                    }
                    if (internalConsumer != null) {
                        internalConsumer.onInternalScreenCaptured(bytes, ownerKey != null ? ownerKey : "", taskId != null ? taskId : "");
                    }
                } catch (Exception e) {
                    if (internalConsumer != null) internalConsumer.onCaptureSkippedOrFailed("CAPTURE_ERROR");
                } finally {
                    if (img != null) try { img.close(); } catch (Exception ignored) {}
                    if (bmp != null) try { bmp.recycle(); } catch (Exception ignored) {}
                    try { vDisplay.release(); } catch (Exception ignored) {}
                    try { reader.close(); } catch (Exception ignored) {}
                    if (tmp != null && tmp.exists()) {
                        tmp.delete();
                    }
                }
            }
        }, 350);
    }

    private void releaseProjection() {
        if (mediaProjection != null) {
            try { mediaProjection.stop(); } catch (Exception ignored) {}
            mediaProjection = null;
        }
    }

    @Override
    public void onDestroy() {
        releaseProjection();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
