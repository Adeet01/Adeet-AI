package com.adeet.ai;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

/**
 * Lightweight, zero-AndroidX FileProvider serving locally generated artifacts from
 * <filesDir>/exports/ and <filesDir>/CallRecordings/ safely with read-only permissions.
 * Authority: com.adeet.ai.fileprovider
 */
public class AdeetFileProvider extends ContentProvider {
    public static final String AUTHORITY = "com.adeet.ai.fileprovider";

    @Override
    public boolean onCreate() {
        return true;
    }

    private File resolveFile(Uri uri) throws FileNotFoundException {
        if (getContext() == null || uri == null) throw new FileNotFoundException("Invalid URI");
        java.util.List<String> segs = uri.getPathSegments();
        if (segs == null || segs.size() < 2) throw new FileNotFoundException("Invalid provider path");
        String folder = segs.get(0);
        if (!"exports".equals(folder) && !"CallRecordings".equals(folder)) {
            throw new FileNotFoundException("Disallowed directory: " + folder);
        }
        String name = new File(segs.get(segs.size() - 1)).getName();
        File dir = new File(getContext().getFilesDir(), folder);
        File target = new File(dir, name);
        try {
            String canonDir = dir.getCanonicalPath();
            String canonTarget = target.getCanonicalPath();
            if (!canonTarget.startsWith(canonDir + File.separator) && !canonTarget.equals(canonDir)) {
                throw new FileNotFoundException("Path traversal blocked");
            }
        } catch (FileNotFoundException fne) {
            throw fne;
        } catch (Exception e) {
            throw new FileNotFoundException("Canonical path failed");
        }
        if (!target.exists() || !target.isFile()) {
            throw new FileNotFoundException("Missing file: " + name);
        }
        return target;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File file = resolveFile(uri);
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public String getType(Uri uri) {
        String p = uri != null ? uri.getLastPathSegment() : "";
        if (p == null) p = "";
        String low = p.toLowerCase(java.util.Locale.US);
        if (low.endsWith(".pdf")) return "application/pdf";
        if (low.endsWith(".docx")) return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
        if (low.endsWith(".xlsx")) return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        if (low.endsWith(".pptx")) return "application/vnd.openxmlformats-officedocument.presentationml.presentation";
        if (low.endsWith(".zip")) return "application/zip";
        if (low.endsWith(".csv")) return "text/csv";
        if (low.endsWith(".json")) return "application/json";
        if (low.endsWith(".html") || low.endsWith(".htm")) return "text/html";
        if (low.endsWith(".md")) return "text/markdown";
        if (low.endsWith(".m4a")) return "audio/mp4";
        return "text/plain";
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        try {
            File file = resolveFile(uri);
            String[] cols = projection != null ? projection : new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
            MatrixCursor cursor = new MatrixCursor(cols, 1);
            Object[] row = new Object[cols.length];
            for (int i = 0; i < cols.length; i++) {
                if (OpenableColumns.DISPLAY_NAME.equals(cols[i])) {
                    row[i] = file.getName();
                } else if (OpenableColumns.SIZE.equals(cols[i])) {
                    row[i] = file.length();
                }
            }
            cursor.addRow(row);
            return cursor;
        } catch (Exception e) {
            return null;
        }
    }

    @Override public Uri insert(Uri uri, ContentValues values) { return null; }
    @Override public int delete(Uri uri, String selection, String[] selectionArgs) { return 0; }
    @Override public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) { return 0; }
}
