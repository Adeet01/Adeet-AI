"""
Adeet AI — AI Video Editing Studio Engine
Supports timeline editing (trim, split, merge, crop/resize, rotate, aspect ratio,
brightness/contrast, volume/royalty-free audio mix, SRT subtitles, text overlay,
transitions/effects, thumbnail extraction, quality presets), AI script/highlight/caption
tools, background job queue with cancellation, and direct handoff to Publishing Center.
"""

import json
import os
import secrets
import shutil
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

from core.paths import get_user_data_dir


ASPECT_RATIOS = {
    "16:9": (16, 9),
    "9:16": (9, 16),
    "1:1": (1, 1),
    "4:5": (4, 5),
}

QUALITY_PRESETS = {
    "1080p": {"height": 1080, "crf": "20", "audio_bitrate": "192k"},
    "720p": {"height": 720, "crf": "23", "audio_bitrate": "128k"},
    "480p": {"height": 480, "crf": "25", "audio_bitrate": "96k"},
}


def resolve_ffmpeg_binaries() -> Dict[str, Optional[str]]:
    ffmpeg_bin = os.environ.get("ADEET_FFMPEG_PATH", "").strip() or shutil.which("ffmpeg")
    ffprobe_bin = os.environ.get("ADEET_FFPROBE_PATH", "").strip() or shutil.which("ffprobe")
    if not ffmpeg_bin:
        try:
            import imageio_ffmpeg
            ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_bin = None
    return {"ffmpeg": ffmpeg_bin, "ffprobe": ffprobe_bin}


class VideoStudioEngine:
    def __init__(self, output_dir: Optional[str] = None):
        base_dir = os.path.join(get_user_data_dir(), "video_studio")
        self.output_dir = output_dir or base_dir
        os.makedirs(self.output_dir, exist_ok=True)
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._procs: Dict[str, subprocess.Popen] = {}

    def get_capabilities(self) -> Dict[str, Any]:
        bins = resolve_ffmpeg_binaries()
        return {
            "ffmpeg_available": bool(bins["ffmpeg"]),
            "ffprobe_available": bool(bins["ffprobe"]),
            "ffmpeg_path": bins["ffmpeg"] or "",
            "aspect_ratios": list(ASPECT_RATIOS.keys()),
            "quality_presets": list(QUALITY_PRESETS.keys()),
            "formats": ["mp4", "mov", "webm"],
            "effects": ["fade", "sepia", "vignette", "sharpen", "grayscale"],
            "royalty_free_tracks": [
                {"id": "synth_warm_ambient", "title": "Synthesized Warm Ambient (Royalty-Free)", "license": "Built-in generated CC0 audio"},
                {"id": "synth_upbeat_pulse", "title": "Synthesized Clean Lo-Fi Pulse (Royalty-Free)", "license": "Built-in generated CC0 audio"},
            ],
        }

    def _user_dir(self, user_id: int) -> str:
        d = os.path.join(self.output_dir, f"user_{int(user_id)}")
        os.makedirs(d, exist_ok=True)
        return d

    def probe_video(self, video_path: str) -> Dict[str, Any]:
        if not video_path or not os.path.isfile(video_path):
            return {"status": "error", "message": "Video file not found."}
        bins = resolve_ffmpeg_binaries()
        sz = os.path.getsize(video_path)
        meta: Dict[str, Any] = {
            "path": video_path,
            "filename": os.path.basename(video_path),
            "size_bytes": sz,
            "duration_sec": 0.0,
            "width": 0,
            "height": 0,
            "has_audio": False,
        }
        if bins["ffprobe"]:
            try:
                p = subprocess.run(
                    [bins["ffprobe"], "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", video_path],
                    capture_output=True, text=True, timeout=12,
                )
                if p.returncode == 0 and p.stdout:
                    info = json.loads(p.stdout)
                    fmt = info.get("format") or {}
                    meta["duration_sec"] = round(float(fmt.get("duration") or 0.0), 2)
                    for st in info.get("streams") or []:
                        if st.get("codec_type") == "video" and not meta["width"]:
                            meta["width"] = int(st.get("width") or 0)
                            meta["height"] = int(st.get("height") or 0)
                        elif st.get("codec_type") == "audio":
                            meta["has_audio"] = True
            except Exception:
                pass
        return {"status": "success", "metadata": meta}

    @staticmethod
    def build_ffmpeg_command(
        ffmpeg_bin: str,
        input_path: str,
        output_path: str,
        edits: Dict[str, Any],
    ) -> List[str]:
        """Constructs an explicit, injection-safe FFmpeg argv list from editing specs."""
        cmd: List[str] = [ffmpeg_bin, "-y"]
        trim_start = edits.get("trim_start")
        trim_end = edits.get("trim_end")
        if trim_start is not None and float(trim_start) > 0:
            cmd.extend(["-ss", str(float(trim_start))])
        cmd.extend(["-i", input_path])
        if trim_end is not None and float(trim_end) > 0:
            if trim_start is not None and float(trim_end) > float(trim_start):
                cmd.extend(["-t", str(round(float(trim_end) - float(trim_start), 3))])
            elif trim_start is None:
                cmd.extend(["-to", str(float(trim_end))])

        music_path = (edits.get("music_path") or "").strip()
        if music_path and os.path.isfile(music_path):
            cmd.extend(["-i", music_path])

        vf_parts: List[str] = []
        # Rotation
        rot = int(edits.get("rotate_deg") or 0)
        if rot == 90:
            vf_parts.append("transpose=1")
        elif rot == 180:
            vf_parts.append("transpose=1,transpose=1")
        elif rot == 270:
            vf_parts.append("transpose=2")

        # Crop
        crop = edits.get("crop")
        if isinstance(crop, dict) and all(k in crop for k in ("w", "h", "x", "y")):
            vf_parts.append(f"crop={int(crop['w'])}:{int(crop['h'])}:{int(crop['x'])}:{int(crop['y'])}")

        # Quality + aspect ratio scaling/padding
        quality = QUALITY_PRESETS.get(str(edits.get("quality", "720p")), QUALITY_PRESETS["720p"])
        target_h = int(quality["height"])
        aspect = edits.get("aspect_ratio")
        if aspect in ASPECT_RATIOS:
            aw, ah = ASPECT_RATIOS[aspect]
            target_w = int((target_h * aw / ah) // 2 * 2)
            if aw < ah and target_h == 1080:
                target_w, target_h = 1080, 1920
            vf_parts.append(f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black")
        else:
            vf_parts.append(f"scale=-2:{target_h}")

        # Brightness (-1.0..1.0) and contrast (0.0..2.0)
        br = float(edits.get("brightness", 0.0) or 0.0)
        ct = float(edits.get("contrast", 1.0) or 1.0)
        if abs(br) > 0.01 or abs(ct - 1.0) > 0.01:
            vf_parts.append(f"eq=brightness={max(-1.0, min(1.0, br)):.2f}:contrast={max(0.1, min(3.0, ct)):.2f}")

        # Effects & transitions
        effects = edits.get("effects") or []
        if "fade" in effects:
            vf_parts.append("fade=t=in:st=0:d=0.6")
        if "grayscale" in effects:
            vf_parts.append("format=gray")
        elif "sepia" in effects:
            vf_parts.append("colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131")
        if "vignette" in effects:
            vf_parts.append("vignette")
        if "sharpen" in effects:
            vf_parts.append("unsharp=5:5:0.8:3:3:0.4")

        # Text overlay
        overlay_text = (edits.get("text_overlay") or "").strip()
        if overlay_text:
            safe_txt = overlay_text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")[:120]
            vf_parts.append(f"drawtext=text='{safe_txt}':fontcolor=white:fontsize=36:box=1:boxcolor=black@0.45:x=(w-text_w)/2:y=h-th-40")

        # Subtitles SRT path
        srt_path = (edits.get("subtitles_srt_path") or "").strip()
        if srt_path and os.path.isfile(srt_path):
            escaped = srt_path.replace("\\", "/").replace(":", "\\:")
            vf_parts.append(f"subtitles='{escaped}'")

        if vf_parts:
            cmd.extend(["-vf", ",".join(vf_parts)])

        vol = float(edits.get("volume", 1.0) if edits.get("volume") is not None else 1.0)
        vol = max(0.0, min(3.0, vol))
        if music_path and os.path.isfile(music_path):
            cmd.extend(["-filter_complex", f"[0:a]volume={vol:.2f}[a0];[1:a]volume=0.35[a1];[a0][a1]amix=inputs=2:duration=first[aout]", "-map", "0:v", "-map", "[aout]"])
        elif abs(vol - 1.0) > 0.01:
            cmd.extend(["-af", f"volume={vol:.2f}"])

        ext = os.path.splitext(output_path)[1].lower()
        if ext == ".webm":
            cmd.extend(["-c:v", "libvpx-vp9", "-b:v", "1M", "-c:a", "libopus", output_path])
        else:
            cmd.extend(["-c:v", "libx264", "-crf", quality["crf"], "-preset", "medium", "-c:a", "aac", "-b:a", quality["audio_bitrate"], "-movflags", "+faststart", output_path])
        return cmd

    def generate_srt_subtitles(self, cues: List[Dict[str, Any]], user_id: int) -> Dict[str, Any]:
        """Writes standard SRT subtitle file from timed caption cues."""
        lines: List[str] = []
        for idx, c in enumerate(cues or [], 1):
            st = float(c.get("start", 0.0))
            en = float(c.get("end", st + 2.5))
            txt = (c.get("text") or "").strip()
            if not txt:
                continue
            lines.append(f"{idx}\n{self._fmt_srt_ts(st)} --> {self._fmt_srt_ts(en)}\n{txt}\n")
        srt_path = os.path.join(self._user_dir(user_id), f"captions_{secrets.token_hex(6)}.srt")
        with open(srt_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return {"status": "success", "srt_path": srt_path, "cue_count": len(lines)}

    @staticmethod
    def _fmt_srt_ts(seconds: float) -> str:
        ms = int(round(max(0.0, seconds) * 1000))
        h = ms // 3600000
        m = (ms % 3600000) // 60000
        s = (ms % 60000) // 1000
        rem = ms % 1000
        return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"

    def ai_analyze_and_suggest(self, video_path: Optional[str] = None, topic_or_transcript: str = "",
                               ai_engine: Any = None) -> Dict[str, Any]:
        """Generates AI highlights, Shorts/Reels clip windows, titles, descriptions, thumbnail concepts, and script help."""
        meta = {}
        if video_path and os.path.isfile(video_path):
            pr = self.probe_video(video_path)
            meta = pr.get("metadata") or {}
        dur = float(meta.get("duration_sec") or 60.0)
        w = int(meta.get("width") or 1920)
        h = int(meta.get("height") or 1080)
        short_ready = h > w and dur <= 60.0

        highlights = []
        if dur > 0:
            step = max(15.0, dur / 3.0)
            t = 0.0
            i = 1
            while t < dur and i <= 3:
                end_t = min(dur, round(t + min(30.0, step), 1))
                if end_t - t >= 5.0:
                    highlights.append({"clip": i, "start": round(t, 1), "end": end_t, "target_aspect": "9:16", "reason": f"Candidate Shorts/Reels segment #{i}"})
                t += step
                i += 1

        context = (topic_or_transcript or meta.get("filename") or "Adeet AI Video").strip()
        ai_ideas: Dict[str, Any] = {
            "suggested_titles": [f"{context[:60]} — Key Highlights", f"Quick Guide: {context[:55]}"],
            "suggested_description": f"{context}\n\nEdited with Adeet AI Video Studio.",
            "thumbnail_concepts": [
                "High-contrast clean frame with 3-word bold hook on left + subject focus on right",
                "Split before/after visual card using warm terracotta accent",
            ],
            "script_outline": [
                "0:00–0:05 Hook: state the problem clearly",
                "0:05–0:35 Core demonstration & visual payoff",
                "0:35–0:55 Summary & next step",
            ],
        }
        if ai_engine is not None and context:
            prompt = (
                f"Provide concise video editing suggestions in strict JSON for topic/video ({dur}s):\n{context[:1200]}\n"
                f"Keys: suggested_titles (list of 3), suggested_description (str), thumbnail_concepts (list of 2), script_outline (list of 3)."
            )
            try:
                res = ai_engine.generate_response(prompt, mode="normal")
                raw = (res or {}).get("reply") or ""
                s, e = raw.find("{"), raw.rfind("}")
                if s != -1 and e > s:
                    parsed = json.loads(raw[s:e + 1])
                    if isinstance(parsed, dict):
                        ai_ideas.update(parsed)
            except Exception:
                pass

        return {
            "status": "success",
            "video_metadata": meta,
            "is_vertical_shorts_native": short_ready,
            "recommended_shorts_format": "9:16 (1080x1920, <=60s)",
            "suggested_highlights": highlights,
            **ai_ideas,
        }

    def start_export_job(self, user_id: int, edits: Dict[str, Any]) -> Dict[str, Any]:
        input_path = (edits.get("input_path") or "").strip()
        merge_paths = [p for p in (edits.get("merge_paths") or []) if p and os.path.isfile(p)]
        if not merge_paths and (not input_path or not os.path.isfile(input_path)):
            return {"status": "error", "message": "Valid local input video file is required."}

        bins = resolve_ffmpeg_binaries()
        if not bins["ffmpeg"]:
            return {
                "status": "error",
                "code": "FFMPEG_NOT_INSTALLED",
                "message": "FFmpeg is not installed on this workstation. Install FFmpeg (e.g., winget install Gyan.FFmpeg or pip install imageio-ffmpeg) to render video exports.",
            }

        ext = str(edits.get("format", "mp4")).lower().lstrip(".")
        if ext not in ("mp4", "mov", "webm"):
            ext = "mp4"
        job_id = f"vid_{secrets.token_hex(8)}"
        out_path = os.path.join(self._user_dir(user_id), f"export_{job_id}.{ext}")

        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "user_id": int(user_id),
                "state": "queued",
                "progress_pct": 0,
                "output_path": out_path,
                "error": "",
                "cancelled": False,
                "created_at": time.time(),
            }

        def worker():
            try:
                with self._lock:
                    if self._jobs[job_id]["cancelled"]:
                        return
                    self._jobs[job_id]["state"] = "processing"
                    self._jobs[job_id]["progress_pct"] = 15

                actual_input = input_path
                concat_list_path = None
                if merge_paths and len(merge_paths) >= 2:
                    concat_list_path = os.path.join(self._user_dir(user_id), f"concat_{job_id}.txt")
                    with open(concat_list_path, "w", encoding="utf-8") as cf:
                        for mp in merge_paths:
                            escaped = mp.replace("'", "'\\''")
                            cf.write(f"file '{escaped}'\n")
                    cmd = [bins["ffmpeg"], "-y", "-f", "concat", "-safe", "0", "-i", concat_list_path, "-c", "copy", out_path]
                else:
                    cmd = self.build_ffmpeg_command(bins["ffmpeg"], actual_input, out_path, edits)

                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                with self._lock:
                    self._procs[job_id] = proc
                _, stderr_txt = proc.communicate(timeout=300)
                with self._lock:
                    self._procs.pop(job_id, None)
                    job = self._jobs[job_id]
                    if job["cancelled"]:
                        job["state"] = "cancelled"
                    elif proc.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
                        job["state"] = "completed"
                        job["progress_pct"] = 100
                        job["size_bytes"] = os.path.getsize(out_path)
                    else:
                        job["state"] = "failed"
                        job["error"] = (stderr_txt or f"FFmpeg exited with code {proc.returncode}")[-500:]
                if concat_list_path and os.path.exists(concat_list_path):
                    try:
                        os.remove(concat_list_path)
                    except Exception:
                        pass
            except Exception as e:
                with self._lock:
                    self._procs.pop(job_id, None)
                    self._jobs[job_id]["state"] = "failed"
                    self._jobs[job_id]["error"] = str(e)

        threading.Thread(target=worker, daemon=True).start()
        return {"status": "success", "job_id": job_id, "output_path": out_path}

    def get_job_status(self, user_id: int, job_id: str) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or int(job["user_id"]) != int(user_id):
                return {"status": "error", "message": "Video job not found."}
            return {"status": "success", **dict(job)}

    def cancel_job(self, user_id: int, job_id: str) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or int(job["user_id"]) != int(user_id):
                return {"status": "error", "message": "Video job not found."}
            job["cancelled"] = True
            job["state"] = "cancelled"
            proc = self._procs.get(job_id)
            if proc:
                try:
                    proc.terminate()
                except Exception:
                    pass
        return {"status": "success", "job_id": job_id, "state": "cancelled"}
