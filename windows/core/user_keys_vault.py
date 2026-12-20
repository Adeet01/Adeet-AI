"""
Adeet AI — Per-User Encrypted AI Provider Key Vault (Desktop / Flask Backend)
Stores individual Google Gemini, Groq, and OpenAI API keys per authenticated user.
Encryption: AES-256-GCM bound to SHA-256(user_id) via `.adeet_oauth_vault.key` or `ADEET_OAUTH_VAULT_KEY`.
Zero cross-user sharing and zero owner-key fallback.
"""

import base64
import hashlib
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.paths import get_user_data_dir

VALID_AI_PROVIDERS = ("gemini", "groq", "openai")
VALID_SELECTABLE_PROVIDERS = ("auto", "gemini", "groq", "openai", "ollama")
DEFAULT_PROVIDER_ORDER = ["gemini", "groq", "openai"]
DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:3b"


def _hash_uid(user_id: str) -> str:
    return hashlib.sha256(str(user_id or "").encode("utf-8")).hexdigest()


def mask_api_key(raw_key: str) -> str:
    s = str(raw_key or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


def validate_api_key_input(provider: str, raw_key: str) -> Tuple[bool, str]:
    p = str(provider or "").strip().lower()
    if p not in VALID_AI_PROVIDERS:
        return False, "Unsupported provider. Choose gemini, groq, or openai."
    clean = str(raw_key or "").strip()
    if not clean:
        return False, f"API key for {p} cannot be empty."
    if "..." in clean or "****" in clean or "\u2022" in clean or "[REDACTED]" in clean.upper() or "CONFIGURED" in clean.upper():
        return False, f"Provide a complete unmasked API key for {p}."
    if len(clean) < 12 or len(clean) > 512:
        return False, f"API key for {p} has an invalid length."
    if re.search(r"\s", clean):
        return False, f"API key for {p} must not contain whitespace."
    return True, clean


def normalize_provider_order(order: Any = None, primary: str = "") -> List[str]:
    seen = set()
    out: List[str] = []
    pref = str(primary or "").strip().lower()
    if pref in VALID_AI_PROVIDERS:
        seen.add(pref)
        out.append(pref)
    if isinstance(order, list):
        for item in order:
            p = str(item or "").strip().lower()
            if p in VALID_AI_PROVIDERS and p not in seen:
                seen.add(p)
                out.append(p)
    for p in VALID_AI_PROVIDERS:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


class UserKeysVault:
    """AES-256-GCM encrypted per-user AI API key store isolated on disk by SHA-256(user_id)."""

    def __init__(self, vault_dir: Optional[str] = None, key_file_path: Optional[str] = None):
        data_dir = get_user_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        self.key_file_path = key_file_path or os.path.join(data_dir, ".adeet_oauth_vault.key")
        self.vault_dir = vault_dir or os.path.join(data_dir, "user_ai_keys")
        os.makedirs(self.vault_dir, exist_ok=True)
        self._aes_key = self._load_or_create_aes_key()

    def _load_or_create_aes_key(self) -> bytes:
        env_key = os.environ.get("ADEET_OAUTH_VAULT_KEY", "").strip()
        if env_key:
            return hashlib.sha256(env_key.encode("utf-8")).digest()
        if os.path.exists(self.key_file_path):
            with open(self.key_file_path, "rb") as f:
                raw = f.read().strip()
            if raw:
                return hashlib.sha256(raw).digest()
        # Generate compatible 44-byte urlsafe key material if not created yet
        new_raw = base64.urlsafe_b64encode(os.urandom(32))
        with open(self.key_file_path, "wb") as f:
            f.write(new_raw)
        try:
            os.chmod(self.key_file_path, 0o600)
        except Exception:
            pass
        return hashlib.sha256(new_raw).digest()

    def _record_path(self, user_id: str) -> str:
        return os.path.join(self.vault_dir, f"{_hash_uid(user_id)}.json")

    def _encrypt_payload(self, payload: Dict[str, Any]) -> str:
        aesgcm = AESGCM(self._aes_key)
        nonce = os.urandom(12)
        plain = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        ct = aesgcm.encrypt(nonce, plain, None)
        return (
            base64.urlsafe_b64encode(nonce).decode("ascii").rstrip("=")
            + "."
            + base64.urlsafe_b64encode(ct).decode("ascii").rstrip("=")
        )

    def _decrypt_payload(self, blob: str) -> Dict[str, Any]:
        parts = str(blob or "").split(".")
        if len(parts) != 2:
            raise ValueError("Malformed encrypted user key payload.")

        def _b64dec(s: str) -> bytes:
            pad = "=" * ((4 - len(s) % 4) % 4)
            return base64.urlsafe_b64decode(s + pad)

        nonce = _b64dec(parts[0])
        ct = _b64dec(parts[1])
        plain = AESGCM(self._aes_key).decrypt(nonce, ct, None)
        return json.loads(plain.decode("utf-8"))

    def _empty_vault(self, user_id: str) -> Dict[str, Any]:
        return {
            "owner_sha": _hash_uid(user_id),
            "provider": "auto",
            "model_ollama": DEFAULT_OLLAMA_MODEL,
            "models": {},
            "provider_order": list(DEFAULT_PROVIDER_ORDER),
            "keys": {},
        }

    def load_user_vault(self, user_id: str) -> Dict[str, Any]:
        uid = str(user_id or "").strip()
        if not uid:
            raise ValueError("user_id is required")
        fp = self._record_path(uid)
        owner_sha = _hash_uid(uid)
        if not os.path.exists(fp):
            return self._empty_vault(uid)
        with open(fp, "r", encoding="utf-8") as f:
            wrapper = json.load(f)
        if wrapper.get("owner_sha") and wrapper.get("owner_sha") != owner_sha:
            raise PermissionError("User key vault ownership mismatch.")
        decrypted = self._decrypt_payload(wrapper.get("enc", ""))
        if decrypted.get("owner_sha") != owner_sha:
            raise PermissionError("Decrypted user key vault ownership mismatch.")
        clean_keys: Dict[str, Dict[str, Any]] = {}
        src_keys = decrypted.get("keys") or {}
        for p in VALID_AI_PROVIDERS:
            entry = src_keys.get(p)
            if isinstance(entry, dict) and isinstance(entry.get("api_key"), str) and entry["api_key"].strip():
                clean_keys[p] = {
                    "api_key": entry["api_key"].strip(),
                    "model": (str(entry.get("model") or "").strip()[:80] or None),
                    "updated_at": int(entry.get("updated_at") or wrapper.get("updated_at") or int(time.time())),
                }
        pref_provider = str(decrypted.get("provider") or "auto").strip().lower()
        if pref_provider not in VALID_SELECTABLE_PROVIDERS:
            pref_provider = "auto"
        model_ollama = str(decrypted.get("model_ollama") or DEFAULT_OLLAMA_MODEL).strip()[:120] or DEFAULT_OLLAMA_MODEL
        raw_models = decrypted.get("models") if isinstance(decrypted.get("models"), dict) else {}
        models_map = {p: str(raw_models[p]).strip()[:120] for p in VALID_AI_PROVIDERS if raw_models.get(p)}
        return {
            "owner_sha": owner_sha,
            "provider": pref_provider,
            "model_ollama": model_ollama,
            "models": models_map,
            "provider_order": normalize_provider_order(decrypted.get("provider_order"), "" if pref_provider in ("auto", "ollama") else pref_provider),
            "keys": clean_keys,
        }

    def save_user_vault(self, user_id: str, vault: Dict[str, Any]) -> Dict[str, Any]:
        uid = str(user_id or "").strip()
        if not uid:
            raise ValueError("user_id is required")
        owner_sha = _hash_uid(uid)
        pref_provider = str(vault.get("provider") or "auto").strip().lower()
        if pref_provider not in VALID_SELECTABLE_PROVIDERS:
            pref_provider = "auto"
        model_ollama = str(vault.get("model_ollama") or DEFAULT_OLLAMA_MODEL).strip()[:120] or DEFAULT_OLLAMA_MODEL
        raw_models = vault.get("models") if isinstance(vault.get("models"), dict) else {}
        models_map = {p: str(raw_models[p]).strip()[:120] for p in VALID_AI_PROVIDERS if raw_models.get(p)}
        payload = {
            "owner_sha": owner_sha,
            "provider": pref_provider,
            "model_ollama": model_ollama,
            "models": models_map,
            "provider_order": normalize_provider_order(vault.get("provider_order"), "" if pref_provider in ("auto", "ollama") else pref_provider),
            "keys": {},
        }
        src_keys = vault.get("keys") or {}
        for p in VALID_AI_PROVIDERS:
            entry = src_keys.get(p)
            if isinstance(entry, dict) and isinstance(entry.get("api_key"), str) and entry["api_key"].strip():
                payload["keys"][p] = {
                    "api_key": entry["api_key"].strip(),
                    "model": (str(entry.get("model") or "").strip()[:80] or None),
                    "updated_at": int(entry.get("updated_at") or int(time.time())),
                }
        now_ts = int(time.time())
        enc = self._encrypt_payload(payload)
        fp = self._record_path(uid)
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "v": 1,
                    "alg": "aes-256-gcm",
                    "owner_sha": owner_sha,
                    "updated_at": now_ts,
                    "enc": enc,
                },
                f,
                separators=(",", ":"),
            )
        return payload

    def set_user_key(self, user_id: str, provider: str, raw_key: str, model: Optional[str] = None, primary: Optional[str] = None) -> Dict[str, Any]:
        p = str(provider or "").strip().lower()
        ok, cleaned = validate_api_key_input(p, raw_key)
        if not ok:
            raise ValueError(cleaned)
        vault = self.load_user_vault(user_id)
        prev = vault["keys"].get(p) or {}
        clean_model = str(model or "").strip()[:80] if model is not None else (prev.get("model") or None)
        vault["keys"][p] = {
            "api_key": cleaned,
            "model": clean_model or None,
            "updated_at": int(time.time()),
        }
        if primary:
            prim = str(primary).strip().lower()
            if prim in VALID_SELECTABLE_PROVIDERS:
                vault["provider"] = prim
                vault["provider_order"] = normalize_provider_order(vault.get("provider_order"), "" if prim in ("auto", "ollama") else prim)
        return self.save_user_vault(user_id, vault)

    def set_preferences(self, user_id: str, provider: Optional[str] = None, provider_order: Optional[List[str]] = None, model_ollama: Optional[str] = None, models: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        vault = self.load_user_vault(user_id)
        if provider is not None:
            pref = str(provider or "auto").strip().lower()
            if pref not in VALID_SELECTABLE_PROVIDERS:
                raise ValueError("Unsupported provider selection.")
            vault["provider"] = pref
            vault["provider_order"] = normalize_provider_order(provider_order or vault.get("provider_order"), "" if pref in ("auto", "ollama") else pref)
        elif provider_order is not None:
            vault["provider_order"] = normalize_provider_order(provider_order)
        if model_ollama is not None:
            clean_m = str(model_ollama or "").strip()[:120]
            if clean_m:
                vault["model_ollama"] = clean_m
        if isinstance(models, dict):
            cur_models = vault.setdefault("models", {})
            for p in VALID_AI_PROVIDERS:
                if p in models and str(models[p] or "").strip():
                    cur_models[p] = str(models[p]).strip()[:120]
        return self.save_user_vault(user_id, vault)

    def delete_user_key(self, user_id: str, provider: str) -> Tuple[bool, Dict[str, Any]]:
        p = str(provider or "").strip().lower()
        if p not in VALID_AI_PROVIDERS:
            raise ValueError("Unsupported provider. Choose gemini, groq, or openai.")
        vault = self.load_user_vault(user_id)
        existed = p in vault["keys"]
        vault["keys"].pop(p, None)
        saved = self.save_user_vault(user_id, vault)
        return existed, saved

    def delete_all_user_keys(self, user_id: str) -> Dict[str, Any]:
        fp = self._record_path(user_id)
        if os.path.exists(fp):
            os.remove(fp)
        return self._empty_vault(user_id)

    def get_safe_summary(self, user_id: str) -> Dict[str, Any]:
        vault = self.load_user_vault(user_id)
        api_keys_masked: Dict[str, str] = {}
        api_keys_status: Dict[str, bool] = {}
        providers: Dict[str, Any] = {}
        configured_count = 0
        for p in VALID_AI_PROVIDERS:
            entry = vault["keys"].get(p)
            configured = bool(entry and entry.get("api_key"))
            if configured:
                configured_count += 1
            masked = mask_api_key(entry["api_key"]) if configured else ""
            api_keys_masked[p] = masked
            api_keys_status[p] = configured
            providers[p] = {
                "configured": configured,
                "masked": masked,
                "enabled": True,
                "model": entry.get("model") if configured else None,
                "updated_at": entry.get("updated_at") if configured else None,
            }
        return {
            "encryption": "AES-256-GCM",
            "provider": vault.get("provider", "auto"),
            "model_ollama": vault.get("model_ollama", DEFAULT_OLLAMA_MODEL),
            "models": vault.get("models", {}),
            "provider_order": vault.get("provider_order", list(DEFAULT_PROVIDER_ORDER)),
            "configured_count": configured_count,
            "api_keys": api_keys_masked,
            "api_keys_status": api_keys_status,
            "providers": providers,
        }

    def get_runtime_key_config(self, user_id: str) -> Dict[str, Any]:
        """Internal-only decrypted runtime key map for a single authenticated user."""
        vault = self.load_user_vault(user_id)
        return {
            "provider": vault.get("provider", "auto"),
            "model_ollama": vault.get("model_ollama", DEFAULT_OLLAMA_MODEL),
            "models": vault.get("models", {}),
            "provider_order": vault.get("provider_order", list(DEFAULT_PROVIDER_ORDER)),
            "keys": {
                p: vault["keys"][p]["api_key"]
                for p in VALID_AI_PROVIDERS
                if p in vault["keys"] and vault["keys"][p].get("api_key")
            },
        }
