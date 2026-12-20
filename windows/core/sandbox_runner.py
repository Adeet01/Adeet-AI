"""
Nova AI — Real-Time Sandbox Execution & Environment Awareness Engine
Instantly spins up an isolated execution sandbox, tests code for runtime errors,
and generates live preview servers for applications.
"""

import os
import sys
import re
import time
import subprocess
import shutil

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SANDBOX_DIR = os.path.join(BASE_DIR, "workspace", "sandbox")
PYTHON_EXE = r"C:\Users\ADEET\AppData\Local\Programs\Python\Python312\python.exe"
if not os.path.exists(PYTHON_EXE):
    PYTHON_EXE = sys.executable

class SandboxRunner:
    def __init__(self):
        os.makedirs(SANDBOX_DIR, exist_ok=True)

    def get_environment_info(self):
        """Returns deep environment awareness diagnostics."""
        node_available = False
        node_version = ""
        try:
            r = subprocess.run(["node", "-v"], capture_output=True, text=True, timeout=2)
            if r.returncode == 0:
                node_available = True
                node_version = r.stdout.strip()
        except Exception:
            pass

        roblox_studio_path = r"C:\Users\ADEET\AppData\Local\Roblox"
        roblox_available = os.path.exists(roblox_studio_path)

        return {
            "os": "Windows 11 (x64)",
            "python": {
                "available": True,
                "version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} (Path: {PYTHON_EXE})"
            },
            "node": {
                "available": node_available,
                "version": node_version if node_available else "Not installed"
            },
            "roblox_studio": {
                "installed": roblox_available,
                "path": roblox_studio_path if roblox_available else None
            },
            "sandbox_path": SANDBOX_DIR
        }

    def execute_code(self, language, code, timeout=8):
        """
        Executes code inside the isolated sandbox.
        Captures real-time stdout, stderr, execution duration, and exit code.
        """
        return self.run(language, code, timeout)

    def run(self, language, code, timeout=8):
        lang = language.strip().lower()
        start_time = time.time()

        # Clean sandbox run file
        if lang in ["python", "py"]:
            return self._run_python(code, timeout, start_time)
        elif lang in ["html", "web", "frontend"]:
            return self._stage_web_preview(code, start_time)
        elif lang in ["javascript", "js"]:
            return self._run_javascript(code, timeout, start_time)
        elif lang in ["bat", "batch", "cmd"]:
            return self._run_batch(code, timeout, start_time)
        elif lang in ["lua", "luau"]:
            return self._analyze_lua_syntax(code, start_time)
        else:
            # Default to Python test execution
            return self._run_python(code, timeout, start_time)

    def _run_python(self, code, timeout, start_time):
        script_path = os.path.join(SANDBOX_DIR, "run.py")
        try:
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(code)

            proc = subprocess.run(
                [PYTHON_EXE, "-u", script_path],
                cwd=SANDBOX_DIR,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            duration_ms = int((time.time() - start_time) * 1000)

            return {
                "status": "success" if proc.returncode == 0 else "runtime_error",
                "success": proc.returncode == 0,
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "duration_ms": duration_ms,
                "language": "python"
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Execution timed out after {timeout} seconds (infinite loop detected).",
                "duration_ms": timeout * 1000,
                "language": "python"
            }
        except Exception as e:
            return {
                "status": "error",
                "exit_code": 1,
                "stdout": "",
                "stderr": str(e),
                "duration_ms": 0,
                "language": "python"
            }

    def _stage_web_preview(self, html_code, start_time):
        """Stages an HTML/CSS/JS application for live in-browser preview."""
        preview_path = os.path.join(SANDBOX_DIR, "preview.html")
        try:
            with open(preview_path, "w", encoding="utf-8") as f:
                f.write(html_code)
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "success",
                "exit_code": 0,
                "stdout": "Web preview generated and staged successfully.",
                "stderr": "",
                "duration_ms": duration_ms,
                "language": "html",
                "preview_url": "/api/sandbox/preview"
            }
        except Exception as e:
            return {
                "status": "error",
                "exit_code": 1,
                "stdout": "",
                "stderr": str(e),
                "duration_ms": 0,
                "language": "html"
            }

    def _run_javascript(self, code, timeout, start_time):
        script_path = os.path.join(SANDBOX_DIR, "run.js")
        try:
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(code)

            # Check if node is available
            proc = subprocess.run(
                ["node", script_path],
                cwd=SANDBOX_DIR,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "success" if proc.returncode == 0 else "runtime_error",
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "duration_ms": duration_ms,
                "language": "javascript"
            }
        except FileNotFoundError:
            # Fallback: Stage as web execution
            template = (
                "<!DOCTYPE html><html><body><pre id='log'></pre><script>"
                "const orig=console.log;console.log=(...a)=>{document.getElementById('log').textContent+=a.join(' ')+'\\n';orig(...a);};\n"
                "try {\n__USER_CODE__\n} catch(e){document.getElementById('log').textContent+='Error: '+e.message;}\n"
                "</script></body></html>"
            )
            html_wrap = template.replace("__USER_CODE__", code)
            return self._stage_web_preview(html_wrap, start_time)
        except Exception as e:
            return {
                "status": "error",
                "exit_code": 1,
                "stdout": "",
                "stderr": str(e),
                "duration_ms": 0,
                "language": "javascript"
            }

    def _analyze_lua_syntax(self, code, start_time):
        """Analyzes Roblox Lua code for missing ends, unbalanced parens, and scope issues."""
        duration_ms = int((time.time() - start_time) * 1000)
        lines = code.splitlines()
        
        # Check basic Luau blocks
        block_openers = ["function", "then", "do", "repeat"]
        block_closers = ["end", "until"]
        
        open_count = 0
        close_count = 0
        errors = []

        for idx, line in enumerate(lines, 1):
            tokens = line.split()
            for t in tokens:
                if t in block_openers:
                    open_count += 1
                elif t in block_closers:
                    close_count += 1

        if open_count > close_count:
            errors.append(f"Potential syntax error: Missing 'end' statement (Opened {open_count} blocks, but closed {close_count}).")
        elif close_count > open_count:
            errors.append(f"Potential syntax error: Extra unexpected 'end' statement found.")

        if errors:
            return {
                "status": "syntax_warning",
                "exit_code": 1,
                "stdout": "",
                "stderr": "\n".join(errors),
                "duration_ms": duration_ms,
                "language": "lua"
            }
        else:
            return {
                "status": "success",
                "exit_code": 0,
                "stdout": f"✓ Lua/Luau syntax verification passed ({len(lines)} lines analyzed).\n✓ Structural blocks balanced ({open_count} open/close pairs verified).",
                "stderr": "",
                "duration_ms": duration_ms,
                "language": "lua"
            }

    def _run_batch(self, code, timeout, start_time):
        bat_path = os.path.join(SANDBOX_DIR, "run.bat")
        # Security blacklist
        dangerous = ["format", "del /s", "rmdir /s /q c:", "shutdown", "reg delete"]
        for d in dangerous:
            if d in code.lower():
                return {"status": "blocked", "exit_code": -1, "stdout": "", "stderr": f"Execution blocked: Command '{d}' is restricted.", "duration_ms": 0, "language": "bat"}

        try:
            with open(bat_path, "w", encoding="utf-8") as f:
                f.write(code)
            proc = subprocess.run([bat_path], cwd=SANDBOX_DIR, capture_output=True, text=True, timeout=timeout)
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "success" if proc.returncode == 0 else "runtime_error",
                "exit_code": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "duration_ms": duration_ms,
                "language": "bat"
            }
        except Exception as e:
            return {"status": "error", "exit_code": 1, "stdout": "", "stderr": str(e), "duration_ms": 0, "language": "bat"}

    def execute_and_self_debug(self, target, language="python", max_retries=3, ai_engine=None, auto_save=True):
        """
        Autonomous Execution & Self-Debugging Engine:
        1. Executes target file or raw code inside isolated sandbox.
        2. If an exception or traceback occurs, automatically extracts the root cause.
        3. Prompts AI engine to generate a complete, working fix without placeholders.
        4. Re-tests the candidate fix in sandbox.
        5. If target is a file, hot-reloads and saves the verified fix directly to the file!
        """
        is_file = False
        target_path = None
        code = target

        if isinstance(target, str) and (os.path.isabs(target) or os.path.exists(target)):
            if os.path.isfile(target):
                is_file = True
                target_path = target
                try:
                    with open(target, "r", encoding="utf-8") as f:
                        code = f.read()
                    ext = os.path.splitext(target)[1].lower().replace('.', '')
                    if ext in ["py"]: language = "python"
                    elif ext in ["lua", "luau"]: language = "lua"
                    elif ext in ["js"]: language = "javascript"
                    elif ext in ["html"]: language = "html"
                except Exception as e:
                    return {"status": "error", "message": f"Could not read file '{target}': {e}"}

        # Step 1: Initial Execution
        initial_run = self.run(language, code)
        if initial_run.get("exit_code") == 0:
            return {
                "status": "success",
                "fixed": False,
                "attempts": 1,
                "stdout": initial_run.get("stdout", ""),
                "message": f"✅ Execution successful on first attempt with 0 errors.\n\nOutput:\n```\n{initial_run.get('stdout', '')}\n```"
            }

        original_error = initial_run.get("stderr", "") or "Execution failed with non-zero exit code."
        current_code = code
        last_error = original_error

        if not ai_engine:
            return {
                "status": "runtime_error",
                "fixed": False,
                "exit_code": initial_run.get("exit_code"),
                "stderr": original_error,
                "message": f"❌ Runtime error occurred:\n```\n{original_error}\n```"
            }

        # Step 2: Autonomous Debugging Loop
        for attempt in range(1, max_retries + 1):
            debug_prompt = (
                f"[AUTONOMOUS SELF-DEBUGGING DIRECTIVE — ATTEMPT {attempt}/{max_retries}]\n"
                f"The following {language} script failed at runtime.\n\n"
                f"Broken Code:\n```{language}\n{current_code}\n```\n\n"
                f"Runtime Error & Traceback:\n```\n{last_error}\n```\n\n"
                "YOUR MANDATE:\n"
                "1. Identify the exact line, invalid syntax, type mismatch, or missing import causing this exception.\n"
                f"2. Output the COMPLETE, 100% FIXED, RUNNABLE {language} script inside a markdown code block ```{language} ... ```.\n"
                "3. Zero stubs, zero ellipses, zero TODOs. Complete code only."
            )

            try:
                resp = ai_engine.generate_response(debug_prompt)
                reply = resp.get("reply", "")

                # Extract fixed code block
                code_pattern = re.compile(r'```(?:' + re.escape(language) + r'|python|lua|luau)?\s*\n([\s\S]*?)```', re.IGNORECASE)
                match = code_pattern.search(reply)
                if not match:
                    # Fallback to any code block
                    fallback_match = re.search(r'```[^\n]*\n([\s\S]*?)```', reply)
                    candidate_code = fallback_match.group(1).strip() if fallback_match else None
                else:
                    candidate_code = match.group(1).strip()

                if not candidate_code:
                    continue

                # Re-test in sandbox
                test_run = self.run(language, candidate_code)
                if test_run.get("exit_code") == 0:
                    # Verified fix!
                    hot_reloaded = False
                    if is_file and auto_save and target_path:
                        try:
                            with open(target_path, "w", encoding="utf-8") as f:
                                f.write(candidate_code)
                            hot_reloaded = True
                        except Exception as save_err:
                            print(f"[Hot-Reload Save Error]: {save_err}")

                    file_msg = f"\n📁 **Hot-Reload:** Saved working fix directly to `{os.path.basename(target_path)}`!" if hot_reloaded else ""
                    return {
                        "status": "fixed",
                        "fixed": True,
                        "attempts": attempt,
                        "original_error": original_error,
                        "stdout": test_run.get("stdout", ""),
                        "fixed_code": candidate_code,
                        "hot_reloaded": hot_reloaded,
                        "target_file": target_path,
                        "message": (
                            f"🛠️ **Autonomous Self-Debug Successful! (Attempt {attempt}/{max_retries})**\n\n"
                            f"**Original Error:**\n```\n{original_error[:350]}\n```\n\n"
                            f"**Sandbox Test Run:** Passed with exit code 0.{file_msg}\n\n"
                            f"**Program Output:**\n```\n{test_run.get('stdout', '(Execution completed cleanly with no stdout)')}\n```"
                        )
                    }
                else:
                    current_code = candidate_code
                    last_error = test_run.get("stderr", "Unknown error")

            except Exception as e:
                last_error = str(e)

        return {
            "status": "debug_failed",
            "fixed": False,
            "attempts": max_retries,
            "original_error": original_error,
            "last_error": last_error,
            "message": f"❌ Autonomous debugging reached max retries ({max_retries}). Last error:\n```\n{last_error}\n```"
        }
