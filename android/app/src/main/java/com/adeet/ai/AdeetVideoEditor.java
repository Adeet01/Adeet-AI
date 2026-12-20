package com.adeet.ai;

import android.content.Context;
import android.graphics.Bitmap;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMetadataRetriever;
import android.media.MediaMuxer;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.ByteBuffer;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Native Android Video Editor powered by stock MediaExtractor + MediaMuxer + MediaMetadataRetriever.
 * Provides offline probing, frame thumbnail extraction, keyframe-accurate MP4 trimming,
 * background progress/cancellation tracking, and safe per-user output isolation.
 * Complex filtergraphs (text burn-in, brightness/contrast filters, aspect pad) delegate cleanly to backend FFmpeg.
 */
public class AdeetVideoEditor {

    private final Context context;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Map<String, JSONObject> jobs = new ConcurrentHashMap<>();
    private final Map<String, AtomicBoolean> cancelFlags = new ConcurrentHashMap<>();

    public AdeetVideoEditor(Context context) {
        this.context = context.getApplicationContext();
    }

    private File getUserOutDir(String ownerKey) {
        String clean = (ownerKey == null ? "default" : ownerKey.replaceAll("[^a-zA-Z0-9._-]", "_"));
        if (clean.isEmpty()) clean = "default";
        File dir = new File(context.getFilesDir(), "video_studio/" + clean);
        if (!dir.exists()) dir.mkdirs();
        return dir;
    }

    public String probeVideoJson(String inputPath) {
        JSONObject out = new JSONObject();
        MediaMetadataRetriever mmr = new MediaMetadataRetriever();
        try {
            File f = new File(inputPath);
            if (!f.exists() || !f.isFile()) {
                out.put("status", "error");
                out.put("message", "Local video file not found.");
                return out.toString();
            }
            mmr.setDataSource(f.getAbsolutePath());
            String dur = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);
            String w = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH);
            String h = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT);
            String rot = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION);
            out.put("status", "success");
            out.put("filename", f.getName());
            out.put("sizeBytes", f.length());
            out.put("durationMs", dur != null ? Long.parseLong(dur) : 0L);
            out.put("width", w != null ? Integer.parseInt(w) : 0);
            out.put("height", h != null ? Integer.parseInt(h) : 0);
            out.put("rotation", rot != null ? Integer.parseInt(rot) : 0);
        } catch (Exception e) {
            try {
                out.put("status", "error");
                out.put("message", e.getMessage() != null ? e.getMessage() : "Video probe failed");
            } catch (Exception ignored) {}
        } finally {
            try { mmr.release(); } catch (Exception ignored) {}
        }
        return out.toString();
    }

    public String extractThumbnail(String ownerKey, String inputPath, long timeMs) {
        JSONObject out = new JSONObject();
        MediaMetadataRetriever mmr = new MediaMetadataRetriever();
        try {
            mmr.setDataSource(inputPath);
            Bitmap bmp = mmr.getFrameAtTime(Math.max(0L, timeMs) * 1000L, MediaMetadataRetriever.OPTION_CLOSEST_SYNC);
            if (bmp == null) {
                out.put("status", "error");
                out.put("message", "Could not extract video frame.");
                return out.toString();
            }
            File thumbFile = new File(getUserOutDir(ownerKey), "thumb_" + System.currentTimeMillis() + ".jpg");
            try (FileOutputStream fos = new FileOutputStream(thumbFile)) {
                bmp.compress(Bitmap.CompressFormat.JPEG, 90, fos);
            }
            out.put("status", "success");
            out.put("thumbnailPath", thumbFile.getAbsolutePath());
        } catch (Exception e) {
            try {
                out.put("status", "error");
                out.put("message", e.getMessage() != null ? e.getMessage() : "Thumbnail extraction failed");
            } catch (Exception ignored) {}
        } finally {
            try { mmr.release(); } catch (Exception ignored) {}
        }
        return out.toString();
    }

    public String startTrimJob(final String ownerKey, final String inputPath, final long startMs, final long endMs) {
        final String jobId = "avid_" + System.currentTimeMillis();
        final AtomicBoolean cancelled = new AtomicBoolean(false);
        cancelFlags.put(jobId, cancelled);
        final File outFile = new File(getUserOutDir(ownerKey), "trim_" + jobId + ".mp4");
        updateJob(jobId, ownerKey, "queued", 0, outFile.getAbsolutePath(), "");

        executor.submit(new Runnable() {
            @Override
            public void run() {
                MediaExtractor extractor = new MediaExtractor();
                MediaMuxer muxer = null;
                try {
                    updateJob(jobId, ownerKey, "processing", 10, outFile.getAbsolutePath(), "");
                    extractor.setDataSource(inputPath);
                    muxer = new MediaMuxer(outFile.getAbsolutePath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
                    int trackCount = extractor.getTrackCount();
                    int[] indexMap = new int[trackCount];
                    for (int i = 0; i < trackCount; i++) {
                        MediaFormat fmt = extractor.getTrackFormat(i);
                        String mime = fmt.getString(MediaFormat.KEY_MIME);
                        if (mime != null && (mime.startsWith("video/") || mime.startsWith("audio/"))) {
                            extractor.selectTrack(i);
                            indexMap[i] = muxer.addTrack(fmt);
                        } else {
                            indexMap[i] = -1;
                        }
                    }
                    muxer.start();
                    extractor.seekTo(Math.max(0L, startMs) * 1000L, MediaExtractor.SEEK_TO_PREVIOUS_SYNC);
                    ByteBuffer buf = ByteBuffer.allocate(1024 * 1024);
                    MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
                    long endUs = endMs > startMs ? endMs * 1000L : Long.MAX_VALUE;
                    long spanUs = Math.max(1L, endUs - Math.max(0L, startMs) * 1000L);
                    while (!cancelled.get()) {
                        int trackIdx = extractor.getSampleTrackIndex();
                        if (trackIdx < 0) break;
                        long sampleTime = extractor.getSampleTime();
                        if (sampleTime > endUs) break;
                        int size = extractor.readSampleData(buf, 0);
                        if (size < 0) break;
                        if (trackIdx < indexMap.length && indexMap[trackIdx] >= 0) {
                            info.offset = 0;
                            info.size = size;
                            info.presentationTimeUs = sampleTime;
                            info.flags = extractor.getSampleFlags();
                            muxer.writeSampleData(indexMap[trackIdx], buf, info);
                        }
                        if (endUs != Long.MAX_VALUE) {
                            int pct = (int) Math.min(95, 10 + (85 * Math.max(0L, sampleTime - startMs * 1000L) / spanUs));
                            updateJob(jobId, ownerKey, "processing", pct, outFile.getAbsolutePath(), "");
                        }
                        extractor.advance();
                    }
                    if (cancelled.get()) {
                        try { outFile.delete(); } catch (Exception ignored) {}
                        updateJob(jobId, ownerKey, "cancelled", 0, "", "Cancelled by user.");
                    } else {
                        updateJob(jobId, ownerKey, "completed", 100, outFile.getAbsolutePath(), "");
                    }
                } catch (Exception e) {
                    updateJob(jobId, ownerKey, "failed", 0, "", e.getMessage() != null ? e.getMessage() : "Trim error");
                } finally {
                    try { if (muxer != null) { muxer.stop(); muxer.release(); } } catch (Exception ignored) {}
                    try { extractor.release(); } catch (Exception ignored) {}
                }
            }
        });

        try {
            JSONObject res = new JSONObject();
            res.put("status", "success");
            res.put("jobId", jobId);
            res.put("outputPath", outFile.getAbsolutePath());
            return res.toString();
        } catch (Exception e) {
            return "{\"status\":\"error\"}";
        }
    }

    public String getJobStatusJson(String ownerKey, String jobId) {
        JSONObject j = jobs.get(jobId);
        if (j == null) return "{\"status\":\"error\",\"message\":\"Job not found\"}";
        String clean = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (!clean.equals(j.optString("ownerKey"))) return "{\"status\":\"error\",\"message\":\"Forbidden\"}";
        return j.toString();
    }

    public boolean cancelJob(String ownerKey, String jobId) {
        JSONObject j = jobs.get(jobId);
        if (j == null) return false;
        String clean = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (!clean.equals(j.optString("ownerKey"))) return false;
        AtomicBoolean flag = cancelFlags.get(jobId);
        if (flag != null) flag.set(true);
        return true;
    }

    private void updateJob(String jobId, String ownerKey, String state, int progress, String outPath, String err) {
        try {
            JSONObject obj = new JSONObject();
            obj.put("status", "success");
            obj.put("jobId", jobId);
            obj.put("ownerKey", ownerKey == null ? "" : ownerKey.trim().toLowerCase());
            obj.put("state", state);
            obj.put("progressPct", progress);
            obj.put("outputPath", outPath);
            obj.put("error", err);
            jobs.put(jobId, obj);
        } catch (Exception ignored) {}
    }

    public void shutdown() {
        executor.shutdownNow();
    }
}
