/**
 * Netlify Serverless Function: Public Releases API
 * Endpoint: /api/releases
 */

const PUBLISHED_RELEASES = [
  {
    id: 2,
    version: "2.0.0",
    title: "Adeet AI Windows & Android Release",
    release_notes: "Windows x64 installer with independent AI virtual cursor, streaming neural TTS + offline SAPI WAV fallback, stoppable mic + Whisper STT, plus clean ChatGPT-style Android APK.",
    is_mandatory: false,
    min_supported_version: "1.0.0",
    published_at: "2026-12-04T12:25:00Z",
    status: "published",
    files: [
      {
        platform: "windows",
        arch: "x64",
        filename: "Adeet-AI-Setup-v2.0.0.exe",
        file_size: 255035417,
        sha256_hash: "1b94f426852cfc085b1241320ab6821a279c9320ad212a9281a16b21e005f68d",
        download_url: "/api/releases/download/Adeet-AI-Setup-v2.0.0.exe"
      },
      {
        platform: "android",
        arch: "universal",
        filename: "Adeet-AI-Android-v2.0.0.apk",
        file_size: 2889534,
        sha256_hash: "2f056f75644f3e07f08d908cd038300156ea57b57473e8cf543b225a4a43ec37",
        download_url: "/api/releases/download/Adeet-AI-Android-v2.0.0.apk"
      }
    ]
  },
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
        download_url: "/api/releases/download/Adeet-AI-v1.0.0-windows-x64.exe"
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
