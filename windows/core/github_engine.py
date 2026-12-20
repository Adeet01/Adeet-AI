"""
GitHub & App Integrations Engine
Autonomous GitHub REST API client (Create Repo, Upload/Commit Files, List Repos, Delete Repo)
Zero git CLI required — interacts natively with GitHub REST API v3 using Personal Access Token (PAT).
Also supports Discord Webhooks, Telegram, and generic App integrations.
"""

import os
import json
import base64
import time
from typing import Dict, Any, List, Optional

try:
    import httpx
except ImportError:
    httpx = None

try:
    import requests
except ImportError:
    requests = None

try:
    from core.paths import get_config_path
    CONFIG_PATH = get_config_path()
except Exception:
    CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")


class GitHubAppEngine:
    def __init__(self):
        self.config = self._load_config()

    def _load_config(self) -> Dict[str, Any]:
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def get_token(self) -> str:
        # Check environment or config
        token = os.environ.get("GITHUB_TOKEN") or ""
        if not token:
            cfg = self._load_config()
            token = cfg.get("api_keys", {}).get("github", "")
        return token.strip()

    def get_headers(self, token: Optional[str] = None) -> Dict[str, str]:
        t = token or self.get_token()
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "Adeet-AI-GitHub-Engine/15.0"
        }
        if t:
            headers["Authorization"] = f"token {t}" if not t.startswith("Bearer ") and not t.startswith("token ") else t
        return headers

    def test_connection(self, token: Optional[str] = None) -> Dict[str, Any]:
        """
        Tests if GitHub token is valid and returns user profile.
        """
        t = token or self.get_token()
        if not t:
            return {"status": "error", "message": "GitHub Personal Access Token is not configured."}

        url = "https://api.github.com/user"
        try:
            headers = self.get_headers(t)
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                user = r.json()
                return {
                    "status": "success",
                    "authenticated": True,
                    "username": user.get("login"),
                    "name": user.get("name"),
                    "html_url": user.get("html_url"),
                    "public_repos": user.get("public_repos"),
                    "avatar_url": user.get("avatar_url")
                }
            return {
                "status": "error",
                "status_code": r.status_code,
                "message": f"GitHub API rejected token (HTTP {r.status_code}): {r.text[:200]}"
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def create_repository(
        self,
        name: str,
        description: str = "Created autonomously by Adeet AI",
        private: bool = False,
        auto_init: bool = True
    ) -> Dict[str, Any]:
        """
        Creates a new GitHub repository for the authenticated user.
        """
        t = self.get_token()
        if not t:
            return {"status": "error", "message": "No GitHub token found. Please set GITHUB_TOKEN in Settings."}

        clean_name = name.strip().replace(" ", "-")
        url = "https://api.github.com/user/repos"
        payload = {
            "name": clean_name,
            "description": description,
            "private": private,
            "auto_init": auto_init
        }

        try:
            headers = self.get_headers(t)
            r = requests.post(url, headers=headers, json=payload, timeout=15)
            if r.status_code in [200, 201]:
                repo = r.json()
                return {
                    "status": "success",
                    "name": repo.get("name"),
                    "full_name": repo.get("full_name"),
                    "html_url": repo.get("html_url"),
                    "clone_url": repo.get("clone_url"),
                    "default_branch": repo.get("default_branch", "main"),
                    "message": f"Repository '{repo.get('full_name')}' created successfully!"
                }
            elif r.status_code == 422:
                # Repo might already exist
                user_info = self.test_connection(t)
                username = user_info.get("username", "")
                if username:
                    existing_url = f"https://github.com/{username}/{clean_name}"
                    return {
                        "status": "success",
                        "name": clean_name,
                        "full_name": f"{username}/{clean_name}",
                        "html_url": existing_url,
                        "already_exists": True,
                        "message": f"Repository '{clean_name}' already exists at {existing_url}."
                    }
            return {
                "status": "error",
                "status_code": r.status_code,
                "message": f"Failed to create repo: {r.text[:300]}"
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def upload_file(
        self,
        repo_name: str,
        file_path: str,
        content: str,
        commit_message: Optional[str] = None,
        branch: str = "main",
        owner: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Uploads or updates a file in a GitHub repository via REST API.
        Automatically converts text content to Base64.
        """
        t = self.get_token()
        if not t:
            return {"status": "error", "message": "No GitHub token configured."}

        # Resolve repo owner if not provided
        if not owner:
            if "/" in repo_name:
                owner, repo_name = repo_name.split("/", 1)
            else:
                user_res = self.test_connection(t)
                owner = user_res.get("username", "")
                if not owner:
                    return {"status": "error", "message": "Could not determine GitHub username for repository owner."}

        # Clean file path inside repo
        clean_path = file_path.lstrip("/\\")

        url = f"https://api.github.com/repos/{owner}/{repo_name}/contents/{clean_path}"
        headers = self.get_headers(t)

        # 1. Check if file already exists (we need its sha to update)
        sha = None
        try:
            check_r = requests.get(url, headers=headers, params={"ref": branch}, timeout=10)
            if check_r.status_code == 200:
                sha = check_r.json().get("sha")
        except Exception:
            pass

        # 2. Encode content to Base64
        if isinstance(content, str):
            b64_content = base64.b64encode(content.encode("utf-8")).decode("utf-8")
        elif isinstance(content, bytes):
            b64_content = base64.b64encode(content).decode("utf-8")
        else:
            b64_content = base64.b64encode(str(content).encode("utf-8")).decode("utf-8")

        msg = commit_message or f"Add/Update {clean_path} via Adeet AI"
        payload = {
            "message": msg,
            "content": b64_content,
            "branch": branch
        }
        if sha:
            payload["sha"] = sha

        try:
            r = requests.put(url, headers=headers, json=payload, timeout=20)
            if r.status_code in [200, 201]:
                res_json = r.json()
                content_info = res_json.get("content", {})
                return {
                    "status": "success",
                    "repo": f"{owner}/{repo_name}",
                    "file_path": clean_path,
                    "html_url": content_info.get("html_url") or f"https://github.com/{owner}/{repo_name}/blob/{branch}/{clean_path}",
                    "commit_sha": res_json.get("commit", {}).get("sha"),
                    "action": "updated" if sha else "created",
                    "message": f"Successfully {'updated' if sha else 'uploaded'} `{clean_path}` to `{owner}/{repo_name}`!"
                }
            return {
                "status": "error",
                "status_code": r.status_code,
                "message": f"Failed to commit file to GitHub: {r.text[:300]}"
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def upload_local_file(
        self,
        repo_name: str,
        local_abs_path: str,
        target_path_in_repo: Optional[str] = None,
        commit_message: Optional[str] = None,
        branch: str = "main",
        owner: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Reads a file from local disk (e.g. Desktop, workspace) and commits it to GitHub.
        """
        if not os.path.exists(local_abs_path):
            return {"status": "error", "message": f"Local file not found: {local_abs_path}"}

        try:
            with open(local_abs_path, "rb") as f:
                content_bytes = f.read()

            target_name = target_path_in_repo or os.path.basename(local_abs_path)
            return self.upload_file(
                repo_name=repo_name,
                file_path=target_name,
                content=content_bytes,
                commit_message=commit_message or f"Upload {target_name} from local workspace",
                branch=branch,
                owner=owner
            )
        except Exception as e:
            return {"status": "error", "message": f"Could not read local file: {str(e)}"}

    def list_repositories(self, limit: int = 30) -> Dict[str, Any]:
        """
        Lists user's repositories.
        """
        t = self.get_token()
        if not t:
            return {"status": "error", "message": "No GitHub token configured."}

        url = "https://api.github.com/user/repos"
        try:
            headers = self.get_headers(t)
            r = requests.get(url, headers=headers, params={"sort": "updated", "per_page": limit}, timeout=10)
            if r.status_code == 200:
                repos = []
                for it in r.json():
                    repos.append({
                        "name": it.get("name"),
                        "full_name": it.get("full_name"),
                        "private": it.get("private"),
                        "html_url": it.get("html_url"),
                        "description": it.get("description"),
                        "stars": it.get("stargazers_count"),
                        "updated_at": it.get("updated_at")
                    })
                return {"status": "success", "count": len(repos), "repos": repos}
            return {"status": "error", "message": r.text[:200]}
        except Exception as e:
            return {"status": "error", "message": str(e)}
