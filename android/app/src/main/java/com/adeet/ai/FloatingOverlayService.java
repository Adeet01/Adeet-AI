package com.adeet.ai;

import android.app.Service;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.IBinder;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Gemini-inspired clean white translucent floating assistant overlay shown on the Android
 * home screen / over apps when "Display over other apps" permission has been granted.
 * Supports:
 * - Assistant states (Listening / Thinking / Speaking / Done / Error)
 * - Incoming Call approval overlay ("Should I talk?" · Approve | Decline | Open Full Screen)
 * - Private Owner Instruction overlay ("What should I say to the caller?" + quick replies)
 */
public class FloatingOverlayService extends Service {
    public static final String ACTION_SHOW = "com.adeet.ai.OVERLAY_SHOW";
    public static final String ACTION_SHOW_ORB = "com.adeet.ai.OVERLAY_SHOW_ORB";
    public static final String ACTION_UPDATE = "com.adeet.ai.OVERLAY_UPDATE";
    public static final String ACTION_HIDE = "com.adeet.ai.OVERLAY_HIDE";
    public static final String ACTION_INCOMING_CALL = "com.adeet.ai.OVERLAY_INCOMING_CALL";
    public static final String ACTION_OWNER_WAIT_PROMPT = "com.adeet.ai.OVERLAY_OWNER_WAIT";

    public enum OverlayState {
        IDLE, LISTENING, THINKING, WORKING, SPEAKING, COMPLETED, ERROR, INTERRUPTED
    }

    /** Modular animation hook preserved cleanly pending user's uploaded UI/animation reference. */
    public interface OverlayOrbAnimator {
        void onStateTransition(View orbView, GradientDrawable ringDrawable, OverlayState state);
    }

    private static volatile boolean orbActive = false;
    private static OverlayOrbAnimator customAnimator = null;

    public static boolean isOrbActive() {
        return orbActive;
    }

    public static void setCustomOrbAnimator(OverlayOrbAnimator animator) {
        customAnimator = animator;
    }

    private WindowManager wm;
    private View overlayRoot;
    private WindowManager.LayoutParams orbParams;
    private LinearLayout orbPanel;
    private ImageView orbLogoView;
    private GradientDrawable orbRingBg;
    private TextView stateLabel;
    private TextView bodyLabel;
    private String currentMode = "";
    private OverlayState currentOrbState = OverlayState.IDLE;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String act = intent != null ? intent.getAction() : ACTION_SHOW;
        if (ACTION_HIDE.equals(act)) {
            removeOverlay();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }

        if (ACTION_INCOMING_CALL.equals(act)) {
            String caller = intent.getStringExtra("caller");
            String number = intent.getStringExtra("caller_number");
            String source = intent.getStringExtra("call_source");
            boolean isVoip = intent.getBooleanExtra("is_voip", false);
            removeOverlay();
            currentMode = ACTION_INCOMING_CALL;
            createIncomingCallOverlay(
                caller != null ? caller : "Incoming Call",
                number != null ? number : "",
                source != null ? source : (isVoip ? "WhatsApp Call" : "SIM Call"),
                isVoip
            );
            return START_NOT_STICKY;
        }

        if (ACTION_OWNER_WAIT_PROMPT.equals(act)) {
            String caller = intent.getStringExtra("caller");
            String prompt = intent.getStringExtra("text");
            removeOverlay();
            currentMode = ACTION_OWNER_WAIT_PROMPT;
            createOwnerWaitOverlay(
                caller != null ? caller : "Caller",
                prompt != null ? prompt : "What should I say to the caller?"
            );
            return START_NOT_STICKY;
        }

        if (ACTION_SHOW_ORB.equals(act)) {
            String stName = intent != null ? intent.getStringExtra("state") : "IDLE";
            String msg = intent != null ? intent.getStringExtra("text") : "Ready";
            showOrUpdateFloatingOrb(parseState(stName), msg);
            return START_NOT_STICKY;
        }

        String state = intent != null && intent.getStringExtra("state") != null ? intent.getStringExtra("state") : "Listening...";
        String text = intent != null && intent.getStringExtra("text") != null ? intent.getStringExtra("text") : "Say a command, \"Keep listening\", or \"Stop Adeet\"";

        if (ACTION_SHOW_ORB.equals(currentMode) && orbRootMatches()) {
            showOrUpdateFloatingOrb(parseState(state), text);
            return START_NOT_STICKY;
        }

        if (overlayRoot == null || !ACTION_SHOW.equals(currentMode)) {
            removeOverlay();
            currentMode = ACTION_SHOW;
            createOverlay(state, text);
        } else {
            if (stateLabel != null) {
                stateLabel.setText(state);
                stateLabel.setTextColor(resolveStateColor(state));
            }
            if (bodyLabel != null) bodyLabel.setText(text);
        }
        return START_NOT_STICKY;
    }

    private boolean orbRootMatches() {
        return overlayRoot != null && orbLogoView != null;
    }

    private static OverlayState parseState(String raw) {
        String s = raw == null ? "" : raw.trim().toUpperCase(java.util.Locale.US);
        if (s.contains("LISTEN")) return OverlayState.LISTENING;
        if (s.contains("THINK") || s.contains("PROCESS")) return OverlayState.THINKING;
        if (s.contains("WORK") || s.contains("RUN") || s.contains("SEARCH")) return OverlayState.WORKING;
        if (s.contains("SPEAK")) return OverlayState.SPEAKING;
        if (s.contains("COMPLET") || s.contains("DONE")) return OverlayState.COMPLETED;
        if (s.contains("INTERR") || s.contains("STOP")) return OverlayState.INTERRUPTED;
        if (s.contains("ERR") || s.contains("FAIL")) return OverlayState.ERROR;
        return OverlayState.IDLE;
    }

    private String stateStrokeHex(OverlayState st) {
        switch (st) {
            case LISTENING: return "#C96A42";
            case THINKING: return "#8B5CF6";
            case WORKING: return "#2563EB";
            case SPEAKING: return "#10B981";
            case COMPLETED: return "#059669";
            case ERROR: return "#DC2626";
            case INTERRUPTED: return "#D97706";
            default: return "#D9845B";
        }
    }

    private void showOrUpdateFloatingOrb(OverlayState state, String text) {
        try {
            wm = (WindowManager) getSystemService(WINDOW_SERVICE);
            if (wm == null) return;
            currentOrbState = state;
            if (overlayRoot == null || !ACTION_SHOW_ORB.equals(currentMode)) {
                removeOverlay();
                currentMode = ACTION_SHOW_ORB;
                orbActive = true;
                createFloatingOrbView(state, text != null ? text : "Tap orb for controls");
            } else {
                applyOrbStateVisual(state, text);
            }
        } catch (Exception ignored) {}
    }

    private void applyOrbStateVisual(OverlayState st, String text) {
        if (orbRingBg != null) {
            orbRingBg.setStroke(dp(3), Color.parseColor(stateStrokeHex(st)));
        }
        if (stateLabel != null) {
            stateLabel.setText(st.name());
            stateLabel.setTextColor(Color.parseColor(stateStrokeHex(st)));
        }
        if (bodyLabel != null && text != null && !text.isEmpty()) {
            bodyLabel.setText(text);
        }
        if (customAnimator != null && orbLogoView != null && orbRingBg != null) {
            customAnimator.onStateTransition(orbLogoView, orbRingBg, st);
        }
    }

    private void createFloatingOrbView(OverlayState initialState, String initialText) {
        int type = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : WindowManager.LayoutParams.TYPE_PHONE;
        orbParams = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                type,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
        );
        orbParams.gravity = Gravity.TOP | Gravity.END;
        orbParams.x = dp(14);
        orbParams.y = dp(140);

        final LinearLayout wrapper = new LinearLayout(this);
        wrapper.setOrientation(LinearLayout.VERTICAL);
        wrapper.setGravity(Gravity.END);

        // Draggable compact orb preserving official Adeet AI logo (waiting on final animation ref)
        orbLogoView = new ImageView(this);
        orbLogoView.setImageResource(R.mipmap.ic_launcher);
        orbLogoView.setScaleType(ImageView.ScaleType.CENTER_CROP);
        int orbSize = dp(52);
        orbRingBg = new GradientDrawable();
        orbRingBg.setShape(GradientDrawable.OVAL);
        orbRingBg.setColor(Color.parseColor("#EEF8F3EA"));
        orbRingBg.setStroke(dp(3), Color.parseColor(stateStrokeHex(initialState)));
        orbLogoView.setPadding(dp(5), dp(5), dp(5), dp(5));
        orbLogoView.setBackground(orbRingBg);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            orbLogoView.setElevation(dp(10));
        }

        // Expandable compact glass panel (hidden until tapped so underlying app buttons aren't blocked)
        orbPanel = new LinearLayout(this);
        orbPanel.setOrientation(LinearLayout.VERTICAL);
        orbPanel.setVisibility(View.GONE);
        GradientDrawable panelBg = new GradientDrawable();
        panelBg.setColor(Color.parseColor("#F5F8F3EA"));
        panelBg.setCornerRadius(dp(18));
        panelBg.setStroke(dp(1), Color.parseColor("#55C96A42"));
        orbPanel.setBackground(panelBg);
        orbPanel.setPadding(dp(12), dp(10), dp(12), dp(10));
        LinearLayout.LayoutParams pLp = new LinearLayout.LayoutParams(dp(250), LinearLayout.LayoutParams.WRAP_CONTENT);
        pLp.topMargin = dp(8);
        orbPanel.setLayoutParams(pLp);

        LinearLayout hdr = new LinearLayout(this);
        hdr.setOrientation(LinearLayout.HORIZONTAL);
        TextView brand = new TextView(this);
        brand.setText("Adeet AI");
        brand.setTextColor(Color.parseColor("#1E1915"));
        brand.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        brand.setTypeface(null, Typeface.BOLD);
        stateLabel = new TextView(this);
        stateLabel.setText(initialState.name());
        stateLabel.setTextColor(Color.parseColor(stateStrokeHex(initialState)));
        stateLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
        stateLabel.setTypeface(null, Typeface.BOLD);
        stateLabel.setPadding(dp(8), 0, 0, 0);
        hdr.addView(brand);
        hdr.addView(stateLabel);

        bodyLabel = new TextView(this);
        bodyLabel.setText(initialText);
        bodyLabel.setTextColor(Color.parseColor("#3E342C"));
        bodyLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        bodyLabel.setPadding(0, dp(4), 0, dp(8));

        final EditText cmdInput = new EditText(this);
        cmdInput.setHint("Type command...");
        cmdInput.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        cmdInput.setTextColor(Color.parseColor("#1E1915"));
        cmdInput.setSingleLine(true);
        cmdInput.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                orbParams.flags &= ~WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE;
                try { wm.updateViewLayout(wrapper, orbParams); } catch (Exception ignored) {}
            }
        });

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(6), 0, 0);

        TextView btnMic = makeChip("Mic", "#C96A42", "#FFFFFF");
        btnMic.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                Intent ww = new Intent(FloatingOverlayService.this, WakeWordService.class);
                ww.setAction(WakeWordService.ACTION_TAP_SPEAK);
                startService(ww);
                applyOrbStateVisual(OverlayState.LISTENING, "Listening for voice command...");
            }
        });

        TextView btnSend = makeChip("Run", "#E6D9C6", "#1E1915");
        LinearLayout.LayoutParams sLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        sLp.leftMargin = dp(6);
        btnSend.setLayoutParams(sLp);
        btnSend.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String txt = cmdInput.getText().toString().trim();
                if (!txt.isEmpty()) {
                    Intent b = new Intent(WakeWordService.BROADCAST_TRIGGERED);
                    b.setPackage(getPackageName());
                    b.putExtra("command", txt);
                    b.putExtra("wake_phrase", "Orb");
                    sendBroadcast(b);
                    cmdInput.setText("");
                    applyOrbStateVisual(OverlayState.WORKING, "Running: " + txt);
                }
            }
        });

        TextView btnStop = makeChip("Stop", "#FEE2E2", "#B91C1C");
        LinearLayout.LayoutParams stLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        stLp.leftMargin = dp(6);
        btnStop.setLayoutParams(stLp);
        btnStop.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                Intent em = new Intent(FloatingOverlayService.this, EmergencyStopReceiver.class);
                em.setAction(EmergencyStopReceiver.ACTION_EMERGENCY_STOP);
                sendBroadcast(em);
                applyOrbStateVisual(OverlayState.INTERRUPTED, "Emergency stopped.");
            }
        });

        TextView btnHide = makeChip("Hide", "#F1F5F9", "#475569");
        LinearLayout.LayoutParams hLp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        hLp.leftMargin = dp(6);
        btnHide.setLayoutParams(hLp);
        btnHide.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                removeOverlay();
                stopSelf();
            }
        });

        row.addView(btnMic);
        row.addView(btnSend);
        row.addView(btnStop);
        row.addView(btnHide);

        orbPanel.addView(hdr);
        orbPanel.addView(bodyLabel);
        orbPanel.addView(cmdInput);
        orbPanel.addView(row);

        orbLogoView.setOnTouchListener(new View.OnTouchListener() {
            private int startX, startY;
            private float touchX, touchY;
            private boolean dragged;

            @Override
            public boolean onTouch(View v, MotionEvent event) {
                switch (event.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        startX = orbParams.x;
                        startY = orbParams.y;
                        touchX = event.getRawX();
                        touchY = event.getRawY();
                        dragged = false;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        int dx = Math.round(event.getRawX() - touchX);
                        int dy = Math.round(event.getRawY() - touchY);
                        if (Math.abs(dx) > 10 || Math.abs(dy) > 10) {
                            dragged = true;
                            // TOP|END gravity uses right-inset x so dragging right decreases x
                            orbParams.x = Math.max(0, startX - dx);
                            orbParams.y = Math.max(dp(24), startY + dy);
                            try { wm.updateViewLayout(wrapper, orbParams); } catch (Exception ignored) {}
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (!dragged) {
                            boolean expanding = orbPanel.getVisibility() != View.VISIBLE;
                            orbPanel.setVisibility(expanding ? View.VISIBLE : View.GONE);
                            if (!expanding) {
                                orbParams.flags |= WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE;
                                try { wm.updateViewLayout(wrapper, orbParams); } catch (Exception ignored) {}
                            }
                        }
                        return true;
                }
                return false;
            }
        });

        wrapper.addView(orbLogoView, new LinearLayout.LayoutParams(orbSize, orbSize));
        wrapper.addView(orbPanel);
        overlayRoot = wrapper;
        wm.addView(overlayRoot, orbParams);
    }

    private int resolveStateColor(String state) {
        String s = state != null ? state.toLowerCase(java.util.Locale.US) : "";
        if (s.contains("error") || s.contains("attention") || s.contains("wait")) return Color.parseColor("#DC2626");
        if (s.contains("speak")) return Color.parseColor("#059669");
        if (s.contains("search")) return Color.parseColor("#0284C7");
        if (s.contains("think") || s.contains("process")) return Color.parseColor("#7C3AED");
        return Color.parseColor("#2563EB");
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private LinearLayout buildCardContainer(String strokeHex) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(16);
        card.setPadding(pad, dp(14), pad, dp(14));

        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor("#F7FFFFFF"));
        bg.setCornerRadius(dp(22));
        bg.setStroke(dp(2), Color.parseColor(strokeHex));
        card.setBackground(bg);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            card.setElevation(dp(14));
        }
        return card;
    }

    private WindowManager.LayoutParams buildWindowParams(int gravity, int yOffsetDp) {
        int type = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
            : WindowManager.LayoutParams.TYPE_PHONE;
        WindowManager.LayoutParams params = new WindowManager.LayoutParams(
            getResources().getDisplayMetrics().widthPixels - dp(24),
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                | WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED,
            PixelFormat.TRANSLUCENT
        );
        params.gravity = gravity;
        params.y = dp(yOffsetDp);
        return params;
    }

    private void createIncomingCallOverlay(final String caller, final String number, final String source, final boolean isVoip) {
        try {
            wm = (WindowManager) getSystemService(WINDOW_SERVICE);
            if (wm == null) return;

            LinearLayout card = buildCardContainer("#3B82F6");

            LinearLayout top = new LinearLayout(this);
            top.setOrientation(LinearLayout.HORIZONTAL);
            top.setGravity(Gravity.CENTER_VERTICAL);

            TextView brand = new TextView(this);
            brand.setText("Adeet AI");
            brand.setTextColor(Color.parseColor("#0F172A"));
            brand.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            brand.setTypeface(null, Typeface.BOLD);

            TextView pill = makeChip(source + " · Incoming Call", "#DBEAFE", "#1D4ED8");
            LinearLayout.LayoutParams pillLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            pillLp.leftMargin = dp(8);
            pill.setLayoutParams(pillLp);

            top.addView(brand);
            top.addView(pill);

            TextView title = new TextView(this);
            title.setText(caller + (!number.isEmpty() && !number.equals(caller) ? (" (" + number + ")") : ""));
            title.setTextColor(Color.parseColor("#0F172A"));
            title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
            title.setTypeface(null, Typeface.BOLD);
            title.setPadding(0, dp(8), 0, dp(2));

            TextView question = new TextView(this);
            question.setText(isVoip
                ? "Should I talk? (WhatsApp/VoIP calls require manual Answer tap in WhatsApp first.)"
                : "Should I talk? Adeet never answers without Approve.");
            question.setTextColor(Color.parseColor("#334155"));
            question.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f);
            question.setPadding(0, 0, 0, dp(12));

            LinearLayout actions = new LinearLayout(this);
            actions.setOrientation(LinearLayout.HORIZONTAL);

            TextView btnApprove = makeChip(isVoip ? "Open Assistant" : "Approve", "#059669", "#FFFFFF");
            btnApprove.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent svc = new Intent(FloatingOverlayService.this, CallAssistantService.class);
                    svc.setAction(CallAssistantService.ACTION_APPROVE_ANSWER);
                    svc.putExtra("caller", caller);
                    svc.putExtra("caller_number", number);
                    svc.putExtra("call_source", source);
                    svc.putExtra("is_voip", isVoip);
                    startService(svc);
                    removeOverlay();
                    stopSelf();
                }
            });

            TextView btnDecline = makeChip("Decline", "#FEE2E2", "#B91C1C");
            LinearLayout.LayoutParams lpDec = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lpDec.leftMargin = dp(8);
            btnDecline.setLayoutParams(lpDec);
            btnDecline.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent svc = new Intent(FloatingOverlayService.this, CallAssistantService.class);
                    svc.setAction(CallAssistantService.ACTION_IGNORE_RINGING);
                    startService(svc);
                    removeOverlay();
                    stopSelf();
                }
            });

            TextView btnFull = makeChip("Open Full Screen", "#EEF2FF", "#1E40AF");
            LinearLayout.LayoutParams lpFull = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lpFull.leftMargin = dp(8);
            btnFull.setLayoutParams(lpFull);
            btnFull.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent i = new Intent(FloatingOverlayService.this, MainActivity.class);
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    i.putExtra("call_assistant_state", "ringing");
                    i.putExtra("call_assistant_caller", caller);
                    i.putExtra("call_assistant_number", number);
                    i.putExtra("call_assistant_source", source);
                    i.putExtra("call_assistant_voip", isVoip);
                    startActivity(i);
                    removeOverlay();
                    stopSelf();
                }
            });

            actions.addView(btnApprove);
            actions.addView(btnDecline);
            actions.addView(btnFull);

            card.addView(top);
            card.addView(title);
            card.addView(question);
            card.addView(actions);

            overlayRoot = card;
            wm.addView(overlayRoot, buildWindowParams(Gravity.TOP | Gravity.CENTER_HORIZONTAL, 42));
        } catch (Exception ignored) {}
    }

    private void createOwnerWaitOverlay(final String caller, final String prompt) {
        try {
            wm = (WindowManager) getSystemService(WINDOW_SERVICE);
            if (wm == null) return;

            LinearLayout card = buildCardContainer("#F59E0B");
            TextView head = new TextView(this);
            head.setText("Private to Owner · " + caller);
            head.setTextColor(Color.parseColor("#B45309"));
            head.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
            head.setTypeface(null, Typeface.BOLD);

            TextView msg = new TextView(this);
            msg.setText(prompt + " (30s wait active)");
            msg.setTextColor(Color.parseColor("#0F172A"));
            msg.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            msg.setTypeface(null, Typeface.BOLD);
            msg.setPadding(0, dp(4), 0, dp(10));

            LinearLayout actions = new LinearLayout(this);
            actions.setOrientation(LinearLayout.HORIZONTAL);

            TextView btnAvail = makeChip("I'm Available", "#D1FAE5", "#065F46");
            btnAvail.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent svc = new Intent(FloatingOverlayService.this, CallAssistantService.class);
                    svc.setAction(CallAssistantService.ACTION_OWNER_AVAILABLE);
                    startService(svc);
                    removeOverlay();
                    stopSelf();
                }
            });

            TextView btnBusy = makeChip("Say Busy", "#FEF3C7", "#92400E");
            LinearLayout.LayoutParams lpBusy = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lpBusy.leftMargin = dp(8);
            btnBusy.setLayoutParams(lpBusy);
            btnBusy.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent svc = new Intent(FloatingOverlayService.this, CallAssistantService.class);
                    svc.setAction(CallAssistantService.ACTION_OWNER_INSTRUCTION);
                    svc.putExtra("instruction", "I'm busy right now and will call back soon.");
                    startService(svc);
                    removeOverlay();
                    stopSelf();
                }
            });

            TextView btnOpen = makeChip("Full Screen", "#EEF2FF", "#1E40AF");
            LinearLayout.LayoutParams lpO = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lpO.leftMargin = dp(8);
            btnOpen.setLayoutParams(lpO);
            btnOpen.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent i = new Intent(FloatingOverlayService.this, MainActivity.class);
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    i.putExtra("call_assistant_state", "offhook");
                    i.putExtra("call_assistant_caller", caller);
                    startActivity(i);
                    removeOverlay();
                    stopSelf();
                }
            });

            actions.addView(btnAvail);
            actions.addView(btnBusy);
            actions.addView(btnOpen);

            card.addView(head);
            card.addView(msg);
            card.addView(actions);

            overlayRoot = card;
            wm.addView(overlayRoot, buildWindowParams(Gravity.TOP | Gravity.CENTER_HORIZONTAL, 42));
        } catch (Exception ignored) {}
    }

    private void createOverlay(String state, String text) {
        try {
            wm = (WindowManager) getSystemService(WINDOW_SERVICE);
            if (wm == null) return;

            LinearLayout card = buildCardContainer("#60A5FA");

            LinearLayout header = new LinearLayout(this);
            header.setOrientation(LinearLayout.HORIZONTAL);
            header.setGravity(Gravity.CENTER_VERTICAL);

            TextView brand = new TextView(this);
            brand.setText("Adeet AI");
            brand.setTextColor(Color.parseColor("#0F172A"));
            brand.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
            brand.setTypeface(null, Typeface.BOLD);

            stateLabel = new TextView(this);
            stateLabel.setText(state);
            stateLabel.setTextColor(resolveStateColor(state));
            stateLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
            stateLabel.setTypeface(null, Typeface.BOLD);
            stateLabel.setPadding(dp(10), 0, 0, 0);

            header.addView(brand);
            header.addView(stateLabel);

            bodyLabel = new TextView(this);
            bodyLabel.setText(text);
            bodyLabel.setTextColor(Color.parseColor("#334155"));
            bodyLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f);
            bodyLabel.setPadding(0, dp(6), 0, dp(10));

            LinearLayout actions = new LinearLayout(this);
            actions.setOrientation(LinearLayout.HORIZONTAL);

            TextView btnOpen = makeChip("Open Adeet AI", "#EEF2FF", "#1E40AF");
            btnOpen.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent i = new Intent(FloatingOverlayService.this, MainActivity.class);
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    startActivity(i);
                    removeOverlay();
                    stopSelf();
                }
            });

            TextView btnClose = makeChip("Dismiss", "#F1F5F9", "#475569");
            LinearLayout.LayoutParams lpClose = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lpClose.leftMargin = dp(8);
            btnClose.setLayoutParams(lpClose);
            btnClose.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    removeOverlay();
                    stopSelf();
                }
            });

            actions.addView(btnOpen);
            actions.addView(btnClose);

            card.addView(header);
            card.addView(bodyLabel);
            card.addView(actions);

            overlayRoot = card;
            wm.addView(overlayRoot, buildWindowParams(Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL, 32));
        } catch (Exception ignored) {}
    }

    private TextView makeChip(String text, String bgHex, String fgHex) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.parseColor(fgHex));
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        tv.setTypeface(null, Typeface.BOLD);
        tv.setPadding(dp(12), dp(7), dp(12), dp(7));
        GradientDrawable d = new GradientDrawable();
        d.setColor(Color.parseColor(bgHex));
        d.setCornerRadius(dp(999));
        tv.setBackground(d);
        return tv;
    }

    private void removeOverlay() {
        try {
            if (wm != null && overlayRoot != null) {
                wm.removeView(overlayRoot);
            }
        } catch (Exception ignored) {}
        overlayRoot = null;
        orbLogoView = null;
        orbPanel = null;
        orbRingBg = null;
        orbActive = false;
        currentMode = "";
    }

    @Override
    public void onDestroy() {
        removeOverlay();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
