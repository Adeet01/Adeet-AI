"""
Adeet AI — Extended Assistant Capabilities Blueprint
Routes for Workspace Presets, Workstation Control, Background Agent Checkpoints,
Structured Research Reports, Developer Git Tools, Safe File Ops + Undo,
Routines & Morning Briefing, Voice Device Diagnostics, QR Device Pairing, and Plugins.
"""

import os
from flask import Blueprint, jsonify, request


def create_ultron_blueprint(
    *,
    base_dir: str,
    require_verified_user,
    is_verified_owner,
    ai_engine,
    system_controller,
    voice_engine,
):
    bp = Blueprint("adeet_ultron_ext", __name__)

    def _paired_or_user():
        dtok = (request.headers.get("X-Adeet-Device-Token") or "").strip()
        if dtok:
            from core.device_pairing import device_pairing_manager
            dev = device_pairing_manager.validate_paired_token(dtok)
            if dev:
                return {"user_id": dev["owner_user_id"], "paired_device": dev}, None, 200
            return None, jsonify({"status": "error", "message": "Paired device token invalid, expired, or revoked."}), 401
        ok, u_or_r, code = require_verified_user()
        if not ok:
            return None, u_or_r, code
        return u_or_r, None, 200

    # ── 1. Extended Workstation Control & Hardware Status ──
    @bp.route("/api/system/extended", methods=["GET"])
    def api_system_extended():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.workstation_control import workstation_control
        return jsonify({
            "status": "success",
            "metrics": system_controller.get_realtime_metrics(),
            "volume": system_controller.get_volume(),
            "battery": workstation_control.get_battery_status(),
            "brightness": workstation_control.get_brightness(),
            "wifi": workstation_control.get_wifi_status(),
            "windows": workstation_control.list_windows(limit=20),
            "clipboard_preview": (workstation_control.get_clipboard().get("text") or "")[:300],
        }), 200

    @bp.route("/api/system/extended/action", methods=["POST"])
    def api_system_extended_action():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        act = str(data.get("action") or "").strip().lower()
        confirmed = bool(data.get("confirmed", False))
        from core.workstation_control import workstation_control

        if act == "set_volume":
            return jsonify({"status": "success", "result": system_controller.set_volume(int(data.get("level", 50)))}), 200
        if act == "set_brightness":
            return jsonify(workstation_control.set_brightness(int(data.get("level", 75)))), 200
        if act == "clipboard_set":
            return jsonify(workstation_control.set_clipboard(str(data.get("text") or ""))), 200
        if act == "clipboard_get":
            return jsonify(workstation_control.get_clipboard()), 200
        if act == "window_control":
            return jsonify(workstation_control.control_window(data.get("op", "focus"), data.get("target", ""))), 200
        if act == "open_settings":
            return jsonify(workstation_control.open_os_settings(data.get("pane", "wifi"))), 200
        if act == "media_control":
            return jsonify({"status": "success", "result": system_controller.media_control(data.get("op", "playpause"))}), 200
        if act == "screen_ocr_analyze":
            from core.vision_engine import VisionEngine
            ve = VisionEngine()
            return jsonify(ve.detect_screen_errors(target=data.get("target", "auto"), ai_engine=ai_engine if data.get("analyze", True) else None)), 200
        if act == "webcam_snap":
            if not confirmed:
                return jsonify({
                    "status": "confirmation_required",
                    "requires_confirmation": True,
                    "message": "Explicit camera permission required before capturing a transparent single webcam frame.",
                }), 202
            return jsonify({
                "status": "unavailable",
                "message": "Webcam capture requires OpenCV/DirectShow camera access; no active webcam driver bound in this runtime.",
            }), 200
        if act in ("shutdown", "restart"):
            if not confirmed:
                return jsonify({
                    "status": "confirmation_required",
                    "requires_confirmation": True,
                    "message": f"Explicit confirmation required before PC {act}.",
                }), 202
            res = system_controller.shutdown_pc() if act == "shutdown" else system_controller.restart_pc()
            return jsonify({"status": "success", "result": res}), 200
        return jsonify({"status": "error", "message": f"Unknown system action '{act}'."}), 400

    # ── 2. Workspace Presets ──
    @bp.route("/api/presets", methods=["GET", "POST"])
    def api_presets():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.workspace_presets import workspace_presets_manager
        if request.method == "GET":
            return jsonify(workspace_presets_manager.list_presets()), 200
        data = request.get_json(force=True, silent=True) or {}
        res = workspace_presets_manager.upsert_preset(data)
        return jsonify(res), (200 if res.get("status") == "success" else 400)

    @bp.route("/api/presets/<pid>/apply", methods=["POST"])
    def api_preset_apply(pid):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        from core.workspace_presets import workspace_presets_manager
        res = workspace_presets_manager.apply_preset(pid, system_controller=system_controller, dry_run=bool(data.get("dry_run", False)))
        return jsonify(res), (200 if res.get("status") == "success" else 404)

    @bp.route("/api/presets/<pid>", methods=["DELETE"])
    def api_preset_delete(pid):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.workspace_presets import workspace_presets_manager
        res = workspace_presets_manager.delete_preset(pid)
        return jsonify(res), (200 if res.get("status") == "success" else 400)

    # ── 3. Background Agent Tasks & Pause/Resume/Cancel/Checkpoints ──
    @bp.route("/api/agent/tasks", methods=["GET"])
    def api_agent_tasks_list():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from agent.tasks import BACKGROUND_MANAGER
        return jsonify({"status": "success", "tasks": BACKGROUND_MANAGER.list_tasks()}), 200

    @bp.route("/api/agent/tasks/submit", methods=["POST"])
    def api_agent_tasks_submit():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        goal = str(data.get("task") or "").strip()
        if not goal:
            return jsonify({"status": "error", "message": "Task description is required."}), 400
        role = str(data.get("role") or "general").lower().strip()
        owner_key = f"user_{user_or_resp['user_id']}"
        from agent.tasks import BACKGROUND_MANAGER
        from agent.loop import AgentLoop

        loop = AgentLoop(
            workspace_root=base_dir,
            ai_engine=ai_engine,
            max_steps=int(data.get("max_steps", 25)),
            time_budget_seconds=float(data.get("time_budget_seconds", 240)),
        )
        allow_mem = bool(is_verified_owner(user_or_resp))
        tid = None

        def _worker():
            rep = loop.run(goal, allow_memory_write=allow_mem, session_owner_key=owner_key, agent_role=role, task_id=tid, current_user=user_or_resp)
            try:
                if hasattr(ai_engine, "universal_memory") and user_or_resp.get("user_id"):
                    ai_engine.universal_memory.enqueue_turn(
                        user_id=user_or_resp["user_id"],
                        user_msg=goal,
                        ai_reply=(rep.get("final_summary") or rep.get("reply") or ""),
                        mode=f"agent_{role}",
                        provider="agent",
                    )
            except Exception:
                pass
            return rep

        tid = BACKGROUND_MANAGER.submit_task(goal[:80], _worker, role=role)
        BACKGROUND_MANAGER.attach_agent_loop(tid, loop)
        return jsonify({"status": "success", "task_id": tid, "role": role}), 202

    @bp.route("/api/agent/tasks/<tid>/<op>", methods=["POST"])
    def api_agent_task_control(tid, op):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from agent.tasks import BACKGROUND_MANAGER
        if op == "pause":
            res = BACKGROUND_MANAGER.pause_task(tid)
        elif op == "resume":
            res = BACKGROUND_MANAGER.resume_task(tid)
        elif op == "cancel":
            res = BACKGROUND_MANAGER.cancel_task(tid)
        else:
            return jsonify({"status": "error", "message": "Invalid task operation."}), 400
        return jsonify(res), (200 if res.get("status") == "success" else 404)

    # ── 4. Research Reports ──
    @bp.route("/api/research/run", methods=["POST"])
    def api_research_run():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        from core.research_engine import research_engine
        res = research_engine.run_research(
            topic=data.get("topic", ""),
            mode=data.get("mode", "general"),
            ai_engine=ai_engine if data.get("use_ai", True) else None,
            max_sources=int(data.get("max_sources", 5)),
        )
        return jsonify(res), (200 if res.get("status") in ("success", "partial_no_sources") else 400)

    @bp.route("/api/research/reports", methods=["GET"])
    def api_research_reports():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.research_engine import research_engine
        return jsonify({"status": "success", "reports": research_engine.list_reports()}), 200

    @bp.route("/api/research/reports/<rid>", methods=["GET"])
    def api_research_report_detail(rid):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.research_engine import research_engine
        rep = research_engine.get_report(rid)
        if not rep:
            return jsonify({"status": "error", "message": "Report not found."}), 404
        return jsonify({"status": "success", "report": rep}), 200

    # ── 5. Developer Git & Verification ──
    @bp.route("/api/dev/git", methods=["GET"])
    def api_dev_git():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.dev_tools import get_git_summary
        return jsonify(get_git_summary(base_dir)), 200

    @bp.route("/api/dev/git/commit", methods=["POST"])
    def api_dev_git_commit():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        from core.dev_tools import prepare_commit
        res = prepare_commit(base_dir, message=data.get("message", ""), confirmed=bool(data.get("confirmed", False)))
        code_http = 202 if res.get("status") == "confirmation_required" else (200 if res.get("status") in ("success", "clean") else 400)
        return jsonify(res), code_http

    # ── 6. File Intelligence Operations + Undo ──
    @bp.route("/api/files/op", methods=["POST"])
    def api_files_op():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        op = str(data.get("op") or "").lower().strip()
        from core.file_operations import FileOperationsManager
        mgr = FileOperationsManager(base_dir)
        try:
            if op == "copy":
                res = mgr.copy_file(data.get("src", ""), data.get("dst", ""))
            elif op in ("move", "rename"):
                res = mgr.move_or_rename(data.get("src", ""), data.get("dst", ""))
            elif op == "organize":
                res = mgr.organize_directory(data.get("dir", ""))
            elif op == "delete":
                res = mgr.safe_delete(data.get("path", ""), confirmed=bool(data.get("confirmed", False)))
            elif op == "undo":
                res = mgr.undo_last()
            else:
                return jsonify({"status": "error", "message": f"Unsupported file op: {op}"}), 400
            st = res.get("status")
            return jsonify(res), (202 if st == "confirmation_required" else (200 if st == "success" else 400))
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 400

    # ── 7. Routines, Quiet Hours & Morning Briefing ──
    @bp.route("/api/routines", methods=["GET", "POST"])
    def api_routines():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.routines_engine import routines_engine
        if request.method == "GET":
            return jsonify(routines_engine.list_routines()), 200
        data = request.get_json(force=True, silent=True) or {}
        res = routines_engine.add_routine(
            title=data.get("title", ""),
            schedule_type=data.get("schedule_type", "once"),
            time_hhmm=data.get("time_hhmm", "09:00"),
            day_of_week=data.get("day_of_week"),
            day_of_month=data.get("day_of_month"),
            interval_minutes=data.get("interval_minutes"),
            action_prompt=data.get("action_prompt", ""),
        )
        return jsonify(res), (200 if res.get("status") == "success" else 400)

    @bp.route("/api/routines/<rid>", methods=["DELETE"])
    def api_routine_delete(rid):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.routines_engine import routines_engine
        res = routines_engine.delete_routine(rid)
        return jsonify(res), (200 if res.get("status") == "success" else 404)

    @bp.route("/api/routines/quiet_hours", methods=["POST"])
    def api_quiet_hours():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        from core.routines_engine import routines_engine
        return jsonify(routines_engine.set_quiet_hours(bool(data.get("enabled", False)), data.get("start", "23:00"), data.get("end", "07:00"))), 200

    @bp.route("/api/briefing", methods=["GET"])
    def api_briefing():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.routines_engine import routines_engine
        live = request.args.get("live", "1") != "0"
        return jsonify(routines_engine.build_morning_briefing(include_live_news=live)), 200

    # ── 8. Extended Voice Controls & Mic Diagnostics ──
    @bp.route("/api/voice/devices", methods=["GET"])
    def api_voice_devices():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        return jsonify(voice_engine.list_audio_devices()), 200

    @bp.route("/api/voice/test_mic", methods=["POST"])
    def api_voice_test_mic():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        return jsonify(voice_engine.test_microphone(duration_sec=float(data.get("duration", 1.0)))), 200

    @bp.route("/api/voice/preferences", methods=["POST"])
    def api_voice_preferences():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        if "echo_protection" in data:
            voice_engine.echo_protection = bool(data["echo_protection"])
        if "speech_rate" in data:
            voice_engine.speech_rate = max(0.5, min(2.0, float(data["speech_rate"])))
        if "speech_volume" in data:
            voice_engine.speech_volume = max(0.1, min(1.0, float(data["speech_volume"])))
        if "neural_voice" in data and str(data["neural_voice"]).strip():
            voice_engine.neural_voice = str(data["neural_voice"]).strip()
        return jsonify({
            "status": "success",
            "echo_protection": getattr(voice_engine, "echo_protection", True),
            "speech_rate": voice_engine.speech_rate,
            "speech_volume": voice_engine.speech_volume,
            "neural_voice": voice_engine.neural_voice,
        }), 200

    # ── 9. Memory Search & Export ──
    @bp.route("/api/memory/search", methods=["GET"])
    def api_memory_search():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        q = request.args.get("q", "")
        return jsonify({"status": "success", "results": ai_engine.memory_engine.search_memory(q)}), 200

    @bp.route("/api/memory/export", methods=["GET"])
    def api_memory_export():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        if not is_verified_owner(user_or_resp):
            return jsonify({"status": "error", "message": "Only the verified Owner may export persistent memory."}), 403
        return jsonify({"status": "success", **ai_engine.memory_engine.export_memory()}), 200

    # ── 10. Secure QR Device Pairing & Remote Controls ──
    @bp.route("/api/pairing/challenge", methods=["POST"])
    def api_pairing_challenge():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.device_pairing import device_pairing_manager
        base_u = request.host_url.rstrip("/")
        return jsonify(device_pairing_manager.create_pairing_challenge(user_or_resp["user_id"], base_u)), 200

    @bp.route("/api/pairing/accept", methods=["POST"])
    def api_pairing_accept():
        data = request.get_json(force=True, silent=True) or {}
        from core.device_pairing import device_pairing_manager
        res = device_pairing_manager.accept_pairing(
            pairing_code=data.get("pairing_code", ""),
            pin=data.get("pin", ""),
            device_name=data.get("device_name", "Android Device"),
            platform=data.get("platform", "Android"),
            ttl_hours=int(data.get("ttl_hours", 24)),
        )
        return jsonify(res), (200 if res.get("status") == "success" else 400)

    @bp.route("/api/pairing/devices", methods=["GET"])
    def api_pairing_devices():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.device_pairing import device_pairing_manager
        return jsonify({"status": "success", "devices": device_pairing_manager.list_devices(user_or_resp["user_id"])}), 200

    @bp.route("/api/pairing/devices/<did>/revoke", methods=["POST"])
    def api_pairing_revoke(did):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.device_pairing import device_pairing_manager
        res = device_pairing_manager.revoke_device(user_or_resp["user_id"], did)
        return jsonify(res), (200 if res.get("status") == "success" else 404)

    @bp.route("/api/pairing/clipboard", methods=["GET", "POST"])
    def api_pairing_clipboard():
        caller, err_resp, err_code = _paired_or_user()
        if err_resp:
            return err_resp, err_code
        from core.device_pairing import device_pairing_manager
        if request.method == "GET":
            return jsonify(device_pairing_manager.get_shared_clipboard(caller["user_id"])), 200
        data = request.get_json(force=True, silent=True) or {}
        src = (caller.get("paired_device") or {}).get("device_name") or "Windows Desktop"
        return jsonify(device_pairing_manager.set_shared_clipboard(caller["user_id"], data.get("text", ""), source_device=src)), 200

    @bp.route("/api/pairing/remote/status", methods=["GET"])
    def api_pairing_remote_status():
        caller, err_resp, err_code = _paired_or_user()
        if err_resp:
            return err_resp, err_code
        from core.workstation_control import workstation_control
        from core.workspace_presets import workspace_presets_manager
        return jsonify({
            "status": "success",
            "metrics": system_controller.get_realtime_metrics(),
            "battery": workstation_control.get_battery_status(),
            "presets": workspace_presets_manager.list_presets(),
        }), 200

    @bp.route("/api/pairing/remote/action", methods=["POST"])
    def api_pairing_remote_action():
        caller, err_resp, err_code = _paired_or_user()
        if err_resp:
            return err_resp, err_code
        data = request.get_json(force=True, silent=True) or {}
        act = str(data.get("action") or "").lower().strip()
        if act == "apply_preset":
            from core.workspace_presets import workspace_presets_manager
            return jsonify(workspace_presets_manager.apply_preset(data.get("preset_id", ""), system_controller=system_controller, dry_run=bool(data.get("dry_run", False)))), 200
        if act == "media_control":
            return jsonify({"status": "success", "result": system_controller.media_control(data.get("op", "playpause"))}), 200
        return jsonify({"status": "error", "message": "Paired remote channel permits only status, clipboard, presets, and media controls."}), 403

    # ── 11. Modular Plugins ──
    @bp.route("/api/plugins", methods=["GET"])
    def api_plugins_list():
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        from core.plugin_manager import plugin_manager
        return jsonify(plugin_manager.list_all_plugins()), 200

    @bp.route("/api/plugins/<name>/config", methods=["POST"])
    def api_plugins_config(name):
        ok, user_or_resp, code = require_verified_user()
        if not ok:
            return user_or_resp, code
        data = request.get_json(force=True, silent=True) or {}
        from core.plugin_manager import plugin_manager
        res = plugin_manager.configure_plugin(
            name,
            enabled=data.get("enabled") if "enabled" in data else None,
            permission=data.get("permission"),
            config=data.get("config"),
        )
        return jsonify(res), 200

    return bp
