package com.adeet.ai;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.net.Uri;
import android.os.Build;
import android.util.Log;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Privacy-compliant local consent-based call recording manager.
 * Rules enforced:
 * - Recording starts ONLY after BOTH owner approval AND all-party informed consent.
 * - Zero hidden mic capture, zero root/bypass hacks.
 * - Stored strictly locally in app-private CallRecordings directory; never uploaded to cloud.
 * - Auto-deletes expired recordings older than 7 days.
 * - Honestly reports Android/OEM restrictions on two-way VOICE_CALL downlink audio.
 */
public class CallRecordingManager {
    private static final String TAG = "AdeetCallRec";
    public static final long RETENTION_MS = 7L * 24L * 60L * 60L * 1000L;

    private final Context context;
    private MediaRecorder recorder;
    private MediaPlayer player;
    private String playingRecordId = "";
    private boolean recordingActive = false;
    private String activeRecordId = "";
    private String activeAudioPath = "";
    private String activeCallerLabel = "";
    private String activeCaptureScope = "unsupported";
    private long activeStartMs = 0L;

    public CallRecordingManager(Context ctx) {
        this.context = ctx.getApplicationContext();
        cleanupExpiredRecordings();
    }

    public File getPrivateFolder() {
        File ext = context.getExternalFilesDir("CallRecordings");
        File dir = ext != null ? ext : new File(context.getFilesDir(), "CallRecordings");
        if (!dir.exists()) {
            dir.mkdirs();
        }
        return dir;
    }

    public boolean isRecordingActive() {
        return recordingActive;
    }

    public String getActiveCaptureScope() {
        return activeCaptureScope;
    }

    public String getPrivateFolderPath() {
        return getPrivateFolder().getAbsolutePath();
    }

    public boolean isTwoWayCallAudioSupported() {
        // Standard Android 10-16 third-party apps lack privileged CAPTURE_AUDIO_OUTPUT / Dialer HAL access
        return context.checkSelfPermission("android.permission.CAPTURE_AUDIO_OUTPUT") == PackageManager.PERMISSION_GRANTED;
    }

    public synchronized JSONObject startConsentRecording(boolean ownerApproved, boolean allPartiesConsented, String callerLabel) {
        JSONObject res = new JSONObject();
        try {
            if (!ownerApproved || !allPartiesConsented) {
                res.put("ok", false);
                res.put("error", "Recording requires both owner approval and explicit all-party consent.");
                return res;
            }
            if (recordingActive) {
                res.put("ok", true);
                res.put("recordId", activeRecordId);
                res.put("path", activeAudioPath);
                res.put("captureScope", activeCaptureScope);
                return res;
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                && context.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                res.put("ok", false);
                res.put("error", "Microphone permission denied. Cannot start consented call recording.");
                return res;
            }

            cleanupExpiredRecordings();
            long now = System.currentTimeMillis();
            activeRecordId = "call_" + now;
            activeCallerLabel = (callerLabel != null && !callerLabel.trim().isEmpty()) ? callerLabel.trim() : "Incoming Call";
            activeStartMs = now;
            File outFile = new File(getPrivateFolder(), activeRecordId + ".m4a");
            activeAudioPath = outFile.getAbsolutePath();

            boolean twoWay = isTwoWayCallAudioSupported();
            activeCaptureScope = twoWay ? "two_way" : "near_end_only";

            try {
                recorder = new MediaRecorder();
                recorder.setAudioSource(twoWay ? MediaRecorder.AudioSource.VOICE_CALL : MediaRecorder.AudioSource.VOICE_COMMUNICATION);
                recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
                recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
                recorder.setAudioSamplingRate(16000);
                recorder.setAudioEncodingBitRate(64000);
                recorder.setOutputFile(activeAudioPath);
                recorder.prepare();
                recorder.start();
                recordingActive = true;

                res.put("ok", true);
                res.put("recordId", activeRecordId);
                res.put("path", activeAudioPath);
                res.put("captureScope", activeCaptureScope);
                res.put("limitationNote", twoWay
                    ? ""
                    : "Android restricts third-party two-way downlink call recording. Recording captures your local microphone cleanly with consent; remote audio may be limited by Android/carrier HAL. Consent-based call notes & summary are enabled.");
            } catch (Exception recEx) {
                Log.w(TAG, "Call audio capture restricted by Android/OEM", recEx);
                releaseRecorderQuietly();
                activeCaptureScope = "transcript_only";
                recordingActive = false;
                if (outFile.exists()) outFile.delete();
                activeAudioPath = "";
                res.put("ok", false);
                res.put("captureScope", "unsupported");
                res.put("error", "Android/device blocked live call audio capture (" + recEx.getMessage() + "). Use consent-based transcript notes instead.");
            }
        } catch (Exception ignored) {}
        return res;
    }

    public synchronized JSONObject stopRecordingAndSaveRecord(
        String transcriptNotes,
        String summaryJsonStr,
        boolean ownerConsented,
        boolean allPartiesConsented,
        boolean persistImmediately
    ) {
        String savedAudioPath = "";
        long durationMs = activeStartMs > 0L ? Math.max(0L, System.currentTimeMillis() - activeStartMs) : 0L;
        if (recordingActive && recorder != null) {
            try {
                recorder.stop();
                File f = new File(activeAudioPath);
                if (f.exists() && f.length() > 512) {
                    savedAudioPath = activeAudioPath;
                } else {
                    if (f.exists()) f.delete();
                }
            } catch (Exception e) {
                Log.w(TAG, "Recorder stop error", e);
                File f = new File(activeAudioPath);
                if (f.exists()) f.delete();
            }
        }
        releaseRecorderQuietly();
        recordingActive = false;

        long now = System.currentTimeMillis();
        String recId = !activeRecordId.isEmpty() ? activeRecordId : ("call_" + now);
        JSONObject meta = new JSONObject();
        try {
            meta.put("id", recId);
            meta.put("caller", !activeCallerLabel.isEmpty() ? activeCallerLabel : "Phone Call");
            meta.put("createdAt", now);
            meta.put("expiresAt", now + RETENTION_MS);
            meta.put("durationMs", durationMs);
            meta.put("audioPath", savedAudioPath);
            meta.put("captureScope", savedAudioPath.isEmpty() ? "notes_only" : activeCaptureScope);
            meta.put("ownerConsented", ownerConsented);
            meta.put("allPartiesConsented", allPartiesConsented);
            meta.put("transcript", transcriptNotes != null ? transcriptNotes : "");
            if (summaryJsonStr != null && !summaryJsonStr.trim().isEmpty()) {
                meta.put("summary", new JSONObject(summaryJsonStr));
            } else {
                meta.put("summary", new JSONObject());
            }
            if (persistImmediately) {
                saveMetadataRecord(meta);
            }
        } catch (Exception ignored) {}

        activeRecordId = "";
        activeAudioPath = "";
        activeCallerLabel = "";
        activeStartMs = 0L;
        return meta;
    }

    public synchronized boolean saveApprovedCallHistory(String metaJson) {
        try {
            if (metaJson == null || metaJson.trim().isEmpty()) return false;
            JSONObject obj = new JSONObject(metaJson);
            saveMetadataRecord(obj);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    public synchronized void discardPendingAudioFile(String audioPath) {
        if (audioPath != null && !audioPath.trim().isEmpty()) {
            try { new File(audioPath.trim()).delete(); } catch (Exception ignored) {}
        }
    }

    private void releaseRecorderQuietly() {
        if (recorder != null) {
            try { recorder.reset(); } catch (Exception ignored) {}
            try { recorder.release(); } catch (Exception ignored) {}
            recorder = null;
        }
    }

    private File getIndexFile() {
        return new File(getPrivateFolder(), "call_records_index.json");
    }

    private synchronized JSONArray loadIndexArray() {
        File f = getIndexFile();
        if (!f.exists()) return new JSONArray();
        try {
            BufferedReader br = new BufferedReader(new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) sb.append(line);
            br.close();
            return new JSONArray(sb.toString());
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    private synchronized void writeIndexArray(JSONArray arr) {
        try {
            FileOutputStream fos = new FileOutputStream(getIndexFile(), false);
            fos.write(arr.toString().getBytes(StandardCharsets.UTF_8));
            fos.close();
        } catch (Exception ignored) {}
    }

    private synchronized void saveMetadataRecord(JSONObject rec) {
        JSONArray existing = loadIndexArray();
        JSONArray next = new JSONArray();
        next.put(rec);
        String newId = rec.optString("id", "");
        for (int i = 0; i < existing.length(); i++) {
            JSONObject item = existing.optJSONObject(i);
            if (item != null && !newId.equals(item.optString("id", ""))) {
                next.put(item);
            }
        }
        writeIndexArray(next);
        cleanupExpiredRecordings();
    }

    public synchronized int cleanupExpiredRecordings() {
        long now = System.currentTimeMillis();
        JSONArray existing = loadIndexArray();
        JSONArray kept = new JSONArray();
        int deleted = 0;
        for (int i = 0; i < existing.length(); i++) {
            JSONObject item = existing.optJSONObject(i);
            if (item == null) continue;
            long exp = item.optLong("expiresAt", item.optLong("createdAt", now) + RETENTION_MS);
            if (now >= exp) {
                String path = item.optString("audioPath", "");
                if (!path.isEmpty()) {
                    try { new File(path).delete(); } catch (Exception ignored) {}
                }
                deleted++;
            } else {
                kept.put(item);
            }
        }
        if (deleted > 0 || existing.length() != kept.length()) {
            writeIndexArray(kept);
        }
        return deleted;
    }

    public synchronized String listRecordsJson() {
        cleanupExpiredRecordings();
        return loadIndexArray().toString();
    }

    public synchronized boolean deleteRecord(String recordId) {
        if (recordId == null || recordId.isEmpty()) return false;
        JSONArray existing = loadIndexArray();
        JSONArray kept = new JSONArray();
        boolean removed = false;
        for (int i = 0; i < existing.length(); i++) {
            JSONObject item = existing.optJSONObject(i);
            if (item == null) continue;
            if (recordId.equals(item.optString("id", ""))) {
                String path = item.optString("audioPath", "");
                if (!path.isEmpty()) {
                    try { new File(path).delete(); } catch (Exception ignored) {}
                }
                removed = true;
            } else {
                kept.put(item);
            }
        }
        writeIndexArray(kept);
        return removed;
    }

    public synchronized void clearAllRecords() {
        JSONArray existing = loadIndexArray();
        for (int i = 0; i < existing.length(); i++) {
            JSONObject item = existing.optJSONObject(i);
            if (item != null) {
                String path = item.optString("audioPath", "");
                if (!path.isEmpty()) {
                    try { new File(path).delete(); } catch (Exception ignored) {}
                }
            }
        }
        writeIndexArray(new JSONArray());
    }

    public synchronized boolean openAudioRecord(String recordId) {
        if (player != null) {
            boolean same = recordId != null && recordId.equals(playingRecordId);
            try { player.stop(); } catch (Exception ignored) {}
            try { player.release(); } catch (Exception ignored) {}
            player = null;
            playingRecordId = "";
            if (same) return true;
        }
        JSONArray existing = loadIndexArray();
        for (int i = 0; i < existing.length(); i++) {
            JSONObject item = existing.optJSONObject(i);
            if (item != null && recordId.equals(item.optString("id", ""))) {
                String path = item.optString("audioPath", "");
                if (!path.isEmpty()) {
                    File f = new File(path);
                    if (f.exists() && f.length() > 0) {
                        try {
                            player = new MediaPlayer();
                            player.setDataSource(f.getAbsolutePath());
                            player.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                                @Override public void onCompletion(MediaPlayer mp) {
                                    playingRecordId = "";
                                    try { mp.release(); } catch (Exception ignored) {}
                                    player = null;
                                }
                            });
                            player.prepare();
                            player.start();
                            playingRecordId = recordId;
                            return true;
                        } catch (Exception ignored) {
                            if (player != null) { try { player.release(); } catch (Exception e2) {} player = null; }
                        }
                    }
                }
            }
        }
        return false;
    }
}
