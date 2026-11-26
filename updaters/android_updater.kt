package ai.adeet.assistant.updater

import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Build
import android.os.Environment
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * ADEET AI — ANDROID IN-APP UPDATER
 * Authoritative, non-silent APK update checker with SHA-256 verification
 * and standard Android PackageInstaller flow via FileProvider.
 */
class AndroidUpdater(private val context: Context, private val currentVersion: String = "1.0.0") {

    private val updateServer = "https://adeetai.netlify.app"

    interface UpdateCallback {
        fun onUpdateAvailable(latestVersion: String, releaseNotes: String, downloadUrl: String, sha256: String, isMandatory: Boolean)
        fun onUpToDate()
        fun onError(error: String)
    }

    fun checkForUpdates(callback: UpdateCallback) {
        Thread {
            try {
                val urlString = "$updateServer/api/updates/latest?platform=android&arch=arm64&version=$currentVersion"
                val url = URL(urlString)
                val conn = url.openConnection() as HttpURLConnection
                conn.requestMethod = "GET"
                conn.connectTimeout = 10000
                conn.readTimeout = 10000

                if (conn.responseCode == 200) {
                    val response = conn.inputStream.bufferedReader().use { it.readText() }
                    val json = JSONObject(response)

                    if (json.optBoolean("available", false)) {
                        callback.onUpdateAvailable(
                            latestVersion = json.getString("latest_version"),
                            releaseNotes = json.optString("release_notes", "Bug fixes and improvements."),
                            downloadUrl = json.getString("download_url"),
                            sha256 = json.getString("sha256"),
                            isMandatory = json.optBoolean("mandatory", false)
                        )
                    } else {
                        callback.onUpToDate()
                    }
                } else {
                    callback.onError("Server returned HTTP ${conn.responseCode}")
                }
            } catch (e: Exception) {
                callback.onError(e.message ?: "Failed to check for updates")
            }
        }.start()
    }

    fun downloadAndPromptInstall(downloadUrl: String, expectedSha256: String, version: String) {
        val fullUrl = if (downloadUrl.startsWith("/")) "$updateServer$downloadUrl" else downloadUrl
        val fileName = "Adeet-AI-v$version.apk"
        val destinationFile = File(context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), fileName)

        if (destinationFile.exists()) {
            destinationFile.delete()
        }

        val request = DownloadManager.Request(Uri.parse(fullUrl)).apply {
            setTitle("Adeet AI Update v$version")
            setDescription("Downloading verified package...")
            setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            setDestinationUri(Uri.fromFile(destinationFile))
        }

        val manager = context.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        val downloadId = manager.enqueue(request)

        val onComplete = object : BroadcastReceiver() {
            override fun onReceive(ctxt: Context, intent: Intent) {
                val id = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1)
                if (id == downloadId) {
                    context.unregisterReceiver(this)
                    // Verify SHA-256
                    val computedHash = computeFileSha256(destinationFile)
                    if (computedHash.equals(expectedSha256, ignoreCase = true)) {
                        promptApkInstallation(destinationFile)
                    } else {
                        destinationFile.delete()
                    }
                }
            }
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            context.registerReceiver(onComplete, IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE), Context.RECEIVER_NOT_EXPORTED)
        } else {
            context.registerReceiver(onComplete, IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE))
        }
    }

    private fun promptApkInstallation(apkFile: File) {
        val contentUri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", apkFile)
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(contentUri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(installIntent)
    }

    private fun computeFileSha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        FileInputStream(file).use { fis ->
            val buffer = ByteArray(8192)
            var bytesRead: Int
            while (fis.read(buffer).also { bytesRead = it } != -1) {
                digest.update(buffer, 0, bytesRead)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }
}
