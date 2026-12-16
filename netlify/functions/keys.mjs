/**
 * Netlify Serverless Function v2: Per-User Encrypted AI API Key Management (/api/keys)
 * Supports GET (masked status only), PUT/POST (save/replace per provider or preferences),
 * and DELETE (delete single provider or all keys for verified user).
 */

import { jsonResponse, preflightResponse, sanitizeErrorMessage, verifyWebCaller } from "../lib/chat_core.mjs";
import {
  VALID_PROVIDERS,
  deleteAllUserKeys,
  deleteUserProviderKey,
  getUserKeysStore,
  loadUserKeyVault,
  setUserProviderKey,
  toSafeKeySummary,
  updateUserKeyPreferences,
} from "../lib/user_keys.mjs";

function parseKeyRoute(urlStr) {
  const u = new URL(urlStr, "https://adeet-ai-official.netlify.app");
  let p = u.pathname
    .replace(/^\/\.netlify\/functions\/keys\/?/, "")
    .replace(/^\/api\/keys\/?/, "")
    .replace(/\/+$/, "");
  return p.toLowerCase();
}

function handleVaultError(err) {
  const status = Number(err && err.statusCode) || (err && err.code === "SERVER_VAULT_UNCONFIGURED" ? 503 : 500);
  return jsonResponse(status, {
    status: "error",
    code: (err && err.code) || "KEY_VAULT_ERROR",
    message: sanitizeErrorMessage((err && err.message) || "Failed to process AI key request."),
  });
}

export default async (req) => {
  if (req.method === "OPTIONS") return preflightResponse();

  const user = await verifyWebCaller(req);
  if (!user) {
    return jsonResponse(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });
  }

  const subPath = parseKeyRoute(req.url);
  const store = await getUserKeysStore();

  try {
    if (req.method === "GET") {
      const vault = await loadUserKeyVault(store, user.uid);
      return jsonResponse(200, {
        status: "success",
        user_id: user.uid,
        ...toSafeKeySummary(vault),
      });
    }

    if (req.method === "DELETE") {
      if (!subPath) {
        const cleared = await deleteAllUserKeys(store, user.uid);
        return jsonResponse(200, {
          status: "success",
          deleted_all: true,
          ...toSafeKeySummary(cleared),
        });
      }
      if (VALID_PROVIDERS.includes(subPath)) {
        const res = await deleteUserProviderKey(store, user.uid, subPath);
        return jsonResponse(200, {
          status: "success",
          provider: subPath,
          deleted: res.existed,
          ...toSafeKeySummary(res.vault),
        });
      }
      return jsonResponse(404, { status: "error", message: "Unknown provider target." });
    }

    if (req.method === "PUT" || req.method === "POST" || req.method === "PATCH") {
      let body = {};
      try {
        body = await req.json();
      } catch (_) {
        return jsonResponse(400, { status: "error", message: "Invalid JSON request body." });
      }

      const action = String(body.action || "").trim().toLowerCase();
      if (req.method === "POST" && (action === "delete" || action === "delete_all")) {
        const delTarget = VALID_PROVIDERS.includes(subPath)
          ? subPath
          : String(body.provider || "").trim().toLowerCase();
        if (action === "delete_all" && !delTarget) {
          const cleared = await deleteAllUserKeys(store, user.uid);
          return jsonResponse(200, {
            status: "success",
            deleted_all: true,
            ...toSafeKeySummary(cleared),
          });
        }
        if (VALID_PROVIDERS.includes(delTarget)) {
          const res = await deleteUserProviderKey(store, user.uid, delTarget);
          return jsonResponse(200, {
            status: "success",
            provider: delTarget,
            deleted: res.existed,
            ...toSafeKeySummary(res.vault),
          });
        }
        return jsonResponse(404, { status: "error", message: "Unknown provider target." });
      }

      if (subPath === "preferences") {
        const updated = await updateUserKeyPreferences(store, user.uid, {
          provider_order: body.provider_order,
          primary: body.primary || body.provider,
          disabled: body.disabled,
          models: body.models,
        });
        return jsonResponse(200, {
          status: "success",
          ...toSafeKeySummary(updated),
        });
      }

      const targetProvider = VALID_PROVIDERS.includes(subPath)
        ? subPath
        : String(body.provider || "").trim().toLowerCase();

      if (!targetProvider) {
        if (body.provider_order || body.primary || body.disabled || body.models) {
          const updated = await updateUserKeyPreferences(store, user.uid, {
            provider_order: body.provider_order,
            primary: body.primary,
            disabled: body.disabled,
            models: body.models,
          });
          return jsonResponse(200, {
            status: "success",
            ...toSafeKeySummary(updated),
          });
        }
        return jsonResponse(400, { status: "error", message: "Provider must be gemini, groq, or openai." });
      }

      const saved = await setUserProviderKey(store, user.uid, targetProvider, body.api_key, {
        model: body.model,
        enabled: typeof body.enabled === "boolean" ? body.enabled : undefined,
        provider_order: body.provider_order,
        primary: body.primary,
      });
      return jsonResponse(200, {
        status: "success",
        provider: targetProvider,
        ...toSafeKeySummary(saved),
      });
    }

    return jsonResponse(405, { status: "error", message: "Method not allowed." });
  } catch (e) {
    return handleVaultError(e);
  }
};
