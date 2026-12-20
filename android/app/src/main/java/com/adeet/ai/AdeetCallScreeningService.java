package com.adeet.ai;

import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.telecom.Call;
import android.telecom.CallScreeningService;

/**
 * Standard Android Q+ CallScreeningService (RoleManager.ROLE_CALL_SCREENING).
 * Never alters audio or auto-answers/rejects calls without owner approval;
 * notifies CallAssistantService reliably when incoming calls ring.
 */
public class AdeetCallScreeningService extends CallScreeningService {
    @Override
    public void onScreenCall(Call.Details callDetails) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return;
        try {
            CallResponse response = new CallResponse.Builder()
                .setDisallowCall(false)
                .setRejectCall(false)
                .setSkipCallLog(false)
                .setSkipNotification(false)
                .build();
            respondToCall(callDetails, response);

            if (callDetails == null) return;
            SharedPreferences prefs = getSharedPreferences("adeet_ai_prefs", MODE_PRIVATE);
            if (!prefs.getBoolean("call_convo_enabled", false) && !prefs.getBoolean("call_recording_pref", false)) {
                return;
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                && callDetails.getCallDirection() == Call.Details.DIRECTION_INCOMING) {
                Uri handle = callDetails.getHandle();
                String number = handle != null ? handle.getSchemeSpecificPart() : "";
                if (number == null) number = "";
                number = number.trim();
                String disp = callDetails.getCallerDisplayName() != null ? callDetails.getCallerDisplayName().trim() : "";
                String contactName = !disp.isEmpty() ? disp : CallStateReceiver.lookupContactName(this, number);
                String caller = !contactName.isEmpty() ? contactName : (!number.isEmpty() ? number : "Incoming Call");

                Intent svc = new Intent(this, CallAssistantService.class);
                svc.setAction(CallAssistantService.ACTION_PHONE_RINGING);
                svc.putExtra("caller", caller);
                svc.putExtra("caller_number", number);
                svc.putExtra("call_source", "SIM Call");
                svc.putExtra("is_voip", false);
                CallStateReceiver.startCallServiceSafely(this, svc, true);
            }
        } catch (Exception ignored) {}
    }
}
