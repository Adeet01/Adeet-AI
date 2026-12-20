package com.adeet.ai;

import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.HashMap;
import java.util.Map;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Pure JVM regression test suite for Android SecretVaultHelper:
 * 1. Fails closed when KeyStore/cipher fails (never stores or returns plaintext).
 * 2. Refuses unencrypted legacy values if KeyStore encryption fails (wipes stale plaintext).
 * 3. Migrates legacy unscoped keys into the first authenticated owner's encrypted scope and deletes legacy entry.
 * 4. Enforces strict per-user key isolation across multiple users.
 */
public class SecretVaultSecurityTest {

    private static final class InMemoryStorage implements SecretVaultHelper.KeyValueStorage {
        final Map<String, String> map = new HashMap<>();

        @Override public String getString(String key, String defValue) {
            return map.containsKey(key) ? map.get(key) : defValue;
        }
        @Override public void putString(String key, String value) {
            map.put(key, value);
        }
        @Override public void remove(String key) {
            map.remove(key);
        }
    }

    private static final SecretVaultHelper.Base64Codec JVM_B64 = new SecretVaultHelper.Base64Codec() {
        @Override public String encode(byte[] data) { return Base64.getEncoder().encodeToString(data); }
        @Override public byte[] decode(String encoded) { return Base64.getDecoder().decode(encoded); }
    };

    private static SecretVaultHelper.SecretCipher workingAesGcmCipher() throws Exception {
        KeyGenerator kg = KeyGenerator.getInstance("AES");
        kg.init(256, new SecureRandom());
        final SecretKey key = kg.generateKey();
        return new SecretVaultHelper.SecretCipher() {
            @Override public SecretVaultHelper.CipherPayload encrypt(byte[] plaintext) throws Exception {
                Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
                c.init(Cipher.ENCRYPT_MODE, key);
                return new SecretVaultHelper.CipherPayload(c.getIV(), c.doFinal(plaintext));
            }
            @Override public byte[] decrypt(byte[] iv, byte[] ciphertext) throws Exception {
                Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
                c.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, iv));
                return c.doFinal(ciphertext);
            }
        };
    }

    private static SecretVaultHelper.SecretCipher failingCipher() {
        return new SecretVaultHelper.SecretCipher() {
            @Override public SecretVaultHelper.CipherPayload encrypt(byte[] plaintext) throws Exception {
                throw new SecurityException("Simulated AndroidKeyStore failure");
            }
            @Override public byte[] decrypt(byte[] iv, byte[] ciphertext) throws Exception {
                throw new SecurityException("Simulated AndroidKeyStore failure");
            }
        };
    }

    private static void assertTrue(boolean cond, String msg) {
        if (!cond) throw new AssertionError(msg);
    }

    public static void main(String[] args) throws Exception {
        // Test 1: Encryption failure MUST fail closed and never persist raw plaintext
        InMemoryStorage brokenStore = new InMemoryStorage();
        SecretVaultHelper brokenVault = new SecretVaultHelper(brokenStore, failingCipher(), JVM_B64);
        boolean threw = false;
        try {
            brokenVault.encryptSecretOrThrow("AIzaSySuperSecretKey123456");
        } catch (SecretVaultHelper.SecretStorageException expected) {
            threw = true;
            assertTrue(!expected.getMessage().contains("AIzaSy"), "Error must never echo raw key");
        }
        assertTrue(threw, "encryptSecretOrThrow must throw when cipher fails");
        boolean saved = brokenVault.setUserScopedApiKey("alice@example.com", "gemini", "AIzaSySuperSecretKey123456");
        assertTrue(!saved, "setUserScopedApiKey must return false on KeyStore failure");
        assertTrue(brokenStore.map.isEmpty(), "Failed encryption must never write raw API keys to preferences");
        assertTrue(!brokenVault.getLastError().isEmpty() && !brokenVault.getLastError().contains("AIzaSy"),
            "Safe error must be recorded without secret leak");

        // Test 2: Plaintext legacy value cannot survive broken KeyStore migration
        brokenStore.putString("cloud_api_key_gemini", "AIzaSyLegacyPlaintextKey");
        String readOnBroken = brokenVault.getUserScopedApiKey("alice@example.com", "gemini");
        assertTrue("".equals(readOnBroken), "Broken KeyStore must fail closed instead of returning plaintext legacy key");
        assertTrue(!brokenStore.map.containsKey("cloud_api_key_gemini"),
            "Stale plaintext legacy key must be wiped when migration encryption fails");

        // Test 3: Working KeyStore encrypts at rest and prevents cross-user access
        InMemoryStorage liveStore = new InMemoryStorage();
        SecretVaultHelper vault = new SecretVaultHelper(liveStore, workingAesGcmCipher(), JVM_B64);
        assertTrue(vault.setUserScopedApiKey("alice@example.com", "gemini", "AIzaSyAliceKey99999"),
            "Alice encrypted save must succeed");
        String aliceScopedPref = SecretVaultHelper.scopedApiKeyPref("alice@example.com", "gemini");
        String storedCipher = liveStore.getString(aliceScopedPref, "");
        assertTrue(storedCipher.startsWith("enc:v1:"), "Stored value must carry enc:v1 envelope");
        assertTrue(!storedCipher.contains("AIzaSyAliceKey"), "Raw key must not appear in stored preference");

        assertTrue("AIzaSyAliceKey99999".equals(vault.getUserScopedApiKey("alice@example.com", "gemini")),
            "Alice must decrypt her own key");
        assertTrue("".equals(vault.getUserScopedApiKey("bob@example.com", "gemini")),
            "Bob must NOT see Alice's scoped key");
        assertTrue(!vault.setUserScopedApiKey("anon", "gemini", "AIzaSyAnon"),
            "Anonymous scope must be rejected");
        assertTrue("".equals(vault.getUserScopedApiKey("", "gemini")),
            "Empty scope must be rejected");

        // Test 4: Safe one-time legacy unscoped migration for signed-in user only
        liveStore.putString("cloud_api_key_groq", "gsk_legacy_migrated_token_001");
        String migratedForAlice = vault.getUserScopedApiKey("alice@example.com", "groq");
        assertTrue("gsk_legacy_migrated_token_001".equals(migratedForAlice),
            "First authenticated user must receive migrated legacy key");
        assertTrue(!liveStore.map.containsKey("cloud_api_key_groq"),
            "Legacy unscoped pref must be deleted after migration");
        String aliceGroqCipher = liveStore.getString(SecretVaultHelper.scopedApiKeyPref("alice@example.com", "groq"), "");
        assertTrue(aliceGroqCipher.startsWith("enc:v1:"), "Migrated key must be stored encrypted");
        assertTrue("".equals(vault.getUserScopedApiKey("bob@example.com", "groq")),
            "Second user must NEVER inherit migrated legacy key");

        System.out.println("PASS: All 4 Android SecretVaultSecurityTest cases passed.");
    }
}
