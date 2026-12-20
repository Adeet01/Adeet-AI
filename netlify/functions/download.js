/**
 * Netlify Serverless Function: Download Router & Availability Guard
 * Endpoint: /api/releases/download/:filename
 */

const GITHUB_REPO_OWNER = "Adeet01";
const GITHUB_REPO_NAME = "Adeet-AI";
const FETCH_TIMEOUT_MS = 5000;

const ASSETS = {
  "Adeet-AI-Setup-v2.1.2.exe": {
    tag: "v2.1.2",
    version: "2.1.2",
    platform: "windows",
    arch: "x64",
    sha256: "6a658a23ca603f62c11ec3b6f4dd7f462286466550e3b7c7a40e81504b31fe03",
    size: 285881631
  },
  "Adeet-AI-Portable-v2.1.2-win64.zip": {
    tag: "v2.1.2",
    version: "2.1.2",
    platform: "windows",
    arch: "x64",
    sha256: "65dbec0d3ec56522853fe1f06f932db6509cb0237eaedbbb94a8996aa6fb7370",
    size: 419988065
  },
  "Adeet-AI-Android-v2.0.31.apk": {
    tag: "v2.0.31",
    version: "2.0.31",
    platform: "android",
    arch: "universal",
    sha256: "ff9dfcab9915ce743f97680ab813a5dc44ab2f66822644ea6898021661b4258b",
    size: 3792608
  },
  "Adeet-AI-Android-v2.0.2.apk": {
    tag: "v2.0.2-android",
    version: "2.0.2",
    platform: "android",
    arch: "universal",
    sha256: "57cfe56b2c0f20433bb219344b9c3fcd90c04386502a8e778744ba6574f75dd0",
    size: 2914108
  },
  "Adeet-AI-Setup-v2.0.1.exe": {
    tag: "v2.0.1",
    version: "2.0.1",
    platform: "windows",
    arch: "x64",
    sha256: "9e43812641e39a7290c1df9c2d879494f85bc2504fbf57ff240b5069c221db3f",
    size: 255022902
  },
  "Adeet-AI-Setup-v2.0.0.exe": {
    tag: "v2.0.0",
    version: "2.0.0",
    platform: "windows",
    arch: "x64",
    sha256: "1b94f426852cfc085b1241320ab6821a279c9320ad212a9281a16b21e005f68d",
    size: 255035417
  },
  "Adeet-AI-Android-v2.0.0.apk": {
    tag: "v2.0.0",
    version: "2.0.0",
    platform: "android",
    arch: "universal",
    sha256: "2f056f75644f3e07f08d908cd038300156ea57b57473e8cf543b225a4a43ec37",
    size: 2889534
  },
  "Adeet-AI-v1.0.0-windows-x64.exe": {
    tag: "v1.0.0",
    version: "1.0.0",
    platform: "windows",
    arch: "x64",
    sha256: "240d1cb0d0abb037ac93afa33b773697154154b2c07b30ac0bd2693ba3479d1c",
    size: 23765642
  }
};

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function validateRedirectLocation(locationStr, baseOrigin, assetInfo, expectedFilename) {
  if (!locationStr) return false;
  let parsed;
  try {
    parsed = new URL(locationStr, baseOrigin);
  } catch {
    return false;
  }
  if (parsed.protocol !== "https:" || parsed.username || parsed.password) return false;
  if (parsed.port && parsed.port !== "443") return false;

  const host = parsed.hostname.toLowerCase();
  if (host === "github.com") {
    return parsed.pathname === `/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}/releases/download/${assetInfo.tag}/${expectedFilename}`;
  }
  if (host === "objects.githubusercontent.com") {
    const lastSegment = decodeURIComponent(parsed.pathname).split("/").filter(Boolean).pop() || "";
    return lastSegment === expectedFilename;
  }
  if (host === "release-assets.githubusercontent.com" || host.endsWith(".githubusercontent.com")) {
    const disp = decodeURIComponent(
      parsed.searchParams.get("response-content-disposition") || parsed.searchParams.get("rscd") || ""
    );
    return disp.includes(`filename=${expectedFilename}`) || parsed.pathname.includes("/github-production-release-asset/");
  }
  return false;
}

function isExpectedAsset200(res, expectedSize) {
  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  if (contentType.includes("text/html") || contentType.includes("application/json")) return false;
  const contentLength = res.headers.get("content-length");
  if (!contentLength) return false;
  const size = parseInt(contentLength, 10);
  return Number.isFinite(size) && size === expectedSize;
}

exports.handler = async (event) => {
  const path = event.path || "";
  const requestedFilename = path.split("/").filter(Boolean).pop() || "";
  const asset = ASSETS[requestedFilename];
  const acceptHeader = event.headers?.accept || event.headers?.Accept || "";
  const isJson = acceptHeader.includes("application/json") || (event.queryStringParameters && event.queryStringParameters.format === "json");

  if (!asset) {
    if (isJson) {
      return {
        statusCode: 404,
        headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },
        body: JSON.stringify({ status: "error", error: "FILE_NOT_FOUND", message: "Release asset not found." })
      };
    }
    return { statusCode: 404, headers: { "Content-Type": "text/plain" }, body: "Release asset not found." };
  }

  const safeFilename = escapeHtml(requestedFilename);
  const safeTag = escapeHtml(asset.tag);
  const targetUrl = `https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}/releases/download/${safeTag}/${safeFilename}`;

  let assetAvailable = false;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

  try {
    const headRes = await fetch(targetUrl, { method: "HEAD", redirect: "manual", signal: controller.signal });
    clearTimeout(timeoutId);
    if (headRes.status === 200) {
      assetAvailable = isExpectedAsset200(headRes, asset.size);
    } else if (headRes.status === 302) {
      assetAvailable = validateRedirectLocation(headRes.headers.get("location") || "", targetUrl, asset, requestedFilename);
    }
  } catch {
    assetAvailable = false;
  } finally {
    clearTimeout(timeoutId);
  }

  if (assetAvailable) {
    const releasePageUrl = `https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}/releases/tag/${safeTag}`;
    if (isJson) {
      return {
        statusCode: 200,
        headers: {
          "Content-Type": "application/json",
          "Access-Control-Allow-Origin": "*",
          "Cache-Control": "no-store"
        },
        body: JSON.stringify({
          status: "ready",
          filename: safeFilename,
          version: asset.version,
          platform: asset.platform,
          arch: asset.arch,
          sha256: asset.sha256,
          file_size: asset.size,
          download_url: targetUrl,
          release_url: releasePageUrl
        })
      };
    }
    return {
      statusCode: 302,
      headers: { Location: targetUrl, "Cache-Control": "public, max-age=60" }
    };
  }

  if (isJson) {
    return {
      statusCode: 404,
      headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },
      body: JSON.stringify({
        status: "pending",
        error: "RELEASE_ASSET_PENDING",
        filename: safeFilename,
        version: asset.version,
        platform: asset.platform,
        arch: asset.arch,
        sha256: asset.sha256,
        file_size: asset.size,
        repository_url: `https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}`
      })
    };
  }

  return {
    statusCode: 302,
    headers: { Location: `https://github.com/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}/releases/tag/${safeTag}` }
  };
};
