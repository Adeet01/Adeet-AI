"""
Adeet AI — Developer Git & Codebase Inspection Engine
Provides safe Git status, branch info, diff summaries, commit message prep,
and test execution without ever auto-committing or force-pushing without approval.
"""

import os
import subprocess
from typing import Any, Dict, List, Optional


def _run_git(repo_dir: str, args: List[str], timeout: int = 10) -> Dict[str, Any]:
    try:
        r = subprocess.run(
            ["git", "-C", repo_dir] + args,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
        return {
            "ok": r.returncode == 0,
            "returncode": r.returncode,
            "stdout": (r.stdout or "").strip(),
            "stderr": (r.stderr or "").strip(),
        }
    except Exception as e:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(e)}


def get_git_summary(repo_dir: str) -> Dict[str, Any]:
    abs_dir = os.path.abspath(repo_dir)
    if not os.path.isdir(abs_dir):
        return {"status": "error", "message": f"Directory not found: {repo_dir}"}
    chk = _run_git(abs_dir, ["rev-parse", "--is-inside-work-tree"])
    if not chk["ok"] or chk["stdout"].lower() != "true":
        return {"status": "not_git_repo", "directory": abs_dir, "message": "Not inside a Git repository."}

    branch = _run_git(abs_dir, ["rev-parse", "--abbrev-ref", "HEAD"])["stdout"]
    status_porcelain = _run_git(abs_dir, ["status", "--short"])["stdout"]
    diff_stat = _run_git(abs_dir, ["diff", "--stat"])["stdout"]
    staged_stat = _run_git(abs_dir, ["diff", "--cached", "--stat"])["stdout"]
    recent = _run_git(abs_dir, ["log", "-n", "5", "--oneline"])["stdout"]
    changed_files = [ln.strip() for ln in status_porcelain.splitlines() if ln.strip()]

    return {
        "status": "success",
        "directory": abs_dir,
        "branch": branch,
        "changed_count": len(changed_files),
        "changed_files": changed_files[:80],
        "diff_stat": diff_stat,
        "staged_stat": staged_stat,
        "recent_commits": recent.splitlines(),
    }


def prepare_commit(repo_dir: str, message: str = "", confirmed: bool = False) -> Dict[str, Any]:
    summary = get_git_summary(repo_dir)
    if summary.get("status") != "success":
        return summary
    if summary["changed_count"] == 0:
        return {"status": "clean", "message": "Working tree is clean; nothing to commit.", "summary": summary}

    suggested_msg = (message or "").strip() or (
        f"Update {summary['changed_count']} file(s) on {summary['branch']}: "
        + ", ".join(c.split()[-1] for c in summary["changed_files"][:3])
    )
    if not confirmed:
        return {
            "status": "confirmation_required",
            "requires_confirmation": True,
            "branch": summary["branch"],
            "changed_files": summary["changed_files"][:30],
            "proposed_message": suggested_msg,
            "message": "Review changed files and confirm before staging/committing.",
        }

    abs_dir = os.path.abspath(repo_dir)
    add_r = _run_git(abs_dir, ["add", "-A"])
    if not add_r["ok"]:
        return {"status": "error", "message": f"git add failed: {add_r['stderr']}"}
    com_r = _run_git(abs_dir, ["commit", "-m", suggested_msg])
    if not com_r["ok"]:
        return {"status": "error", "message": f"git commit failed: {com_r['stderr'] or com_r['stdout']}"}
    return {"status": "success", "branch": summary["branch"], "commit_message": suggested_msg, "output": com_r["stdout"]}
