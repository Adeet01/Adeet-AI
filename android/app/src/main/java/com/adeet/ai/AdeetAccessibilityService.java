package com.adeet.ai;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.app.KeyguardManager;
import android.content.Context;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Build;
import android.os.Bundle;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * User-approved Android Accessibility Service for assisted UI automation.
 * Strictly pauses when the device is locked or a password/OTP/biometric screen is visible.
 * Supports immediate emergency stop.
 */
public class AdeetAccessibilityService extends AccessibilityService {

    private static volatile AdeetAccessibilityService instance;
    private static final AtomicBoolean emergencyStopped = new AtomicBoolean(false);

    public static AdeetAccessibilityService getInstance() {
        return instance;
    }

    public static boolean isServiceEnabled() {
        return instance != null;
    }

    public static void triggerEmergencyStop() {
        emergencyStopped.set(true);
    }

    public static void resetEmergencyStop() {
        emergencyStopped.set(false);
    }

    public static boolean isEmergencyStopped() {
        return emergencyStopped.get();
    }

    @Override
    public void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
        emergencyStopped.set(false);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // Event-driven updates kept minimal to preserve battery
    }

    @Override
    public void onInterrupt() {
        emergencyStopped.set(true);
    }

    @Override
    public void onDestroy() {
        instance = null;
        super.onDestroy();
    }

    public boolean isDeviceLocked() {
        try {
            KeyguardManager km = (KeyguardManager) getSystemService(Context.KEYGUARD_SERVICE);
            return km != null && km.isKeyguardLocked();
        } catch (Exception ignored) {
            return true;
        }
    }

    public boolean hasSensitiveAuthScreen() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return false;
        try {
            return scanSensitiveNode(root, 0);
        } finally {
            try { root.recycle(); } catch (Exception ignored) {}
        }
    }

    private boolean scanSensitiveNode(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 14) return false;
        if (node.isPassword()) return true;
        String text = node.getText() != null ? node.getText().toString().toLowerCase(Locale.US) : "";
        String desc = node.getContentDescription() != null ? node.getContentDescription().toString().toLowerCase(Locale.US) : "";
        String vid = node.getViewIdResourceName() != null ? node.getViewIdResourceName().toLowerCase(Locale.US) : "";
        String combined = text + " " + desc + " " + vid;
        if (combined.contains("one-time") || combined.contains("enter otp") || combined.contains("verification code")
                || combined.contains("fingerprint") || combined.contains("biometric")
                || combined.contains("enter pin") || combined.contains("password")) {
            return true;
        }
        int cnt = node.getChildCount();
        for (int i = 0; i < cnt; i++) {
            AccessibilityNodeInfo ch = node.getChild(i);
            if (ch != null) {
                boolean hit = scanSensitiveNode(ch, depth + 1);
                try { ch.recycle(); } catch (Exception ignored) {}
                if (hit) return true;
            }
        }
        return false;
    }

    private String checkAutomationPreconditions() {
        if (emergencyStopped.get()) return "EMERGENCY_STOPPED";
        if (isDeviceLocked()) return "DEVICE_LOCKED";
        if (hasSensitiveAuthScreen()) return "SENSITIVE_SCREEN_PAUSED";
        return "";
    }

    public String readVisibleUiSummaryJson() {
        String guard = checkAutomationPreconditions();
        if (!guard.isEmpty()) {
            return "{\"status\":\"PAUSED\",\"reason\":\"" + guard + "\"}";
        }
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            return "{\"status\":\"FAILED\",\"message\":\"No active window readable.\"}";
        }
        JSONObject out = new JSONObject();
        JSONArray nodes = new JSONArray();
        try {
            out.put("status", "SUCCESS");
            out.put("packageName", root.getPackageName() != null ? root.getPackageName().toString() : "");
            collectUiNodes(root, nodes, 0);
            out.put("elements", nodes);
        } catch (Exception e) {
            return "{\"status\":\"FAILED\",\"message\":\"UI read failed\"}";
        } finally {
            try { root.recycle(); } catch (Exception ignored) {}
        }
        return out.toString();
    }

    private void collectUiNodes(AccessibilityNodeInfo node, JSONArray out, int depth) {
        if (node == null || depth > 12 || out.length() >= 40) return;
        if (!node.isPassword()) {
            String txt = node.getText() != null ? node.getText().toString().trim() : "";
            String desc = node.getContentDescription() != null ? node.getContentDescription().toString().trim() : "";
            if (!txt.isEmpty() || !desc.isEmpty() || node.isClickable() || node.isEditable()) {
                try {
                    JSONObject item = new JSONObject();
                    item.put("text", txt.length() > 80 ? txt.substring(0, 80) : txt);
                    if (!desc.isEmpty()) item.put("desc", desc.length() > 60 ? desc.substring(0, 60) : desc);
                    item.put("clickable", node.isClickable());
                    item.put("editable", node.isEditable());
                    Rect r = new Rect();
                    node.getBoundsInScreen(r);
                    item.put("cx", r.centerX());
                    item.put("cy", r.centerY());
                    out.put(item);
                } catch (Exception ignored) {}
            }
        }
        int cnt = node.getChildCount();
        for (int i = 0; i < cnt && out.length() < 40; i++) {
            AccessibilityNodeInfo ch = node.getChild(i);
            if (ch != null) {
                collectUiNodes(ch, out, depth + 1);
                try { ch.recycle(); } catch (Exception ignored) {}
            }
        }
    }

    public String tapNodeByText(String targetText) {
        String guard = checkAutomationPreconditions();
        if (!guard.isEmpty()) return "{\"status\":\"PAUSED\",\"reason\":\"" + guard + "\"}";
        if (targetText == null || targetText.trim().isEmpty()) {
            return "{\"status\":\"FAILED\",\"message\":\"Target text required.\"}";
        }
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "{\"status\":\"FAILED\",\"message\":\"Active window unavailable.\"}";
        try {
            AccessibilityNodeInfo hit = findNodeByText(root, targetText.trim().toLowerCase(Locale.US), 0);
            if (hit == null) return "{\"status\":\"FAILED\",\"message\":\"Matching UI element not found.\"}";
            boolean ok = clickNodeOrAncestor(hit);
            return ok ? "{\"status\":\"SUCCESS\",\"message\":\"Tapped element.\"}" : "{\"status\":\"FAILED\",\"message\":\"Element tap rejected.\"}";
        } finally {
            try { root.recycle(); } catch (Exception ignored) {}
        }
    }

    private AccessibilityNodeInfo findNodeByText(AccessibilityNodeInfo node, String needle, int depth) {
        if (node == null || depth > 14 || node.isPassword()) return null;
        String txt = node.getText() != null ? node.getText().toString().toLowerCase(Locale.US) : "";
        String desc = node.getContentDescription() != null ? node.getContentDescription().toString().toLowerCase(Locale.US) : "";
        if (txt.contains(needle) || desc.contains(needle)) {
            return AccessibilityNodeInfo.obtain(node);
        }
        int cnt = node.getChildCount();
        for (int i = 0; i < cnt; i++) {
            AccessibilityNodeInfo ch = node.getChild(i);
            if (ch != null) {
                AccessibilityNodeInfo found = findNodeByText(ch, needle, depth + 1);
                try { ch.recycle(); } catch (Exception ignored) {}
                if (found != null) return found;
            }
        }
        return null;
    }

    private boolean clickNodeOrAncestor(AccessibilityNodeInfo node) {
        AccessibilityNodeInfo cur = node;
        for (int i = 0; i < 6 && cur != null; i++) {
            if (cur.isClickable()) {
                return cur.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            }
            cur = cur.getParent();
        }
        return false;
    }

    public String tapAtCoordinates(float x, float y) {
        String guard = checkAutomationPreconditions();
        if (!guard.isEmpty()) return "{\"status\":\"PAUSED\",\"reason\":\"" + guard + "\"}";
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) {
            return "{\"status\":\"FAILED\",\"message\":\"Gesture dispatch requires Android 7.0+.\"}";
        }
        Path p = new Path();
        p.moveTo(x, y);
        GestureDescription.StrokeDescription stroke = new GestureDescription.StrokeDescription(p, 0, 80);
        boolean dispatched = dispatchGesture(new GestureDescription.Builder().addStroke(stroke).build(), null, null);
        return dispatched ? "{\"status\":\"SUCCESS\",\"message\":\"Dispatched tap.\"}" : "{\"status\":\"FAILED\",\"message\":\"Tap gesture failed.\"}";
    }

    public String scrollScreen(String direction) {
        String guard = checkAutomationPreconditions();
        if (!guard.isEmpty()) return "{\"status\":\"PAUSED\",\"reason\":\"" + guard + "\"}";
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "{\"status\":\"FAILED\",\"message\":\"Active window unavailable.\"}";
        try {
            int action = "up".equalsIgnoreCase(direction) ? AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD : AccessibilityNodeInfo.ACTION_SCROLL_FORWARD;
            boolean ok = performScrollOnTree(root, action, 0);
            return ok ? "{\"status\":\"SUCCESS\",\"message\":\"Scrolled.\"}" : "{\"status\":\"FAILED\",\"message\":\"No scrollable container found.\"}";
        } finally {
            try { root.recycle(); } catch (Exception ignored) {}
        }
    }

    private boolean performScrollOnTree(AccessibilityNodeInfo node, int action, int depth) {
        if (node == null || depth > 12) return false;
        if (node.isScrollable() && node.performAction(action)) return true;
        int cnt = node.getChildCount();
        for (int i = 0; i < cnt; i++) {
            AccessibilityNodeInfo ch = node.getChild(i);
            if (ch != null) {
                boolean ok = performScrollOnTree(ch, action, depth + 1);
                try { ch.recycle(); } catch (Exception ignored) {}
                if (ok) return true;
            }
        }
        return false;
    }

    public String typeTextIntoFocused(String text) {
        String guard = checkAutomationPreconditions();
        if (!guard.isEmpty()) return "{\"status\":\"PAUSED\",\"reason\":\"" + guard + "\"}";
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return "{\"status\":\"FAILED\",\"message\":\"No active window.\"}";
        try {
            AccessibilityNodeInfo focus = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
            if (focus == null) return "{\"status\":\"FAILED\",\"message\":\"No editable input focused.\"}";
            if (focus.isPassword()) return "{\"status\":\"PAUSED\",\"reason\":\"SENSITIVE_SCREEN_PAUSED\"}";
            Bundle args = new Bundle();
            args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text != null ? text : "");
            boolean ok = focus.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args);
            return ok ? "{\"status\":\"SUCCESS\",\"message\":\"Entered text.\"}" : "{\"status\":\"FAILED\",\"message\":\"Text entry failed.\"}";
        } finally {
            try { root.recycle(); } catch (Exception ignored) {}
        }
    }

    public String performNav(String navType) {
        if (emergencyStopped.get()) return "{\"status\":\"PAUSED\",\"reason\":\"EMERGENCY_STOPPED\"}";
        int action = "home".equalsIgnoreCase(navType) ? GLOBAL_ACTION_HOME : ("recents".equalsIgnoreCase(navType) ? GLOBAL_ACTION_RECENTS : GLOBAL_ACTION_BACK);
        boolean ok = performGlobalAction(action);
        return ok ? "{\"status\":\"SUCCESS\"}" : "{\"status\":\"FAILED\"}";
    }
}
