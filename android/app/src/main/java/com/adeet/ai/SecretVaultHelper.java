package com.adeet.ai;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;

/**
 * Fail-closed encrypted secret vault helper with per-user scope isolation and safe legacy migration.
 * Never falls back to plaintext persistence and never logs or throws raw secret values.
 */
public final class SecretVaultHelper {

    public static final String ENC_PREFIX = "enc:v1:";

    public interface KeyValueStorage {
        String getString(String key, String defValue);
        void putString(String key, String value);
        void remove(String key);
    }

    public interface SecretCipher {
        CipherPayload encrypt(byte[] plaintext) throws Exception;
        byte[] decrypt(byte[] iv, byte[] ciphertext) throws Exception;
    }

    public interface Base64Codec {
        String encode(byte[] data);
        byte[] decode(String encoded);
    }

    public static final class CipherPayload {
        public final byte[] iv;
        public final byte[] ciphertext;

        public CipherPayload(byte[] iv, byte[] ciphertext) {
            this.iv = iv;
            this.ciphertext = ciphertext;
        }
    }

    public static final class SecretStorageException extends SecurityException {
        public SecretStorageException(String message) {
            super(message);
        }
    }

    private final KeyValueStorage storage;
    private final SecretCipher cipher;
    private final Base64Codec base64;
    private volatile String lastError = "";

    public SecretVaultHelper(KeyValueStorage storage, SecretCipher cipher, Base64Codec base64) {
        if (storage == null || cipher == null || base64 == null) {
            throw new IllegalArgumentException("SecretVaultHelper dependencies must not be null");
        }
        this.storage = storage;
        this.cipher = cipher;
        this.base64 = base64;
    }

    public String getLastError() {
        return lastError;
    }

    public void clearLastError() {
        lastError = "";
    }

    public static String hashOwnerScope(String ownerKey) {
        String clean = ownerKey != null ? ownerKey.trim().toLowerCase(Locale.US) : "";
        if (clean.isEmpty()) {
            clean = "anon";
        }
        try {
            byte[] d = MessageDigest.getInstance("SHA-256").digest(clean.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < 8 && i < d.length; i++) {
                sb.append(String.format(Locale.US, "%02x", d[i]));
            }
            return sb.toString();
        } catch (Exception e) {
            return Integer.toHexString(clean.hashCode());
        }
    }

    public static String scopedApiKeyPref(String ownerKey, String provider) {
        String p = provider == null ? "" : provider.trim().toLowerCase(Locale.US);
        return "cloud_api_key_u_" + hashOwnerScope(ownerKey) + "_" + p;
    }

    public static String legacyApiKeyPref(String provider) {
        String p = provider == null ? "" : provider.trim().toLowerCase(Locale.US);
        return "cloud_api_key_" + p;
    }

    /**
     * Encrypts plaintext using AES-GCM. Fails closed by throwing SecretStorageException
     * without returning plaintext if KeyStore/cipher operations fail.
     */
    public String encryptSecretOrThrow(String plain) {
        if (plain == null || plain.isEmpty()) {
            return "";
        }
        try {
            CipherPayload payload = cipher.encrypt(plain.getBytes(StandardCharsets.UTF_8));
            if (payload == null || payload.iv == null || payload.iv.length == 0
                    || payload.ciphertext == null || payload.ciphertext.length == 0) {
                throw new SecretStorageException("KeyStore encryption produced an invalid payload.");
            }
            clearLastError();
            return ENC_PREFIX + base64.encode(payload.iv) + ":" + base64.encode(payload.ciphertext);
        } catch (SecretStorageException sse) {
            lastError = sse.getMessage();
            throw sse;
        } catch (Exception e) {
            lastError = "Secure KeyStore encryption unavailable. Secret was not persisted.";
            throw new SecretStorageException(lastError);
        }
    }

    /**
     * Decrypts stored value. If stored value is legacy unencrypted data, attempts fail-closed
     * re-encryption migration to enc:v1: format before returning.
     */
    public String decryptSecret(String stored, String migratePrefKey) {
        if (stored == null || stored.isEmpty()) {
            return "";
        }
        if (!stored.startsWith(ENC_PREFIX)) {
            if (migratePrefKey == null || migratePrefKey.isEmpty()) {
                lastError = "Unencrypted secret rejected because migration key is absent.";
                return "";
            }
            try {
                String reEncrypted = encryptSecretOrThrow(stored);
                storage.putString(migratePrefKey, reEncrypted);
                clearLastError();
                return stored;
            } catch (SecretStorageException sse) {
                // Fail closed: remove plaintext legacy entry rather than exposing or leaving it active
                lastError = "Legacy secret migration failed because KeyStore encryption is unavailable.";
                storage.remove(migratePrefKey);
                return "";
            }
        }
        try {
            String[] parts = stored.split(":", 4);
            if (parts.length < 4) {
                lastError = "Malformed encrypted secret envelope.";
                return "";
            }
            byte[] iv = base64.decode(parts[2]);
            byte[] data = base64.decode(parts[3]);
            byte[] plainBytes = cipher.decrypt(iv, data);
            clearLastError();
            return new String(plainBytes, StandardCharsets.UTF_8);
        } catch (Exception e) {
            lastError = "Failed to decrypt secret from KeyStore.";
            return "";
        }
    }

    public boolean putEncryptedSecret(String prefKey, String plain) {
        if (prefKey == null || prefKey.trim().isEmpty()) {
            return false;
        }
        String clean = plain != null ? plain.trim() : "";
        if (clean.isEmpty()) {
            storage.remove(prefKey);
            clearLastError();
            return true;
        }
        try {
            String encrypted = encryptSecretOrThrow(clean);
            storage.putString(prefKey, encrypted);
            return true;
        } catch (SecretStorageException e) {
            return false;
        }
    }

    public String getEncryptedSecret(String prefKey) {
        if (prefKey == null || prefKey.trim().isEmpty()) {
            return "";
        }
        return decryptSecret(storage.getString(prefKey, ""), prefKey);
    }

    public boolean setUserScopedApiKey(String ownerKey, String provider, String rawKey) {
        String cleanOwner = ownerKey == null ? "" : ownerKey.trim();
        if (provider == null || provider.trim().isEmpty()
                || cleanOwner.isEmpty() || "anon".equalsIgnoreCase(cleanOwner)) {
            lastError = "Authenticated user scope is required to store API keys.";
            return false;
        }
        String cleanKey = rawKey != null ? rawKey.trim() : "";
        String scopedPref = scopedApiKeyPref(cleanOwner, provider);
        if (cleanKey.isEmpty()) {
            storage.remove(scopedPref);
            clearLastError();
            return true;
        }
        return putEncryptedSecret(scopedPref, cleanKey);
    }

    /**
     * Reads per-user encrypted API key. If absent and a legacy unscoped key exists for an
     * authenticated non-anonymous user, migrates it once into the user's encrypted slot and
     * removes the legacy unscoped key so it cannot leak to any other user.
     */
    public String getUserScopedApiKey(String ownerKey, String provider) {
        String cleanOwner = ownerKey == null ? "" : ownerKey.trim();
        if (provider == null || provider.trim().isEmpty()
                || cleanOwner.isEmpty() || "anon".equalsIgnoreCase(cleanOwner)) {
            return "";
        }
        String scopedPref = scopedApiKeyPref(cleanOwner, provider);
        String existing = storage.getString(scopedPref, "");
        if (existing != null && !existing.isEmpty()) {
            return decryptSecret(existing, scopedPref);
        }

        String legacyPref = legacyApiKeyPref(provider);
        String legacyRaw = storage.getString(legacyPref, "");
        if (legacyRaw == null || legacyRaw.isEmpty()) {
            return "";
        }

        String plainLegacy = decryptSecret(legacyRaw, legacyPref);
        storage.remove(legacyPref);
        if (plainLegacy.isEmpty()) {
            return "";
        }
        if (!putEncryptedSecret(scopedPref, plainLegacy)) {
            return "";
        }
        return plainLegacy;
    }

    public void clearUserScopedApiKey(String ownerKey, String provider) {
        String cleanOwner = ownerKey == null ? "" : ownerKey.trim();
        if (provider == null || provider.trim().isEmpty() || cleanOwner.isEmpty()) {
            return;
        }
        storage.remove(scopedApiKeyPref(cleanOwner, provider));
    }
}
