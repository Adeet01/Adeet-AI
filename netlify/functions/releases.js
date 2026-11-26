/**
 * Netlify Serverless Function: Public Releases API
 * Endpoint: /api/releases
 */

const PUBLISHED_RELEASES = [
  {
    id: 1,
    version: "1.0.0",
    title: "Adeet AI Initial Release",
    release_notes: "Official production release with Faster-Whisper neural STT, AI sandbox, Roblox Studio integration, and persistent memory.",
    is_mandatory: false,
    min_supported_version: "1.0.0",
    published_at: "2026-11-26T18:00:00Z",
    status: "published",
    files: [
      {
        platform: "windows",
        arch: "x64",
        filename: "Adeet-AI-v1.0.0-windows-x64.exe",
        file_size: 23765642,
        sha256_hash: "240d1cb0d0abb037ac93afa33b773697154154b2c07b30ac0bd2693ba3479d1c",
        download_url: "https://github.com/Adeet01/Adeet-Ai/releases/download/v1.0.0/Adeet-AI-v1.0.0-windows-x64.exe"
      }
    ]
  }
];

exports.handler = async (event) => {
  const platform = event.queryStringParameters && event.queryStringParameters.platform;
  let filtered = PUBLISHED_RELEASES;

  if (platform) {
    filtered = PUBLISHED_RELEASES.filter(r => r.files.some(f => f.platform === platform.toLowerCase()));
  }

  return {
    statusCode: 200,
    headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },
    body: JSON.stringify({
      status: "success",
      count: filtered.length,
      releases: filtered
    })
  };
};
