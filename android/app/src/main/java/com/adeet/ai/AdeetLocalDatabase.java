package com.adeet.ai;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import org.json.JSONArray;
import org.json.JSONObject;

public class AdeetLocalDatabase extends SQLiteOpenHelper {

    private static final String DATABASE_NAME = "adeet_ai_local.db";
    private static final int DATABASE_VERSION = 6;

    public AdeetLocalDatabase(Context context) {
        super(context, DATABASE_NAME, null, DATABASE_VERSION);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE IF NOT EXISTS conversations (" +
                "id TEXT PRIMARY KEY, " +
                "title TEXT NOT NULL, " +
                "mode TEXT DEFAULT 'normal', " +
                "owner_key TEXT DEFAULT '', " +
                "created_at INTEGER, " +
                "updated_at INTEGER, " +
                "is_archived INTEGER DEFAULT 0)");

        db.execSQL("CREATE TABLE IF NOT EXISTS messages (" +
                "id TEXT PRIMARY KEY, " +
                "conv_id TEXT NOT NULL, " +
                "role TEXT NOT NULL, " +
                "content TEXT NOT NULL, " +
                "timestamp INTEGER, " +
                "ai_mode TEXT DEFAULT 'local', " +
                "FOREIGN KEY (conv_id) REFERENCES conversations(id) ON DELETE CASCADE)");

        db.execSQL("CREATE TABLE IF NOT EXISTS settings (" +
                "key TEXT PRIMARY KEY, " +
                "value TEXT NOT NULL)");

        db.execSQL("CREATE TABLE IF NOT EXISTS memory_facts (" +
                "id INTEGER PRIMARY KEY AUTOINCREMENT, " +
                "owner_key TEXT DEFAULT '', " +
                "category TEXT NOT NULL, " +
                "content TEXT NOT NULL, " +
                "updated_at INTEGER)");

        db.execSQL("CREATE TABLE IF NOT EXISTS message_artifacts (" +
                "msg_id TEXT PRIMARY KEY, " +
                "conv_id TEXT NOT NULL, " +
                "artifact_json TEXT NOT NULL, " +
                "created_at INTEGER)");

        db.execSQL("CREATE TABLE IF NOT EXISTS voip_approved_contacts (" +
                "id TEXT PRIMARY KEY, " +
                "name TEXT NOT NULL, " +
                "handle TEXT NOT NULL, " +
                "source TEXT DEFAULT 'manual', " +
                "approved INTEGER DEFAULT 1, " +
                "notes TEXT DEFAULT '', " +
                "created_at INTEGER)");

        db.execSQL("CREATE TABLE IF NOT EXISTS voip_callbacks (" +
                "id TEXT PRIMARY KEY, " +
                "caller_name TEXT, " +
                "caller_handle TEXT, " +
                "message TEXT, " +
                "preferred_time TEXT, " +
                "status TEXT DEFAULT 'pending', " +
                "created_at INTEGER)");

        db.execSQL("CREATE TABLE IF NOT EXISTS user_tasks (" +
                "id TEXT PRIMARY KEY, " +
                "owner_key TEXT NOT NULL, " +
                "title TEXT NOT NULL, " +
                "intent_json TEXT DEFAULT '{}', " +
                "steps_json TEXT DEFAULT '[]', " +
                "state TEXT NOT NULL, " +
                "current_step INTEGER DEFAULT 0, " +
                "current_app TEXT DEFAULT '', " +
                "current_action TEXT DEFAULT '', " +
                "requires_confirmation INTEGER DEFAULT 0, " +
                "error_message TEXT DEFAULT '', " +
                "summary TEXT DEFAULT '', " +
                "created_at INTEGER, " +
                "updated_at INTEGER, " +
                "completed_at INTEGER)");
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_user_tasks_owner ON user_tasks(owner_key, state, created_at)");

        db.execSQL("CREATE TABLE IF NOT EXISTS browser_sessions (" +
                "id TEXT PRIMARY KEY, " +
                "owner_key TEXT NOT NULL, " +
                "url TEXT DEFAULT '', " +
                "title TEXT DEFAULT '', " +
                "cookies_snapshot TEXT DEFAULT '', " +
                "history_json TEXT DEFAULT '[]', " +
                "clear_on_close INTEGER DEFAULT 1, " +
                "is_active INTEGER DEFAULT 0, " +
                "updated_at INTEGER)");
        db.execSQL("CREATE INDEX IF NOT EXISTS idx_browser_owner ON browser_sessions(owner_key, is_active)");

        db.execSQL("CREATE TABLE IF NOT EXISTS user_permissions_state (" +
                "owner_key TEXT NOT NULL, " +
                "permission_key TEXT NOT NULL, " +
                "granted INTEGER DEFAULT 0, " +
                "declined_once INTEGER DEFAULT 0, " +
                "last_checked_at INTEGER, " +
                "PRIMARY KEY (owner_key, permission_key))");

        db.execSQL("CREATE TABLE IF NOT EXISTS device_sessions_local (" +
                "id TEXT PRIMARY KEY, " +
                "owner_key TEXT NOT NULL, " +
                "device_id TEXT NOT NULL, " +
                "device_name TEXT DEFAULT '', " +
                "platform TEXT DEFAULT 'android', " +
                "approx_location TEXT DEFAULT '', " +
                "last_seen_at INTEGER, " +
                "revoked INTEGER DEFAULT 0)");

        // Insert initial default settings (preserve existing prefs during upgrade)
        ContentValues cv = new ContentValues();
        cv.put("key", "ai_mode");
        cv.put("value", "local");
        db.insertWithOnConflict("settings", null, cv, SQLiteDatabase.CONFLICT_IGNORE);

        cv.put("key", "personality_mode");
        cv.put("value", "normal");
        db.insertWithOnConflict("settings", null, cv, SQLiteDatabase.CONFLICT_IGNORE);
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        if (oldVersion < 2) {
            try {
                db.execSQL("ALTER TABLE conversations ADD COLUMN owner_key TEXT DEFAULT ''");
            } catch (Exception ignored) {}
        }
        if (oldVersion < 3) {
            try {
                db.execSQL("CREATE TABLE IF NOT EXISTS memory_facts (" +
                        "id INTEGER PRIMARY KEY AUTOINCREMENT, " +
                        "owner_key TEXT DEFAULT '', " +
                        "category TEXT NOT NULL, " +
                        "content TEXT NOT NULL, " +
                        "updated_at INTEGER)");
            } catch (Exception ignored) {}
        }
        if (oldVersion < 4) {
            try {
                db.execSQL("CREATE TABLE IF NOT EXISTS message_artifacts (" +
                        "msg_id TEXT PRIMARY KEY, " +
                        "conv_id TEXT NOT NULL, " +
                        "artifact_json TEXT NOT NULL, " +
                        "created_at INTEGER)");
            } catch (Exception ignored) {}
        }
        if (oldVersion < 5) {
            try {
                db.execSQL("CREATE TABLE IF NOT EXISTS voip_approved_contacts (" +
                        "id TEXT PRIMARY KEY, " +
                        "name TEXT NOT NULL, " +
                        "handle TEXT NOT NULL, " +
                        "source TEXT DEFAULT 'manual', " +
                        "approved INTEGER DEFAULT 1, " +
                        "notes TEXT DEFAULT '', " +
                        "created_at INTEGER)");
                db.execSQL("CREATE TABLE IF NOT EXISTS voip_callbacks (" +
                        "id TEXT PRIMARY KEY, " +
                        "caller_name TEXT, " +
                        "caller_handle TEXT, " +
                        "message TEXT, " +
                        "preferred_time TEXT, " +
                        "status TEXT DEFAULT 'pending', " +
                        "created_at INTEGER)");
            } catch (Exception ignored) {}
        }
        if (oldVersion < 6) {
            try {
                db.execSQL("CREATE TABLE IF NOT EXISTS user_tasks (" +
                        "id TEXT PRIMARY KEY, " +
                        "owner_key TEXT NOT NULL, " +
                        "title TEXT NOT NULL, " +
                        "intent_json TEXT DEFAULT '{}', " +
                        "steps_json TEXT DEFAULT '[]', " +
                        "state TEXT NOT NULL, " +
                        "current_step INTEGER DEFAULT 0, " +
                        "current_app TEXT DEFAULT '', " +
                        "current_action TEXT DEFAULT '', " +
                        "requires_confirmation INTEGER DEFAULT 0, " +
                        "error_message TEXT DEFAULT '', " +
                        "summary TEXT DEFAULT '', " +
                        "created_at INTEGER, " +
                        "updated_at INTEGER, " +
                        "completed_at INTEGER)");
                db.execSQL("CREATE TABLE IF NOT EXISTS browser_sessions (" +
                        "id TEXT PRIMARY KEY, " +
                        "owner_key TEXT NOT NULL, " +
                        "url TEXT DEFAULT '', " +
                        "title TEXT DEFAULT '', " +
                        "cookies_snapshot TEXT DEFAULT '', " +
                        "history_json TEXT DEFAULT '[]', " +
                        "clear_on_close INTEGER DEFAULT 1, " +
                        "is_active INTEGER DEFAULT 0, " +
                        "updated_at INTEGER)");
                db.execSQL("CREATE TABLE IF NOT EXISTS user_permissions_state (" +
                        "owner_key TEXT NOT NULL, " +
                        "permission_key TEXT NOT NULL, " +
                        "granted INTEGER DEFAULT 0, " +
                        "declined_once INTEGER DEFAULT 0, " +
                        "last_checked_at INTEGER, " +
                        "PRIMARY KEY (owner_key, permission_key))");
                db.execSQL("CREATE TABLE IF NOT EXISTS device_sessions_local (" +
                        "id TEXT PRIMARY KEY, " +
                        "owner_key TEXT NOT NULL, " +
                        "device_id TEXT NOT NULL, " +
                        "device_name TEXT DEFAULT '', " +
                        "platform TEXT DEFAULT 'android', " +
                        "approx_location TEXT DEFAULT '', " +
                        "last_seen_at INTEGER, " +
                        "revoked INTEGER DEFAULT 0)");
            } catch (Exception ignored) {}
        }
        onCreate(db);
    }

    private String sanitizeOwnerKey(String ownerKey) {
        return ownerKey == null ? "" : ownerKey.trim().toLowerCase();
    }

    public synchronized void adoptLegacyUnownedDataForOwner(String ownerKey) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return;
        if (!"0".equals(getSetting("legacy_owner_claimed", "0"))) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("owner_key", cleanOwner);
            db.update("conversations", cv, "owner_key IS NULL OR owner_key = ''", null);
            db.update("memory_facts", cv, "owner_key IS NULL OR owner_key = ''", null);
            setSetting("legacy_owner_claimed", cleanOwner);
        } catch (Exception ignored) {}
    }

    public synchronized String getConversationsJson(String query) {
        return getConversationsJsonForUser("", query);
    }

    public synchronized String getConversationsJsonForUser(String ownerKey, String query) {
        JSONArray arr = new JSONArray();
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return "[]";
        SQLiteDatabase db = getReadableDatabase();
        Cursor cursor = null;
        try {
            StringBuilder sel = new StringBuilder("is_archived = 0 AND owner_key = ?");
            java.util.List<String> argList = new java.util.ArrayList<>();
            argList.add(cleanOwner);
            if (query != null && !query.trim().isEmpty()) {
                sel.append(" AND title LIKE ?");
                argList.add("%" + query.trim() + "%");
            }
            String[] args = argList.toArray(new String[0]);
            cursor = db.query("conversations", null, sel.toString(), args, null, null, "updated_at DESC");
            while (cursor.moveToNext()) {
                JSONObject obj = new JSONObject();
                obj.put("id", cursor.getString(cursor.getColumnIndexOrThrow("id")));
                obj.put("title", cursor.getString(cursor.getColumnIndexOrThrow("title")));
                obj.put("mode", cursor.getString(cursor.getColumnIndexOrThrow("mode")));
                int ownerCol = cursor.getColumnIndex("owner_key");
                obj.put("owner_key", ownerCol >= 0 ? cursor.getString(ownerCol) : "");
                obj.put("created_at", cursor.getLong(cursor.getColumnIndexOrThrow("created_at")));
                obj.put("updated_at", cursor.getLong(cursor.getColumnIndexOrThrow("updated_at")));
                arr.put(obj);
            }
        } catch (Exception ignored) {
        } finally {
            if (cursor != null) cursor.close();
        }
        return arr.toString();
    }

    public synchronized String getMessagesJsonForUser(String ownerKey, String convId) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty() || convId == null || convId.trim().isEmpty()) return "[]";
        SQLiteDatabase db = getReadableDatabase();
        Cursor chk = null;
        try {
            chk = db.query("conversations", new String[]{"owner_key"}, "id = ?", new String[]{convId}, null, null, null);
            if (!chk.moveToFirst()) return "[]";
            String rowOwner = sanitizeOwnerKey(chk.getString(0));
            if (!cleanOwner.equals(rowOwner)) return "[]";
        } catch (Exception ignored) {
            return "[]";
        } finally {
            if (chk != null) chk.close();
        }
        return getMessagesJson(convId);
    }

    public synchronized String getMessagesJson(String convId) {
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        Cursor cursor = null;
        Cursor artCursor = null;
        try {
            java.util.Map<String, JSONObject> artMap = new java.util.HashMap<>();
            artCursor = db.query("message_artifacts", new String[]{"msg_id", "artifact_json"}, "conv_id = ?", new String[]{convId}, null, null, null);
            while (artCursor.moveToNext()) {
                try {
                    artMap.put(artCursor.getString(0), new JSONObject(artCursor.getString(1)));
                } catch (Exception ignored) {}
            }
            artCursor.close();
            artCursor = null;

            cursor = db.query("messages", null, "conv_id = ?", new String[]{convId}, null, null, "timestamp ASC");
            while (cursor.moveToNext()) {
                JSONObject obj = new JSONObject();
                String mid = cursor.getString(cursor.getColumnIndexOrThrow("id"));
                obj.put("id", mid);
                obj.put("conv_id", cursor.getString(cursor.getColumnIndexOrThrow("conv_id")));
                obj.put("role", cursor.getString(cursor.getColumnIndexOrThrow("role")));
                obj.put("content", cursor.getString(cursor.getColumnIndexOrThrow("content")));
                obj.put("timestamp", cursor.getLong(cursor.getColumnIndexOrThrow("timestamp")));
                obj.put("ai_mode", cursor.getString(cursor.getColumnIndexOrThrow("ai_mode")));
                if (artMap.containsKey(mid)) {
                    obj.put("artifact", artMap.get(mid));
                }
                arr.put(obj);
            }
        } catch (Exception ignored) {
        } finally {
            if (artCursor != null) artCursor.close();
            if (cursor != null) cursor.close();
        }
        return arr.toString();
    }

    public synchronized void saveMessageArtifact(String msgId, String convId, String artifactJson) {
        if (msgId == null || convId == null || artifactJson == null || artifactJson.trim().isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("msg_id", msgId);
            cv.put("conv_id", convId);
            cv.put("artifact_json", artifactJson);
            cv.put("created_at", System.currentTimeMillis());
            db.insertWithOnConflict("message_artifacts", null, cv, SQLiteDatabase.CONFLICT_REPLACE);
        } catch (Exception ignored) {}
    }

    public synchronized void saveConversation(String id, String title, String mode) {
        saveConversationForUser("", id, title, mode);
    }

    public synchronized void saveConversationForUser(String ownerKey, String id, String title, String mode) {
        SQLiteDatabase db = getWritableDatabase();
        try {
            String cleanOwner = sanitizeOwnerKey(ownerKey);
            ContentValues cv = new ContentValues();
            cv.put("id", id);
            cv.put("title", title);
            cv.put("mode", mode != null ? mode : "normal");
            if (!cleanOwner.isEmpty()) {
                cv.put("owner_key", cleanOwner);
            }
            long now = System.currentTimeMillis();
            cv.put("updated_at", now);

            Cursor c = db.query("conversations", new String[]{"id", "owner_key"}, "id = ?", new String[]{id}, null, null, null);
            if (c.moveToFirst()) {
                String existingOwner = c.getString(1);
                if (cleanOwner.isEmpty() || existingOwner == null || existingOwner.isEmpty() || cleanOwner.equals(existingOwner)) {
                    db.update("conversations", cv, "id = ?", new String[]{id});
                }
            } else {
                cv.put("created_at", now);
                if (!cv.containsKey("owner_key")) {
                    cv.put("owner_key", cleanOwner);
                }
                db.insert("conversations", null, cv);
            }
            c.close();
        } catch (Exception ignored) {
        }
    }

    public synchronized void renameConversation(String id, String newTitle) {
        renameConversationForUser("", id, newTitle);
    }

    public synchronized void renameConversationForUser(String ownerKey, String id, String newTitle) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("title", newTitle);
            cv.put("updated_at", System.currentTimeMillis());
            db.update("conversations", cv, "id = ? AND owner_key = ?", new String[]{id, cleanOwner});
        } catch (Exception ignored) {
        }
    }

    public synchronized void deleteConversation(String id) {
        deleteConversationForUser("", id);
    }

    public synchronized void deleteConversationForUser(String ownerKey, String id) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            int deleted = db.delete("conversations", "id = ? AND owner_key = ?", new String[]{id, cleanOwner});
            if (deleted > 0) {
                db.delete("messages", "conv_id = ?", new String[]{id});
            }
        } catch (Exception ignored) {
        }
    }

    public synchronized void clearAllConversations() {
        SQLiteDatabase db = getWritableDatabase();
        try {
            db.delete("messages", null, null);
            db.delete("conversations", null, null);
        } catch (Exception ignored) {
        }
    }

    public synchronized void clearConversationsForUser(String ownerKey) {
        SQLiteDatabase db = getWritableDatabase();
        Cursor c = null;
        try {
            String cleanOwner = sanitizeOwnerKey(ownerKey);
            if (cleanOwner.isEmpty()) return;
            c = db.query("conversations", new String[]{"id"}, "owner_key = ?", new String[]{cleanOwner}, null, null, null);
            while (c.moveToNext()) {
                String cid = c.getString(0);
                db.delete("messages", "conv_id = ?", new String[]{cid});
            }
            db.delete("conversations", "owner_key = ?", new String[]{cleanOwner});
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
    }

    public synchronized void insertMessage(String id, String convId, String role, String content, String aiMode) {
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("id", id != null ? id : "msg_" + System.currentTimeMillis());
            cv.put("conv_id", convId);
            cv.put("role", role);
            cv.put("content", content);
            cv.put("timestamp", System.currentTimeMillis());
            cv.put("ai_mode", aiMode != null ? aiMode : "local");
            db.insertWithOnConflict("messages", null, cv, SQLiteDatabase.CONFLICT_REPLACE);

            // Update conversation updated_at
            ContentValues convUpdate = new ContentValues();
            convUpdate.put("updated_at", System.currentTimeMillis());
            db.update("conversations", convUpdate, "id = ?", new String[]{convId});
        } catch (Exception ignored) {
        }
    }

    public synchronized String getSetting(String key, String defVal) {
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.query("settings", new String[]{"value"}, "key = ?", new String[]{key}, null, null, null);
            if (c.moveToFirst()) {
                return c.getString(0);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return defVal;
    }

    public synchronized void setSetting(String key, String val) {
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("key", key);
            cv.put("value", val);
            db.insertWithOnConflict("settings", null, cv, SQLiteDatabase.CONFLICT_REPLACE);
        } catch (Exception ignored) {
        }
    }

    // ----------------------------------------------------------
    // Android-Only Persistent Memory Facts (Never auto-merged with Windows)
    // ----------------------------------------------------------

    public synchronized long upsertMemoryFact(String category, String content) {
        return upsertMemoryFactForUser("", category, content);
    }

    public synchronized long upsertMemoryFactForUser(String ownerKey, String category, String content) {
        if (content == null || content.trim().isEmpty()) return -1L;
        SQLiteDatabase db = getWritableDatabase();
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        String cleanCat = (category != null && !category.trim().isEmpty()) ? category.trim().toLowerCase() : "fact";
        String cleanText = content.trim();
        Cursor c = null;
        try {
            String normNew = cleanText.toLowerCase().replaceAll("[^a-z0-9\\u0900-\\u097f]", "");
            c = db.query("memory_facts", new String[]{"id", "content", "owner_key"}, null, null, null, null, null);
            while (c.moveToNext()) {
                String rowOwner = sanitizeOwnerKey(c.getString(2));
                if (!cleanOwner.isEmpty() && !rowOwner.isEmpty() && !cleanOwner.equals(rowOwner)) continue;
                String existing = c.getString(1);
                String normOld = existing != null ? existing.toLowerCase().replaceAll("[^a-z0-9\\u0900-\\u097f]", "") : "";
                if (!normNew.isEmpty() && normNew.equals(normOld)) {
                    long id = c.getLong(0);
                    ContentValues upd = new ContentValues();
                    upd.put("updated_at", System.currentTimeMillis());
                    db.update("memory_facts", upd, "id = ?", new String[]{String.valueOf(id)});
                    return id;
                }
            }
            c.close();
            c = null;
            ContentValues cv = new ContentValues();
            cv.put("owner_key", cleanOwner);
            cv.put("category", cleanCat);
            cv.put("content", cleanText);
            cv.put("updated_at", System.currentTimeMillis());
            return db.insert("memory_facts", null, cv);
        } catch (Exception ignored) {
            return -1L;
        } finally {
            if (c != null) c.close();
        }
    }

    public synchronized String getMemoryFactsJson(String ownerKey) {
        JSONArray arr = new JSONArray();
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return "[]";
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.query("memory_facts", null, "owner_key = ?", new String[]{cleanOwner}, null, null, "updated_at DESC");
            while (c.moveToNext()) {
                JSONObject o = new JSONObject();
                o.put("id", c.getLong(c.getColumnIndexOrThrow("id")));
                o.put("category", c.getString(c.getColumnIndexOrThrow("category")));
                o.put("content", c.getString(c.getColumnIndexOrThrow("content")));
                o.put("updated_at", c.getLong(c.getColumnIndexOrThrow("updated_at")));
                arr.put(o);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return arr.toString();
    }

    public synchronized boolean deleteMemoryFact(long id) {
        SQLiteDatabase db = getWritableDatabase();
        try {
            return db.delete("memory_facts", "id = ?", new String[]{String.valueOf(id)}) > 0;
        } catch (Exception e) {
            return false;
        }
    }

    public synchronized boolean updateMemoryFact(long id, String category, String content) {
        if (content == null || content.trim().isEmpty()) return false;
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            if (category != null && !category.trim().isEmpty()) {
                cv.put("category", category.trim().toLowerCase());
            }
            cv.put("content", content.trim());
            cv.put("updated_at", System.currentTimeMillis());
            return db.update("memory_facts", cv, "id = ?", new String[]{String.valueOf(id)}) > 0;
        } catch (Exception e) {
            return false;
        }
    }

    public synchronized void clearMemoryFactsForUser(String ownerKey) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            db.delete("memory_facts", "owner_key = ?", new String[]{cleanOwner});
        } catch (Exception ignored) {}
    }

    public synchronized String searchRelevantMemoryJson(String ownerKey, String query, String excludeConvId, int limit) {
        JSONObject out = new JSONObject();
        JSONArray factsArr = new JSONArray();
        JSONArray chatsArr = new JSONArray();
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return "{\"facts\":[],\"chats\":[]}";
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            java.util.Set<String> tokens = new java.util.HashSet<>();
            if (query != null) {
                for (String w : query.toLowerCase(java.util.Locale.US).split("[^a-z0-9\\u0900-\\u097f]+")) {
                    if (w.length() >= 3 && !w.equals("what") && !w.equals("that") && !w.equals("with") && !w.equals("this") && !w.equals("from") && !w.equals("adeet")) {
                        tokens.add(w);
                    }
                }
            }

            // 1. Score saved memory_facts strictly for cleanOwner
            c = db.query("memory_facts", null, "owner_key = ?", new String[]{cleanOwner}, null, null, "updated_at DESC", "60");
            java.util.List<JSONObject> scoredFacts = new java.util.ArrayList<>();
            while (c.moveToNext()) {
                String content = c.getString(c.getColumnIndexOrThrow("content"));
                String cat = c.getString(c.getColumnIndexOrThrow("category"));
                int score = ("rule".equals(cat) || "preference".equals(cat)) ? 1 : 0;
                String low = content.toLowerCase(java.util.Locale.US);
                for (String tk : tokens) {
                    if (low.contains(tk)) score += 3;
                }
                if (tokens.isEmpty() || score > 0) {
                    JSONObject item = new JSONObject();
                    item.put("category", cat);
                    item.put("content", content);
                    item.put("_score", score);
                    scoredFacts.add(item);
                }
            }
            c.close();
            c = null;
            java.util.Collections.sort(scoredFacts, new java.util.Comparator<JSONObject>() {
                @Override
                public int compare(JSONObject a, JSONObject b) {
                    return Integer.compare(b.optInt("_score", 0), a.optInt("_score", 0));
                }
            });
            for (int i = 0; i < Math.min(limit, scoredFacts.size()); i++) {
                JSONObject item = scoredFacts.get(i);
                item.remove("_score");
                factsArr.put(item);
            }

            // 2. Relevant past Android conversations (strictly scoped to cleanOwner)
            if (!tokens.isEmpty()) {
                String sql = "SELECT m.conv_id, c.title, m.content FROM messages m " +
                        "JOIN conversations c ON c.id = m.conv_id " +
                        "WHERE c.is_archived = 0 AND c.owner_key = ? " +
                        (excludeConvId != null && !excludeConvId.isEmpty() ? "AND m.conv_id != ? " : "") +
                        "ORDER BY m.timestamp DESC LIMIT 80";
                java.util.List<String> qArgs = new java.util.ArrayList<>();
                qArgs.add(cleanOwner);
                if (excludeConvId != null && !excludeConvId.isEmpty()) qArgs.add(excludeConvId);
                c = db.rawQuery(sql, qArgs.isEmpty() ? null : qArgs.toArray(new String[0]));
                java.util.Set<String> seenConvs = new java.util.HashSet<>();
                java.util.List<JSONObject> chatMatches = new java.util.ArrayList<>();
                while (c.moveToNext()) {
                    String cid = c.getString(0);
                    String title = c.getString(1);
                    String msgTxt = c.getString(2);
                    if (msgTxt == null || msgTxt.trim().length() < 6) continue;
                    String low = msgTxt.toLowerCase(java.util.Locale.US);
                    int hits = 0;
                    for (String tk : tokens) {
                        if (low.contains(tk)) hits++;
                    }
                    if (hits > 0 && !seenConvs.contains(cid)) {
                        seenConvs.add(cid);
                        JSONObject cm = new JSONObject();
                        cm.put("title", title != null ? title : "Past Chat");
                        String sn = msgTxt.replace("\n", " ").trim();
                        cm.put("excerpt", sn.length() > 180 ? sn.substring(0, 180) + "..." : sn);
                        cm.put("_hits", hits);
                        chatMatches.add(cm);
                    }
                }
                c.close();
                c = null;
                java.util.Collections.sort(chatMatches, new java.util.Comparator<JSONObject>() {
                    @Override
                    public int compare(JSONObject a, JSONObject b) {
                        return Integer.compare(b.optInt("_hits", 0), a.optInt("_hits", 0));
                    }
                });
                for (int i = 0; i < Math.min(3, chatMatches.size()); i++) {
                    JSONObject cm = chatMatches.get(i);
                    cm.remove("_hits");
                    chatsArr.put(cm);
                }
            }
            out.put("facts", factsArr);
            out.put("chats", chatsArr);
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return out.toString();
    }

    // ==================== VOIP APPROVED CONTACTS & CALLBACKS ====================

    public static String normalizeVoipHandle(String raw) {
        if (raw == null) return "";
        String t = raw.trim().toLowerCase(java.util.Locale.US);
        if (t.startsWith("sip:")) t = t.substring(4);
        int semi = t.indexOf(';');
        if (semi > 0) t = t.substring(0, semi);
        int at = t.indexOf('@');
        if (at > 0 && t.substring(0, at).matches("[+0-9\\-(). ]+")) {
            t = t.substring(0, at);
        }
        if (t.matches("[+0-9\\-(). ]+") && !t.contains("@")) {
            String digits = t.replaceAll("[^0-9]", "");
            if (digits.length() > 10) return digits.substring(digits.length() - 10);
            return digits;
        }
        return t;
    }

    public synchronized String getVoipApprovedContactsJson() {
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.rawQuery(
                    "SELECT id, name, handle, source, approved, notes, created_at FROM voip_approved_contacts ORDER BY name COLLATE NOCASE ASC",
                    null);
            while (c.moveToNext()) {
                JSONObject obj = new JSONObject();
                obj.put("id", c.getString(0));
                obj.put("name", c.getString(1));
                obj.put("handle", c.getString(2));
                obj.put("source", c.getString(3));
                obj.put("approved", c.getInt(4) == 1);
                obj.put("notes", c.getString(5));
                obj.put("created_at", c.getLong(6));
                arr.put(obj);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return arr.toString();
    }

    public synchronized boolean upsertVoipApprovedContact(String id, String name, String handle, String source, int approved, String notes) {
        if (handle == null || handle.trim().isEmpty()) return false;
        String cleanHandle = handle.trim();
        String norm = normalizeVoipHandle(cleanHandle);
        String cid = (id != null && !id.trim().isEmpty()) ? id.trim() : ("voip_c_" + Math.abs(norm.hashCode()) + "_" + System.currentTimeMillis());
        try {
            SQLiteDatabase db = getWritableDatabase();
            // Prevent duplicate entries for same normalized handle unless matching ID
            Cursor existing = db.rawQuery("SELECT id, handle FROM voip_approved_contacts", null);
            try {
                while (existing.moveToNext()) {
                    String exId = existing.getString(0);
                    String exHandle = existing.getString(1);
                    if (normalizeVoipHandle(exHandle).equals(norm) && !exId.equals(cid)) {
                        cid = exId;
                        break;
                    }
                }
            } finally {
                existing.close();
            }
            ContentValues cv = new ContentValues();
            cv.put("id", cid);
            cv.put("name", name != null && !name.trim().isEmpty() ? name.trim() : cleanHandle);
            cv.put("handle", cleanHandle);
            cv.put("source", source != null ? source : "manual");
            cv.put("approved", approved == 1 ? 1 : 0);
            cv.put("notes", notes != null ? notes : "");
            cv.put("created_at", System.currentTimeMillis());
            long res = db.insertWithOnConflict("voip_approved_contacts", null, cv, SQLiteDatabase.CONFLICT_REPLACE);
            return res != -1;
        } catch (Exception ignored) {
            return false;
        }
    }

    public synchronized boolean deleteVoipApprovedContact(String id) {
        if (id == null || id.trim().isEmpty()) return false;
        try {
            SQLiteDatabase db = getWritableDatabase();
            return db.delete("voip_approved_contacts", "id = ?", new String[]{id.trim()}) > 0;
        } catch (Exception ignored) {
            return false;
        }
    }

    public synchronized JSONObject findApprovedVoipCaller(String handleOrNumber) {
        String norm = normalizeVoipHandle(handleOrNumber);
        if (norm.isEmpty()) return null;
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.rawQuery("SELECT id, name, handle, approved, notes FROM voip_approved_contacts WHERE approved = 1", null);
            while (c.moveToNext()) {
                String dbHandle = c.getString(2);
                if (normalizeVoipHandle(dbHandle).equals(norm)) {
                    JSONObject obj = new JSONObject();
                    obj.put("id", c.getString(0));
                    obj.put("name", c.getString(1));
                    obj.put("handle", dbHandle);
                    obj.put("approved", true);
                    obj.put("notes", c.getString(4));
                    return obj;
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return null;
    }

    public synchronized boolean isVoipCallerApproved(String handleOrNumber) {
        return findApprovedVoipCaller(handleOrNumber) != null;
    }

    public synchronized String getVoipCallbacksJson() {
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.rawQuery(
                    "SELECT id, caller_name, caller_handle, message, preferred_time, status, created_at FROM voip_callbacks ORDER BY created_at DESC LIMIT 100",
                    null);
            while (c.moveToNext()) {
                JSONObject obj = new JSONObject();
                obj.put("id", c.getString(0));
                obj.put("caller_name", c.getString(1));
                obj.put("caller_handle", c.getString(2));
                obj.put("message", c.getString(3));
                obj.put("preferred_time", c.getString(4));
                obj.put("status", c.getString(5));
                obj.put("created_at", c.getLong(6));
                arr.put(obj);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return arr.toString();
    }

    public synchronized String insertVoipCallback(String id, String name, String handle, String message, String preferredTime) {
        String cid = (id != null && !id.trim().isEmpty()) ? id.trim() : ("cb_" + System.currentTimeMillis());
        try {
            SQLiteDatabase db = getWritableDatabase();
            ContentValues cv = new ContentValues();
            cv.put("id", cid);
            cv.put("caller_name", name != null ? name.trim() : "Unknown Caller");
            cv.put("caller_handle", handle != null ? handle.trim() : "");
            cv.put("message", message != null ? message.trim() : "");
            cv.put("preferred_time", preferredTime != null ? preferredTime.trim() : "");
            cv.put("status", "pending");
            cv.put("created_at", System.currentTimeMillis());
            db.insertWithOnConflict("voip_callbacks", null, cv, SQLiteDatabase.CONFLICT_REPLACE);
            return cid;
        } catch (Exception ignored) {
            return "";
        }
    }

    public synchronized boolean updateVoipCallbackStatus(String id, String status) {
        if (id == null || id.trim().isEmpty()) return false;
        try {
            SQLiteDatabase db = getWritableDatabase();
            ContentValues cv = new ContentValues();
            cv.put("status", status != null ? status : "completed");
            return db.update("voip_callbacks", cv, "id = ?", new String[]{id.trim()}) > 0;
        } catch (Exception ignored) {
            return false;
        }
    }

    public synchronized boolean deleteVoipCallback(String id) {
        if (id == null || id.trim().isEmpty()) return false;
        try {
            SQLiteDatabase db = getWritableDatabase();
            return db.delete("voip_callbacks", "id = ?", new String[]{id.trim()}) > 0;
        } catch (Exception ignored) {
            return false;
        }
    }

    // ----------------------------------------------------------
    // Phase 2/3 Strict Per-Account Tasks, Permissions & Sessions
    // ----------------------------------------------------------

    public synchronized void upsertUserTask(
            String ownerKey, String taskId, String title, String intentJson, String stepsJson,
            String state, int currentStep, String currentApp, String currentAction,
            boolean requiresConfirmation, String errorMsg, String summary) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty() || taskId == null || taskId.trim().isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        long now = System.currentTimeMillis();
        try {
            ContentValues cv = new ContentValues();
            cv.put("id", taskId.trim());
            cv.put("owner_key", cleanOwner);
            cv.put("title", title != null ? title : "Assistant Task");
            cv.put("intent_json", intentJson != null ? intentJson : "{}");
            cv.put("steps_json", stepsJson != null ? stepsJson : "[]");
            cv.put("state", state != null ? state : "queued");
            cv.put("current_step", currentStep);
            cv.put("current_app", currentApp != null ? currentApp : "");
            cv.put("current_action", currentAction != null ? currentAction : "");
            cv.put("requires_confirmation", requiresConfirmation ? 1 : 0);
            cv.put("error_message", errorMsg != null ? errorMsg : "");
            cv.put("summary", summary != null ? summary : "");
            cv.put("updated_at", now);
            if ("completed".equals(state) || "failed".equals(state) || "interrupted".equals(state) || "cancelled".equals(state)) {
                cv.put("completed_at", now);
            }
            Cursor c = db.query("user_tasks", new String[]{"owner_key"}, "id = ?", new String[]{taskId.trim()}, null, null, null);
            if (c.moveToFirst()) {
                String existingOwner = sanitizeOwnerKey(c.getString(0));
                c.close();
                if (!cleanOwner.equals(existingOwner)) return;
                db.update("user_tasks", cv, "id = ? AND owner_key = ?", new String[]{taskId.trim(), cleanOwner});
            } else {
                c.close();
                cv.put("created_at", now);
                db.insert("user_tasks", null, cv);
            }
        } catch (Exception ignored) {}
    }

    public synchronized String getUserTasksJson(String ownerKey, boolean includeTerminal) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return "[]";
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            String sel = includeTerminal
                    ? "owner_key = ?"
                    : "owner_key = ? AND state IN ('queued','running','awaiting_confirmation','paused_offline','paused_locked')";
            c = db.query("user_tasks", null, sel, new String[]{cleanOwner}, null, null, "created_at DESC", "80");
            while (c.moveToNext()) {
                JSONObject obj = new JSONObject();
                obj.put("id", c.getString(c.getColumnIndexOrThrow("id")));
                obj.put("owner_key", c.getString(c.getColumnIndexOrThrow("owner_key")));
                obj.put("title", c.getString(c.getColumnIndexOrThrow("title")));
                obj.put("intent_json", c.getString(c.getColumnIndexOrThrow("intent_json")));
                obj.put("steps_json", c.getString(c.getColumnIndexOrThrow("steps_json")));
                obj.put("state", c.getString(c.getColumnIndexOrThrow("state")));
                obj.put("current_step", c.getInt(c.getColumnIndexOrThrow("current_step")));
                obj.put("current_app", c.getString(c.getColumnIndexOrThrow("current_app")));
                obj.put("current_action", c.getString(c.getColumnIndexOrThrow("current_action")));
                obj.put("requires_confirmation", c.getInt(c.getColumnIndexOrThrow("requires_confirmation")) == 1);
                obj.put("error_message", c.getString(c.getColumnIndexOrThrow("error_message")));
                obj.put("summary", c.getString(c.getColumnIndexOrThrow("summary")));
                obj.put("created_at", c.getLong(c.getColumnIndexOrThrow("created_at")));
                obj.put("updated_at", c.getLong(c.getColumnIndexOrThrow("updated_at")));
                arr.put(obj);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return arr.toString();
    }

    public synchronized String getAllUsersTaskMetadataForOwner() {
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.query(
                    "user_tasks",
                    new String[]{"id", "owner_key", "title", "state", "current_app", "error_message", "created_at", "updated_at"},
                    null, null, null, null, "updated_at DESC", "120");
            while (c.moveToNext()) {
                JSONObject obj = new JSONObject();
                obj.put("id", c.getString(0));
                obj.put("owner_key", c.getString(1));
                obj.put("title", c.getString(2));
                obj.put("state", c.getString(3));
                obj.put("current_app", c.getString(4));
                obj.put("error_present", c.getString(5) != null && !c.getString(5).isEmpty());
                obj.put("created_at", c.getLong(6));
                obj.put("updated_at", c.getLong(7));
                arr.put(obj);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return arr.toString();
    }

    public synchronized void setUserPermissionState(String ownerKey, String permissionKey, boolean granted, boolean declinedOnce) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty() || permissionKey == null || permissionKey.trim().isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("owner_key", cleanOwner);
            cv.put("permission_key", permissionKey.trim());
            cv.put("granted", granted ? 1 : 0);
            cv.put("declined_once", declinedOnce ? 1 : 0);
            cv.put("last_checked_at", System.currentTimeMillis());
            db.insertWithOnConflict("user_permissions_state", null, cv, SQLiteDatabase.CONFLICT_REPLACE);
        } catch (Exception ignored) {}
    }

    public synchronized String getUserPermissionsStateJson(String ownerKey) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return "{}";
        JSONObject out = new JSONObject();
        SQLiteDatabase db = getReadableDatabase();
        Cursor c = null;
        try {
            c = db.query("user_permissions_state", null, "owner_key = ?", new String[]{cleanOwner}, null, null, null);
            while (c.moveToNext()) {
                JSONObject item = new JSONObject();
                item.put("granted", c.getInt(c.getColumnIndexOrThrow("granted")) == 1);
                item.put("declined_once", c.getInt(c.getColumnIndexOrThrow("declined_once")) == 1);
                item.put("last_checked_at", c.getLong(c.getColumnIndexOrThrow("last_checked_at")));
                out.put(c.getString(c.getColumnIndexOrThrow("permission_key")), item);
            }
        } catch (Exception ignored) {
        } finally {
            if (c != null) c.close();
        }
        return out.toString();
    }

    public synchronized void saveBrowserSessionSnapshot(String ownerKey, String sessionId, String url, String title, String cookiesSnapshot, String historyJson, boolean clearOnClose, boolean isActive) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty() || sessionId == null || sessionId.trim().isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            ContentValues cv = new ContentValues();
            cv.put("id", cleanOwner + "::" + sessionId.trim());
            cv.put("owner_key", cleanOwner);
            cv.put("url", url != null ? url : "");
            cv.put("title", title != null ? title : "");
            cv.put("cookies_snapshot", cookiesSnapshot != null ? cookiesSnapshot : "");
            cv.put("history_json", historyJson != null ? historyJson : "[]");
            cv.put("clear_on_close", clearOnClose ? 1 : 0);
            cv.put("is_active", isActive ? 1 : 0);
            cv.put("updated_at", System.currentTimeMillis());
            db.insertWithOnConflict("browser_sessions", null, cv, SQLiteDatabase.CONFLICT_REPLACE);
        } catch (Exception ignored) {}
    }

    public synchronized void clearBrowserSessionsForUser(String ownerKey) {
        String cleanOwner = sanitizeOwnerKey(ownerKey);
        if (cleanOwner.isEmpty()) return;
        SQLiteDatabase db = getWritableDatabase();
        try {
            db.delete("browser_sessions", "owner_key = ?", new String[]{cleanOwner});
        } catch (Exception ignored) {}
    }
}
