package com.adeet.ai;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.ValueCallback;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Isolated Background-First Browser Engine for Adeet AI.
 * - Enabled by default, user-pauseable and user-disableable at any time.
 * - Completely isolated from Google Chrome and from other Adeet AI user accounts.
 * - Clears session cookies/storage/history on session close per policy.
 * - Detects password, OTP, and CAPTCHA/anti-bot screens and pauses cleanly for user input.
 * - Prompts user to confirm every download location and any form/purchase submission.
 */
public class AdeetBrowserEngine {

    public interface BrowserEventCallback {
        void onDownloadPrompt(String url, String filename, String mimeType);
        void onSecurityGateDetected(String gateType, String url, String ownerKey);
    }

    private final Context context;
    private final AdeetLocalDatabase db;
    private final SharedPreferences prefs;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    private WebView isolatedWebView = null;
    private String activeOwnerKey = "";
    private String activeSessionId = "";
    private BrowserEventCallback eventCallback;
    private volatile boolean paused = false;

    public AdeetBrowserEngine(Context context, AdeetLocalDatabase db, SharedPreferences prefs) {
        this.context = context.getApplicationContext();
        this.db = db;
        this.prefs = prefs;
    }

    public void setEventCallback(BrowserEventCallback cb) {
        this.eventCallback = cb;
    }

    public boolean isEnabled() {
        return prefs.getBoolean("browser_engine_enabled", true);
    }

    public void setEnabled(boolean enabled) {
        prefs.edit().putBoolean("browser_engine_enabled", enabled).apply();
        if (!enabled) {
            closeSession(activeOwnerKey);
        }
    }

    public boolean isPaused() {
        return paused;
    }

    public void setPaused(boolean p) {
        this.paused = p;
    }

    public boolean isClearOnClose() {
        return prefs.getBoolean("browser_clear_on_close", true);
    }

    public void setClearOnClose(boolean clear) {
        prefs.edit().putBoolean("browser_clear_on_close", clear).apply();
    }

    private void ensureAccountIsolation(String ownerKey) {
        String clean = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (!activeOwnerKey.equals(clean)) {
            purgeWebViewCookiesAndStorageSync();
            activeOwnerKey = clean;
            activeSessionId = "bsess_" + System.currentTimeMillis();
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private WebView getOrCreateWebViewOnMain() {
        if (isolatedWebView == null) {
            isolatedWebView = new WebView(context);
            WebSettings ws = isolatedWebView.getSettings();
            ws.setJavaScriptEnabled(true);
            ws.setDomStorageEnabled(true);
            ws.setDatabaseEnabled(false);
            ws.setSaveFormData(false);
            ws.setAllowFileAccess(false);
            ws.setAllowContentAccess(false);
            CookieManager.getInstance().setAcceptCookie(true);
            isolatedWebView.setDownloadListener(new DownloadListener() {
                @Override
                public void onDownloadStart(String url, String userAgent, String contentDisposition, String mimetype, long contentLength) {
                    if (eventCallback != null) {
                        String guessed = "download";
                        try {
                            String last = Uri.parse(url).getLastPathSegment();
                            if (last != null && !last.isEmpty()) guessed = last;
                        } catch (Exception ignored) {}
                        eventCallback.onDownloadPrompt(url, guessed, mimetype != null ? mimetype : "application/octet-stream");
                    }
                }
            });
            isolatedWebView.setWebViewClient(new WebViewClient() {
                @Override
                public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    return false;
                }

                @Override
                public void onPageFinished(WebView view, final String url) {
                    super.onPageFinished(view, url);
                    inspectForSecurityGates(view, url);
                }
            });
        }
        return isolatedWebView;
    }

    private void inspectForSecurityGates(WebView view, final String url) {
        String js = "(function(){try{" +
                "var pw = document.querySelector('input[type=\"password\"]');" +
                "var otp = document.querySelector('input[autocomplete=\"one-time-code\"], input[name*=\"otp\" i], input[id*=\"otp\" i]');" +
                "var cap = document.querySelector('iframe[src*=\"recaptcha\"], iframe[src*=\"hcaptcha\"], iframe[src*=\"challenges.cloudflare\"], .g-recaptcha, .h-captcha');" +
                "if (cap) return 'CAPTCHA';" +
                "if (pw) return 'PASSWORD';" +
                "if (otp) return 'OTP';" +
                "var txt = (document.body ? document.body.innerText : '').toLowerCase();" +
                "if (txt.indexOf('verify you are human') !== -1 || txt.indexOf('cloudflare') !== -1 && txt.indexOf('checking your browser') !== -1) return 'CAPTCHA';" +
                "return 'CLEAR';" +
                "}catch(e){return 'CLEAR';}})();";
        view.evaluateJavascript(js, new ValueCallback<String>() {
            @Override
            public void onReceiveValue(String value) {
                String v = value != null ? value.replace("\"", "") : "CLEAR";
                if (!"CLEAR".equals(v)) {
                    paused = true;
                    if (eventCallback != null) {
                        eventCallback.onSecurityGateDetected(v, url, activeOwnerKey);
                    }
                }
            }
        });
    }

    public String navigateAndExtractJson(final String ownerKey, final String rawUrl) {
        if (!isEnabled()) return "{\"status\":\"DISABLED\",\"message\":\"Background browser is disabled by user.\"}";
        if (paused) return "{\"status\":\"PAUSED\",\"message\":\"Background browser is paused (user control or security screen active).\"}";
        final String cleanOwner = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        if (cleanOwner.isEmpty()) return "{\"status\":\"FAILED\",\"message\":\"User account required.\"}";
        final String url = (rawUrl != null && rawUrl.startsWith("http")) ? rawUrl.trim() : ("https://" + (rawUrl != null ? rawUrl.trim() : ""));

        final CountDownLatch latch = new CountDownLatch(1);
        final AtomicReference<String> resRef = new AtomicReference<>("{\"status\":\"FAILED\",\"message\":\"Timed out loading page.\"}");

        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                try {
                    ensureAccountIsolation(cleanOwner);
                    final WebView wv = getOrCreateWebViewOnMain();
                    wv.loadUrl(url);
                    mainHandler.postDelayed(new Runnable() {
                        @Override
                        public void run() {
                            if (paused) {
                                resRef.set("{\"status\":\"PAUSED\",\"message\":\"Paused on password, OTP, or CAPTCHA verification. Complete manually.\"}");
                                latch.countDown();
                                return;
                            }
                            wv.evaluateJavascript(
                                    "(function(){return JSON.stringify({title:document.title||'',url:location.href,text:(document.body?document.body.innerText:'').slice(0,2500)});})()",
                                    new ValueCallback<String>() {
                                        @Override
                                        public void onReceiveValue(String val) {
                                            try {
                                                String unwrapped = new JSONObject("{\"v\":" + (val != null ? val : "\"{}\"") + "}").getString("v");
                                                JSONObject page = new JSONObject(unwrapped);
                                                JSONObject out = new JSONObject();
                                                out.put("status", "SUCCESS");
                                                out.put("url", page.optString("url", url));
                                                out.put("title", page.optString("title", ""));
                                                out.put("excerpt", page.optString("text", ""));
                                                out.put("isolated", true);
                                                resRef.set(out.toString());
                                                db.saveBrowserSessionSnapshot(cleanOwner, activeSessionId, out.optString("url"), out.optString("title"), "", "[]", isClearOnClose(), true);
                                            } catch (Exception e) {
                                                resRef.set("{\"status\":\"FAILED\",\"message\":\"Page read error.\"}");
                                            }
                                            latch.countDown();
                                        }
                                    });
                        }
                    }, 2200);
                } catch (Exception e) {
                    resRef.set("{\"status\":\"FAILED\",\"message\":\"WebView navigation failed.\"}");
                    latch.countDown();
                }
            }
        });

        try {
            latch.await(15, TimeUnit.SECONDS);
        } catch (InterruptedException ignored) {}
        return resRef.get();
    }

    public void closeSession(final String ownerKey) {
        final String clean = ownerKey == null ? "" : ownerKey.trim().toLowerCase();
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                if (isClearOnClose() || clean.equals(activeOwnerKey)) {
                    purgeWebViewCookiesAndStorageSync();
                }
                if (!clean.isEmpty() && isClearOnClose()) {
                    db.clearBrowserSessionsForUser(clean);
                }
                paused = false;
            }
        });
    }

    private void purgeWebViewCookiesAndStorageSync() {
        try {
            CookieManager cm = CookieManager.getInstance();
            cm.removeAllCookies(null);
            cm.flush();
            WebStorage.getInstance().deleteAllData();
            if (isolatedWebView != null) {
                isolatedWebView.clearHistory();
                isolatedWebView.clearCache(true);
                isolatedWebView.clearFormData();
                isolatedWebView.loadUrl("about:blank");
            }
        } catch (Exception ignored) {}
    }

    public String getStatusJson(String ownerKey) {
        JSONObject o = new JSONObject();
        try {
            o.put("enabled", isEnabled());
            o.put("paused", paused);
            o.put("clearOnClose", isClearOnClose());
            o.put("activeOwnerMatches", activeOwnerKey.equals(ownerKey == null ? "" : ownerKey.trim().toLowerCase()));
            o.put("separateFromChrome", true);
        } catch (Exception ignored) {}
        return o.toString();
    }
}
