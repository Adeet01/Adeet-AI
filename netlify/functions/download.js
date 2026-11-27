/**
 * Netlify Serverless Function: Download Router & Availability Guard
 * Endpoint: /api/releases/download/:filename
 *
 * Checks if the release asset exists on GitHub Releases:
 * - If available: issues HTTP 302 redirect directly to the GitHub download URL.
 * - If unavailable (e.g. pending upload): returns a clean, branded golden-themed
 *   status page (or JSON) explaining that the binary is being staged, rather than
 *   dumping visitors onto an unbranded GitHub 404 page.
 */

const GITHUB_REPO_OWNER = "Adeet01";
const GITHUB_REPO_NAME = "Adeet-Ai";
const RELEASE_TAG = "v1.0.0";
const EXPECTED_FILENAME = "Adeet-AI-v1.0.0-windows-x64.exe";
const EXPECTED_SHA256 = "240d1cb0d0abb037ac93afa33b773697154154b2c07b30ac0bd2693ba3479d1c";
const EXPECTED_SIZE = 23765642; // bytes (~22.66 MB)
const FETCH_TIMEOUT_MS = 3500;

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function validateRedirectLocation(locationStr, baseOrigin) {
  if (!locationStr) return false;
  let parsed;
  try {
    parsed = new URL(locationStr, baseOrigin);
  } catch {
    return false;
  }

  // 1. Must be secure HTTPS protocol
  if (parsed.protocol !== "https:") return false;

  // 2. Reject credentials in URL
  if (parsed.username || parsed.password) return false;

  // 3. Reject unexpected ports
  if (parsed.port && parsed.port !== "443") return false;

  // 4. Hostname and path validation against strict allowlist
  const host = parsed.hostname.toLowerCase();
  if (host === "github.com") {
    const expectedPath = `/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}/releases/download/${RELEASE_TAG}/${EXPECTED_FILENAME}`;
    return parsed.pathname === expectedPath;
  }

  if (host === "objects.githubusercontent.com") {
    const decodedPath = decodeURIComponent(parsed.pathname);
    const segments = decodedPath.split("/").filter(Boolean);
    const lastSegment = segments.pop() || "";
    // Strict exact asset name match on the terminating path segment
    return lastSegment === EXPECTED_FILENAME;
  }

  return false;
}

function isExpectedAsset200(res) {
  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  if (contentType.includes("text/html") || contentType.includes("application/json")) {
    return false;
  }
  const contentLength = res.headers.get("content-length");
  if (!contentLength) {
    // Missing Content-Length cannot prove expected binary existence
    return false;
  }
  const size = parseInt(contentLength, 10);
  return Number.isFinite(size) && size === EXPECTED_SIZE;
}

exports.handler = async (event) => {
  const path = event.path || "";
  const pathParts = path.split("/").filter(Boolean);
  const requestedFilename = pathParts.pop() || "";

  const acceptHeader = event.headers?.accept || event.headers?.Accept || "";
  const isJson = acceptHeader.includes("application/json") || (event.queryStringParameters && event.queryStringParameters.format === "json");

  // Strict filename validation: allow ONLY the exact expected installer filename
  if (requestedFilename !== EXPECTED_FILENAME) {
    if (isJson) {
      return {
        statusCode: 404,
        headers: {
          "Content-Type": "application/json",
          "Access-Control-Allow-Origin": "*"
        },
        body: JSON.stringify({
          status: "error",
          error: "FILE_NOT_FOUND",
          message: "The requested release asset does not exist."
        })
      };
    }
    return {
      statusCode: 404,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "public, max-age=60"
      },
      body: `<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>404 — Not Found</title></head>
<body style="font-family:system-ui,-apple-system,sans-serif;background:#0e1117;color:#e6edf3;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;">
  <div style="text-align:center;max-width:480px;padding:32px;">
    <h1 style="color:#d29922;font-size:24px;">404 — Asset Not Found</h1>
    <p style="color:#8b949e;line-height:1.6;">The requested release file is not recognized or is unavailable.</p>
    <a href="/download" style="color:#d29922;text-decoration:none;">Return to Download Page</a>
  </div>
</body>
</html>`
    };
  }

  const safeFilename = escapeHtml(EXPECTED_FILENAME);
  const safeTag = escapeHtml(RELEASE_TAG);
  const targetUrl = `https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}/releases/download/${safeTag}/${safeFilename}`;

  // Check if asset is available on GitHub Releases with bounded AbortController timeout
  let assetAvailable = false;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

  try {
    const headRes = await fetch(targetUrl, {
      method: "HEAD",
      redirect: "manual",
      signal: controller.signal
    });
    clearTimeout(timeoutId);

    if (headRes.status === 200) {
      assetAvailable = isExpectedAsset200(headRes);
    } else if (headRes.status === 302) {
      const location = headRes.headers.get("location") || "";
      assetAvailable = validateRedirectLocation(location, targetUrl);
    }
  } catch (err) {
    assetAvailable = false;
  } finally {
    clearTimeout(timeoutId);
  }

  if (assetAvailable) {
    return {
      statusCode: 302,
      headers: {
        Location: targetUrl,
        "Cache-Control": "public, max-age=300"
      }
    };
  }

  // If client requests JSON (e.g. programmatic updater or API client)
  if (isJson) {
    return {
      statusCode: 404,
      headers: {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": "*"
      },
      body: JSON.stringify({
        status: "pending",
        error: "RELEASE_ASSET_PENDING",
        message: `The release binary (${safeFilename}) is registered for GitHub Release ${safeTag} but not yet published.`,
        filename: safeFilename,
        version: "1.0.0",
        platform: "windows",
        arch: "x64",
        sha256: EXPECTED_SHA256,
        file_size: EXPECTED_SIZE,
        repository_url: `https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}`
      })
    };
  }

  // Browser navigation: return clean golden-themed status page
  const html = `<!DOCTYPE html>
<html lang="en" data-theme="gold">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Release Pending — Adeet AI</title>
<link rel="stylesheet" href="/css/style.css">
<style>
  body { min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px; }
  .status-box { max-width: 580px; width: 100%; text-align: center; padding: 40px 32px; }
  .info-table { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px; text-align: left; font-size: 13px; margin: 20px 0; }
  .info-table div { margin-bottom: 6px; color: var(--muted); }
  .info-table b { color: var(--text); }
  .hash-code { display: block; font: 11.5px var(--mono); background: var(--code); color: var(--code-text); padding: 8px 10px; border-radius: 6px; word-break: break-all; margin-top: 6px; }
</style>
</head>
<body>
  <div class="box panel status-box">
    <div style="font-size: 40px; margin-bottom: 12px;">📦</div>
    <span class="tag-badge draft" style="font-size: 12px; margin-bottom: 14px; display: inline-block;">RELEASE PENDING PUBLICATION</span>
    <h2 style="margin: 0 0 10px; font-size: 22px; font-weight: 700;">Windows Installer Staging</h2>
    <p style="color: var(--muted); font-size: 14px; line-height: 1.6; margin: 0 0 16px;">
      <b>${safeFilename}</b> is registered for release tag <b>${safeTag}</b>, but the binary asset has not yet been published to GitHub Releases.
    </p>

    <div class="info-table">
      <div><b>Target Platform:</b> Windows 10 / 11 (64-bit)</div>
      <div><b>Version:</b> 1.0.0 (Production Build)</div>
      <div><b>File Size:</b> 22.66 MB (23,765,642 bytes)</div>
      <div><b>Expected Cryptographic SHA-256:</b></div>
      <code class="hash-code">${EXPECTED_SHA256}</code>
    </div>

    <p style="color: var(--muted); font-size: 13px; margin: 0 0 24px;">
      The release asset will be directly downloadable here once published by the Creator.
    </p>

    <div style="display: flex; gap: 12px; justify-content: center; flex-wrap: wrap;">
      <a href="https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}" target="_blank" rel="noopener" class="pill" style="padding: 10px 18px; text-decoration: none;">GitHub Repository</a>
      <a href="/download" class="go" style="padding: 10px 22px; text-decoration: none;">Return to Download Page</a>
    </div>
  </div>
</body>
</html>`;

  return {
    statusCode: 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=60"
    },
    body: html
  };
};
