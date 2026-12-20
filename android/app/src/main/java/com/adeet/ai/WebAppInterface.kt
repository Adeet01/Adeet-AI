package com.adeet.ai

import android.app.Activity
import android.content.Context
import android.content.SharedPreferences
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.webkit.JavascriptInterface
import android.widget.Toast
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import org.json.JSONObject

class WebAppInterface(private val activity: Activity) {

    private val prefs: SharedPreferences =
        activity.getSharedPreferences("adeet_ai_prefs", Context.MODE_PRIVATE)

    @JavascriptInterface
    fun getBackendUrl(): String {
        return prefs.getString("backend_url", "") ?: ""
    }

    @JavascriptInterface
    fun setBackendUrl(url: String) {
        prefs.edit().putString("backend_url", url.trim()).apply()
    }

    @JavascriptInterface
    fun saveSessionToken(token: String) {
        prefs.edit().putString("auth_token", token.trim()).apply()
    }

    @JavascriptInterface
    fun getSessionToken(): String {
        return prefs.getString("auth_token", "") ?: ""
    }

    @JavascriptInterface
    fun vibrate(milliseconds: Long) {
        val vibrator = activity.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            vibrator?.vibrate(VibrationEffect.createOneShot(milliseconds, VibrationEffect.DEFAULT_AMPLITUDE))
        } else {
            @Suppress("DEPRECATION")
            vibrator?.vibrate(milliseconds)
        }
    }

    @JavascriptInterface
    fun showToast(message: String) {
        activity.runOnUiThread {
            Toast.makeText(activity, message, Toast.LENGTH_SHORT).show()
        }
    }

    @JavascriptInterface
    fun notify(title: String, message: String) {
        try {
            val builder = NotificationCompat.Builder(activity, AdeetApplication.CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle(title)
                .setContentText(message)
                .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                .setAutoCancel(true)

            val notificationManager = NotificationManagerCompat.from(activity)
            notificationManager.notify(System.currentTimeMillis().toInt(), builder.build())
        } catch (_: SecurityException) {}
    }

    @JavascriptInterface
    fun getSystemMetrics(): String {
        val rt = Runtime.getRuntime()
        val totalMemMb = rt.totalMemory() / (1024 * 1024)
        val freeMemMb = rt.freeMemory() / (1024 * 1024)
        val usedMemMb = totalMemMb - freeMemMb
        val obj = JSONObject()
        obj.put("ram_used_mb", usedMemMb)
        obj.put("ram_total_mb", totalMemMb)
        obj.put("platform", "Android")
        obj.put("os_version", Build.VERSION.RELEASE)
        return obj.toString()
    }
}
