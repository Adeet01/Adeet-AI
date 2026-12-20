package com.adeet.ai;

import android.accounts.AccountManager;
import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.speech.RecognizerIntent;
import android.util.Log;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.ConsoleMessage;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.util.ArrayList;
import org.json.JSONObject;

public class MainActivity extends Activity {

    private static final String TAG = "AdeetAI";
    public static final int PERMISSION_REQ_CODE = 1001;
    public static final int SPEECH_REQ_CODE = 2001;
    public static final int FILE_CHOOSER_REQ_CODE = 3001;
    public static final int CREATE_DOCUMENT_REQ_CODE = 4001;
    public static final int GOOGLE_ACCOUNT_CHOOSER_REQ_CODE = 5001;
    public static final int MEDIA_PROJECTION_REQ_CODE = 6001;

    private WebView webView;
    private WebAppInterface webAppInterface;
    private ValueCallback<Uri[]> filePathCallback;
    private BroadcastReceiver wakeWordReceiver;
    private volatile boolean pageLoaded = false;
    private String pendingWakeCommand = null;
    private String pendingWakePhrase = "Adeet";
    private String pendingOAuthRedirect = null;
    private boolean pendingBootWakeStart = false;
    private boolean pendingOpenCallRecordings = false;
    private String pendingCallAssistantJson = null;
    private String pendingInsetsJson = null;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        try {
            webView = new WebView(this);
            String savedTheme = getSharedPreferences("adeet_ai_prefs", MODE_PRIVATE).getString("ui_theme", "light");
            webView.setBackgroundColor(Color.parseColor("dark".equalsIgnoreCase(savedTheme) ? "#1E1915" : "#F8F3EA"));
            webView.setHorizontalScrollBarEnabled(false);
            webView.setVerticalScrollBarEnabled(false);
            webView.setOverScrollMode(View.OVER_SCROLL_NEVER);

            WebSettings settings = webView.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setDatabaseEnabled(true);
            settings.setAllowFileAccess(true);
            settings.setAllowContentAccess(true);
            settings.setAllowFileAccessFromFileURLs(true);
            settings.setAllowUniversalAccessFromFileURLs(true);
            settings.setCacheMode(WebSettings.LOAD_DEFAULT);
            settings.setUseWideViewPort(true);
            settings.setLoadWithOverviewMode(true);
            settings.setSupportZoom(false);
            settings.setBuiltInZoomControls(false);
            settings.setDisplayZoomControls(false);
            settings.setLayoutAlgorithm(WebSettings.LayoutAlgorithm.NORMAL);
            settings.setMediaPlaybackRequiresUserGesture(false);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
            }

            webView.setWebViewClient(new WebViewClient() {
                @Override
                public void onPageFinished(WebView view, String url) {
                    super.onPageFinished(view, url);
                    pageLoaded = true;
                    if (pendingWakeCommand != null) {
                        final String cmd = pendingWakeCommand;
                        final String phrase = pendingWakePhrase;
                        pendingWakeCommand = null;
                        emitJs("if (typeof window.onNativeWakeWordDetected === 'function') { window.onNativeWakeWordDetected(" + JSONObject.quote(cmd) + ", " + JSONObject.quote(phrase != null ? phrase : "Adeet") + "); }");
                    }
                    if (pendingBootWakeStart) {
                        pendingBootWakeStart = false;
                        if (webAppInterface != null) webAppInterface.startWakeWordService();
                    }
                    if (pendingOpenCallRecordings) {
                        pendingOpenCallRecordings = false;
                        emitJs("if (typeof window.onNativeOpenCallRecordings === 'function') { window.onNativeOpenCallRecordings(); }");
                    }
                    if (pendingCallAssistantJson != null) {
                        final String caJson = pendingCallAssistantJson;
                        pendingCallAssistantJson = null;
                        emitJs("if (typeof window.onNativeCallAssistantEvent === 'function') { window.onNativeCallAssistantEvent(" + caJson + "); }");
                    }
                    if (pendingOAuthRedirect != null) {
                        final String oauthUri = pendingOAuthRedirect;
                        pendingOAuthRedirect = null;
                        emitJs("if (typeof window.onNativeGoogleOAuthRedirect === 'function') { window.onNativeGoogleOAuthRedirect(" + JSONObject.quote(oauthUri) + "); }");
                    }
                    if (pendingInsetsJson != null) {
                        final String inj = pendingInsetsJson;
                        emitJs("if (typeof window.onNativeWindowInsets === 'function') { window.onNativeWindowInsets(" + inj + "); }");
                    }
                }

                @Override
                public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    if (request != null && request.getUrl() != null) {
                        String target = request.getUrl().toString();
                        if (target.startsWith("https://accounts.google.com/o/oauth2/")
                                || target.startsWith("https://www.facebook.com/")
                                || target.startsWith("https://www.reddit.com/api/v1/authorize")) {
                            if (webAppInterface != null && webAppInterface.openOAuthBrowser(target)) {
                                return true;
                            }
                        }
                    }
                    return false;
                }

                @Override
                public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                    super.onReceivedError(view, request, error);
                    Log.w(TAG, "WebView error: " + (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? error.getDescription() : ""));
                }
            });

            webView.setWebChromeClient(new WebChromeClient() {
                @Override
                public void onPermissionRequest(PermissionRequest request) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                        request.grant(request.getResources());
                    }
                }

                @Override
                public boolean onShowFileChooser(
                    WebView view,
                    ValueCallback<Uri[]> filePathCb,
                    FileChooserParams fileChooserParams
                ) {
                    if (filePathCallback != null) {
                        filePathCallback.onReceiveValue(null);
                    }
                    filePathCallback = filePathCb;
                    try {
                        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
                        intent.addCategory(Intent.CATEGORY_OPENABLE);
                        intent.setType("*/*");
                        String[] mimeTypes = {"image/*", "application/pdf", "text/*", "application/json", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"};
                        intent.putExtra(Intent.EXTRA_MIME_TYPES, mimeTypes);
                        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                        startActivityForResult(Intent.createChooser(intent, "Attach Image or Document"), FILE_CHOOSER_REQ_CODE);
                        return true;
                    } catch (Exception e) {
                        Log.w(TAG, "File chooser launch failed", e);
                        if (filePathCallback != null) {
                            filePathCallback.onReceiveValue(null);
                            filePathCallback = null;
                        }
                        return false;
                    }
                }

                @Override
                public boolean onConsoleMessage(ConsoleMessage cm) {
                    Log.d(TAG, "[JS Console] " + cm.message() + " -- From line " + cm.lineNumber() + " of " + cm.sourceId());
                    return true;
                }
            });

            webAppInterface = new WebAppInterface(this, webView);
            webView.addJavascriptInterface(webAppInterface, "AdeetNative");

            setContentView(webView);
            installWindowInsetsBridge();
            configureWindowAppearance();
            checkRuntimePermissions();
            registerWakeWordReceiver();
            handleWakeIntent(getIntent());
            loadApplication();

        } catch (Exception e) {
            Log.e(TAG, "Fatal error in onCreate", e);
        }
    }

    public void emitJs(final String script) {
        if (webView == null) return;
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (webView != null) {
                    webView.evaluateJavascript(script, null);
                }
            }
        });
    }

    private void installWindowInsetsBridge() {
        if (webView == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.KITKAT_WATCH) return;
        webView.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override
            public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                try {
                    float density = getResources().getDisplayMetrics().density;
                    if (density <= 0f) density = 1f;
                    int safeTopPx = 0;
                    int safeBottomPx = 0;
                    int imeBottomPx = 0;
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        android.graphics.Insets sys = insets.getInsets(
                            WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                        );
                        android.graphics.Insets ime = insets.getInsets(WindowInsets.Type.ime());
                        safeTopPx = sys.top;
                        safeBottomPx = sys.bottom;
                        imeBottomPx = ime.bottom;
                    } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                        safeTopPx = insets.getSystemWindowInsetTop();
                        safeBottomPx = insets.getSystemWindowInsetBottom();
                    }
                    final int safeTopDp = Math.round(safeTopPx / density);
                    final int safeBottomDp = Math.round(safeBottomPx / density);
                    final int imeBottomDp = Math.round(imeBottomPx / density);
                    final String inj = "{safeTop:" + safeTopDp + ",safeBottom:" + safeBottomDp + ",imeBottom:" + imeBottomDp + "}";
                    pendingInsetsJson = inj;
                    if (pageLoaded) {
                        emitJs("if (typeof window.onNativeWindowInsets === 'function') { window.onNativeWindowInsets(" + inj + "); }");
                    }
                } catch (Exception ignored) {}
                return v.onApplyWindowInsets(insets);
            }
        });
        webView.requestApplyInsets();
    }

    private void configureWindowAppearance() {
        String savedTheme = getSharedPreferences("adeet_ai_prefs", MODE_PRIVATE).getString("ui_theme", "light");
        applySystemBarTheme(savedTheme);
    }

    public void applySystemBarTheme(final String themeMode) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    boolean isLight = !"dark".equalsIgnoreCase(themeMode);
                    int barColor = Color.parseColor(isLight ? "#F8F3EA" : "#1E1915");
                    if (webView != null) {
                        webView.setBackgroundColor(barColor);
                    }
                    Window window = getWindow();
                    if (window == null) return;
                    window.setStatusBarColor(barColor);
                    window.setNavigationBarColor(barColor);

                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        WindowInsetsController controller = window.getInsetsController();
                        if (controller != null) {
                            int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                                | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                            controller.setSystemBarsAppearance(isLight ? mask : 0, mask);
                        }
                    } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                        View decor = window.getDecorView();
                        if (decor != null) {
                            int flags = decor.getSystemUiVisibility();
                            if (isLight) {
                                flags |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
                                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                                    flags |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
                                }
                            } else {
                                flags &= ~View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
                                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                                    flags &= ~View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
                                }
                            }
                            decor.setSystemUiVisibility(flags);
                        }
                    }
                } catch (Exception e) {
                    Log.w(TAG, "Failed to configure insets controller", e);
                }
            }
        });
    }

    public boolean hasAudioPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return true;
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    public void requestAudioPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, PERMISSION_REQ_CODE);
        }
    }

    public void requestCallPermissions() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            java.util.List<String> needed = new java.util.ArrayList<String>();
            if (checkSelfPermission(Manifest.permission.READ_PHONE_STATE) != PackageManager.PERMISSION_GRANTED) {
                needed.add(Manifest.permission.READ_PHONE_STATE);
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
                checkSelfPermission(Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED) {
                needed.add(Manifest.permission.ANSWER_PHONE_CALLS);
            }
            if (checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
                needed.add(Manifest.permission.READ_CONTACTS);
            }
            if (!needed.isEmpty()) {
                requestPermissions(needed.toArray(new String[0]), PERMISSION_REQ_CODE + 1);
            }
        }
    }

    public void requestContactsPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M &&
            checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.READ_CONTACTS}, PERMISSION_REQ_CODE + 2);
        }
    }

    public void requestCalendarPermissions() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            java.util.List<String> needed = new java.util.ArrayList<String>();
            if (checkSelfPermission(Manifest.permission.READ_CALENDAR) != PackageManager.PERMISSION_GRANTED) {
                needed.add(Manifest.permission.READ_CALENDAR);
            }
            if (checkSelfPermission(Manifest.permission.WRITE_CALENDAR) != PackageManager.PERMISSION_GRANTED) {
                needed.add(Manifest.permission.WRITE_CALENDAR);
            }
            if (!needed.isEmpty()) {
                requestPermissions(needed.toArray(new String[0]), PERMISSION_REQ_CODE + 3);
            }
        }
    }

    private void checkRuntimePermissions() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            java.util.List<String> permissions = new java.util.ArrayList<String>();
            permissions.add(Manifest.permission.RECORD_AUDIO);
            if (Build.VERSION.SDK_INT >= 33) {
                permissions.add(Manifest.permission.POST_NOTIFICATIONS);
            }
            android.content.SharedPreferences p = getSharedPreferences("adeet_ai_prefs", MODE_PRIVATE);
            if (p.getBoolean("call_convo_enabled", false) || p.getBoolean("call_recording_pref", false)) {
                permissions.add(Manifest.permission.READ_PHONE_STATE);
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    permissions.add(Manifest.permission.ANSWER_PHONE_CALLS);
                }
            }

            boolean needsReq = false;
            for (String perm : permissions) {
                if (checkSelfPermission(perm) != PackageManager.PERMISSION_GRANTED) {
                    needsReq = true;
                    break;
                }
            }
            if (needsReq) {
                requestPermissions(permissions.toArray(new String[0]), PERMISSION_REQ_CODE);
            }
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (permissions != null && grantResults != null) {
            for (int i = 0; i < permissions.length && i < grantResults.length; i++) {
                boolean granted = (grantResults[i] == PackageManager.PERMISSION_GRANTED);
                if (Manifest.permission.RECORD_AUDIO.equals(permissions[i])) {
                    emitJs("if (typeof window.onNativePermissionResult === 'function') { window.onNativePermissionResult('audio', " + (granted ? "true" : "false") + "); }");
                } else if (Manifest.permission.READ_PHONE_STATE.equals(permissions[i]) || Manifest.permission.ANSWER_PHONE_CALLS.equals(permissions[i])) {
                    emitJs("if (typeof window.onNativePermissionResult === 'function') { window.onNativePermissionResult('calls', " + (granted ? "true" : "false") + "); }");
                } else if (Manifest.permission.READ_CONTACTS.equals(permissions[i])) {
                    emitJs("if (typeof window.onNativePermissionResult === 'function') { window.onNativePermissionResult('contacts', " + (granted ? "true" : "false") + "); }");
                } else if (Manifest.permission.WRITE_CALENDAR.equals(permissions[i]) || Manifest.permission.READ_CALENDAR.equals(permissions[i])) {
                    emitJs("if (typeof window.onNativePermissionResult === 'function') { window.onNativePermissionResult('calendar', " + (granted ? "true" : "false") + "); }");
                }
            }
        }
    }

    private void loadApplication() {
        webView.loadUrl("file:///android_asset/www/index.html");
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleWakeIntent(intent);
    }

    private void handleWakeIntent(Intent intent) {
        if (intent == null) return;
        Uri data = intent.getData();
        if (data != null && ("com.adeet.ai".equals(data.getScheme()) || (data.getScheme() != null && data.getScheme().startsWith("com.googleusercontent.apps.")))) {
            String uriStr = data.toString();
            intent.setData(null);
            if (pageLoaded) {
                emitJs("if (typeof window.onNativeGoogleOAuthRedirect === 'function') { window.onNativeGoogleOAuthRedirect(" + JSONObject.quote(uriStr) + "); }");
            } else {
                pendingOAuthRedirect = uriStr;
            }
            return;
        }
        if (intent.getBooleanExtra("start_wake_after_boot", false)) {
            intent.removeExtra("start_wake_after_boot");
            if (webAppInterface != null && hasAudioPermission()) {
                webAppInterface.startWakeWordService();
            } else {
                pendingBootWakeStart = true;
            }
            return;
        }
        if (intent.getBooleanExtra("open_call_recordings", false)) {
            intent.removeExtra("open_call_recordings");
            if (pageLoaded) {
                emitJs("if (typeof window.onNativeOpenCallRecordings === 'function') { window.onNativeOpenCallRecordings(); }");
            } else {
                pendingOpenCallRecordings = true;
            }
            return;
        }
        String callAssistState = intent.getStringExtra("call_assistant_state");
        if (callAssistState != null && !callAssistState.isEmpty()) {
            String caller = intent.getStringExtra("call_assistant_caller");
            String number = intent.getStringExtra("call_assistant_number");
            String source = intent.getStringExtra("call_assistant_source");
            boolean isVoip = intent.getBooleanExtra("call_assistant_voip", false);
            intent.removeExtra("call_assistant_state");
            try {
                JSONObject o = new JSONObject();
                o.put("type", callAssistState);
                o.put("caller", caller != null ? caller : "Incoming Call");
                o.put("number", number != null ? number : "");
                o.put("sourceApp", source != null ? source : (isVoip ? "WhatsApp Call" : "SIM Call"));
                o.put("isVoip", isVoip);
                o.put("flag", true);
                o.put("message", "Call assistant ready.");
                String payload = o.toString();
                if (pageLoaded) {
                    emitJs("if (typeof window.onNativeCallAssistantEvent === 'function') { window.onNativeCallAssistantEvent(" + payload + "); }");
                } else {
                    pendingCallAssistantJson = payload;
                }
            } catch (Exception ignored) {}
            return;
        }
        if (intent.getBooleanExtra("wake_word_triggered", false)) {
            String cmd = intent.getStringExtra("wake_command");
            String phrase = intent.getStringExtra("wake_phrase");
            if (cmd == null) cmd = "";
            if (phrase == null) phrase = "Adeet";
            intent.removeExtra("wake_word_triggered");
            if (pageLoaded) {
                emitJs("if (typeof window.onNativeWakeWordDetected === 'function') { window.onNativeWakeWordDetected(" + JSONObject.quote(cmd) + ", " + JSONObject.quote(phrase) + "); }");
            } else {
                pendingWakeCommand = cmd;
                pendingWakePhrase = phrase;
            }
        }
    }

    private void registerWakeWordReceiver() {
        if (wakeWordReceiver != null) return;
        wakeWordReceiver = new BroadcastReceiver() {
            @Override
            public void onReceive(Context context, Intent intent) {
                if (intent == null) return;
                String act = intent.getAction();
                if (WakeWordService.BROADCAST_TRIGGERED.equals(act)) {
                    String cmd = intent.getStringExtra("command");
                    String phrase = intent.getStringExtra("wake_phrase");
                    if (cmd == null) cmd = "";
                    if (phrase == null) phrase = "Adeet";
                    emitJs("if (typeof window.onNativeWakeWordDetected === 'function') { window.onNativeWakeWordDetected(" + JSONObject.quote(cmd) + ", " + JSONObject.quote(phrase) + "); }");
                } else if (CallAssistantService.BROADCAST_CALL_UI.equals(act)) {
                    String payload = intent.getStringExtra("payload");
                    if (payload != null && !payload.isEmpty()) {
                        emitJs("if (typeof window.onNativeCallAssistantEvent === 'function') { window.onNativeCallAssistantEvent(" + payload + "); }");
                    }
                } else if (CallAssistantService.BROADCAST_FORCE_STOP_TTS.equals(act)) {
                    if (webAppInterface != null) {
                        webAppInterface.onCallEndedCleanup();
                    }
                    emitJs("if (typeof window.onNativeForceStopSpeech === 'function') { window.onNativeForceStopSpeech(); }");
                } else if (WakeWordService.BROADCAST_STATE.equals(act)) {
                    String st = intent.getStringExtra("state");
                    String msg = intent.getStringExtra("message");
                    emitJs("if (typeof window.onNativeWakeWordState === 'function') { window.onNativeWakeWordState(" +
                        JSONObject.quote(st != null ? st : "") + ", " + JSONObject.quote(msg != null ? msg : "") + "); }");
                } else if (WakeWordService.BROADCAST_CALL_PAUSE.equals(act)) {
                    boolean inCall = intent.getBooleanExtra("in_call", false);
                    if (inCall && webAppInterface != null && !webAppInterface.isCallAssistantActive() && !webAppInterface.isInCallSpeechActive()) {
                        webAppInterface.stopSpeaking();
                    }
                    emitJs("if (typeof window.onNativeCallState === 'function') { window.onNativeCallState(" + (inCall ? "true" : "false") + "); }");
                }
            }
        };
        IntentFilter filter = new IntentFilter();
        filter.addAction(WakeWordService.BROADCAST_TRIGGERED);
        filter.addAction(WakeWordService.BROADCAST_STATE);
        filter.addAction(WakeWordService.BROADCAST_CALL_PAUSE);
        filter.addAction(CallAssistantService.BROADCAST_CALL_UI);
        filter.addAction(CallAssistantService.BROADCAST_FORCE_STOP_TTS);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(wakeWordReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(wakeWordReceiver, filter);
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == CREATE_DOCUMENT_REQ_CODE) {
            if (resultCode == RESULT_OK && data != null && data.getData() != null && webAppInterface != null) {
                webAppInterface.handleSafResult(data.getData());
            }
            return;
        }
        if (requestCode == MEDIA_PROJECTION_REQ_CODE) {
            if (resultCode == RESULT_OK && data != null) {
                Intent svc = new Intent(this, AdeetMediaProjectionService.class);
                svc.setAction(AdeetMediaProjectionService.ACTION_INIT_PROJECTION);
                svc.putExtra("resultCode", resultCode);
                svc.putExtra("resultData", data);
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(svc);
                else startService(svc);
            }
            emitJs("if(typeof window.onNativeMediaProjectionResult==='function'){window.onNativeMediaProjectionResult(" + (resultCode == RESULT_OK) + ");}");
            return;
        }
        if (requestCode == FILE_CHOOSER_REQ_CODE) {
            Uri[] results = null;
            if (resultCode == RESULT_OK && data != null) {
                ClipData clip = data.getClipData();
                if (clip != null && clip.getItemCount() > 0) {
                    results = new Uri[clip.getItemCount()];
                    for (int i = 0; i < clip.getItemCount(); i++) {
                        results[i] = clip.getItemAt(i).getUri();
                    }
                } else if (data.getData() != null) {
                    results = new Uri[]{data.getData()};
                }
            }
            if (filePathCallback != null) {
                filePathCallback.onReceiveValue(results);
                filePathCallback = null;
            }
            return;
        }

        if (requestCode == GOOGLE_ACCOUNT_CHOOSER_REQ_CODE) {
            if (resultCode == RESULT_OK && data != null) {
                String accName = data.getStringExtra(AccountManager.KEY_ACCOUNT_NAME);
                if (webAppInterface != null) webAppInterface.onGoogleAccountChosen(accName != null ? accName : "");
            } else {
                if (webAppInterface != null) webAppInterface.onGoogleAccountChooserCancelled();
            }
            return;
        }
        if (requestCode == SPEECH_REQ_CODE) {
            if (WakeWordService.isRunning()) {
                try {
                    Intent r = new Intent(this, WakeWordService.class);
                    r.setAction(WakeWordService.ACTION_RESUME_AFTER_STT);
                    startService(r);
                } catch (Exception ignored) {}
            }
            if (resultCode == RESULT_OK && data != null) {
                ArrayList<String> results = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
                String spokenText = (results != null && !results.isEmpty() && results.get(0) != null) ? results.get(0).trim() : "";
                if (!spokenText.isEmpty()) {
                    String quoted = JSONObject.quote(spokenText);
                    emitJs("if (typeof window.onNativeSpeechResult === 'function') { window.onNativeSpeechResult(" + quoted + "); }");
                } else {
                    emitJs("if (typeof window.onNativeSpeechState === 'function') { window.onNativeSpeechState('silence', 'No speech detected.'); }");
                }
            } else {
                emitJs("if (typeof window.onNativeSpeechState === 'function') { window.onNativeSpeechState('cancelled', 'Speech input cancelled.'); }");
            }
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null) {
            webView.evaluateJavascript(
                "(function() { " +
                "  if (typeof window.handleNativeBack === 'function') { " +
                "    return window.handleNativeBack(); " +
                "  } " +
                "  return false; " +
                "})()",
                new ValueCallback<String>() {
                    @Override
                    public void onReceiveValue(String value) {
                        if ("false".equals(value) || "null".equals(value)) {
                            if (webView.canGoBack()) {
                                webView.goBack();
                            } else {
                                moveTaskToBack(true);
                            }
                        }
                    }
                }
            );
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (pageLoaded) {
            emitJs("if (typeof window.onNativeActivityResumed === 'function') { window.onNativeActivityResumed(); }");
        }
    }

    @Override
    protected void onPause() {
        if (pageLoaded) {
            emitJs("if (typeof window.onNativeActivityPaused === 'function') { window.onNativeActivityPaused(); }");
        }
        if (webAppInterface != null) {
            if (!isChangingConfigurations() && webAppInterface.isInlineSpeechSessionPending()) {
                webAppInterface.cancelSpeechInputForLifecycle("activity_pause");
            }
            webAppInterface.ensureOwnerMicRestored("activity_pause");
        }
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        try {
            if (wakeWordReceiver != null) {
                unregisterReceiver(wakeWordReceiver);
                wakeWordReceiver = null;
            }
        } catch (Exception ignored) {}
        if (webAppInterface != null) {
            webAppInterface.destroy();
        }
        super.onDestroy();
    }
}
