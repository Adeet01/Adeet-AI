/**
 * Netlify Serverless Function: Updates API
 * Endpoint: /api/updates/latest and /api/updates/history
 */

// In production, syncs with Supabase, PlanetScale, Turso, or Netlify Blobs
const PUBLISHED_RELEASES = [
  {
    id: 3,
    version: "2.0.1",
    title: "Adeet AI Windows Desktop Release v2.0.1",
    release_notes: "Verified Windows x64 release with API reliability & 404 model fixes, masked-key protection, canonical Creator identity & timezone-aware clock, low-latency streaming neural voice (auto-playback ON by default), and Creator-only release security.",
    is_mandatory: false,
    min_supported_version: "1.0.0",
    published_at: "2026-12-04T15:16:00Z",
    status: "published",
    files: [
      {
        platform: "windows",
        arch: "x64",
        filename: "Adeet-AI-Setup-v2.0.1.exe",
        file_size: 255022902,
        sha256_hash: "9e43812641e39a7290c1df9c2d879494f85bc2504fbf57ff240b5069c221db3f",
        download_url: "/api/releases/download/Adeet-AI-Setup-v2.0.1.exe"
      }
    ]
  },
  {
    id: 4,
    version: "2.0.2",
    title: "Adeet AI Android Production Release v2.0.2",
    release_notes: "Production-signed Android APK (versionCode 3, alias adeetai) with home screen 7-mode Change Mode switcher, updated Grok Abuse Mode & Grok Savage Mode custom Adeet AI personalities, ChatGPT-like UI, Markdown rendering, and neural voice playback.",
    is_mandatory: false,
    min_supported_version: "2.0.0",
    published_at: "2026-12-05T13:48:00Z",
    status: "published",
    files: [
      {
        platform: "android",
        arch: "universal",
        filename: "Adeet-AI-Android-v2.0.2.apk",
        file_size: 2914108,
        sha256_hash: "57cfe56b2c0f20433bb219344b9c3fcd90c04386502a8e778744ba6574f75dd0",
        download_url: "/api/releases/download/Adeet-AI-Android-v2.0.2.apk"
      }
    ]
  },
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

function compareSemver(v1, v2) {
  const p1 = (v1 || '0').replace(/^v/, '').split('.').map(n => parseInt(n, 10) || 0);
  const p2 = (v2 || '0').replace(/^v/, '').split('.').map(n => parseInt(n, 10) || 0);
  for (let i = 0; i < 3; i++) {
    const a = p1[i] || 0, b = p2[i] || 0;
    if (a > b) return 1;
    if (a < b) return -1;
  }
  return 0;
}

exports.handler = async (event) => {
  const params = event.queryStringParameters || {};
  const platform = (params.platform || 'windows').toLowerCase();
  const arch = (params.arch || 'x64').toLowerCase();
  const currentVersion = (params.version || '0.0.0').trim();

  // Find latest published release matching platform
  let matchingFile = null;
  let matchingRelease = null;

  for (const rel of PUBLISHED_RELEASES) {
    if (rel.status !== 'published') continue;
    const file = rel.files.find(f => f.platform === platform && (f.arch === arch || f.arch === 'universal'));
    if (file) {
      matchingFile = file;
      matchingRelease = rel;
      break;
    }
  }

  if (!matchingRelease || !matchingFile) {
    return {
      statusCode: 200,
      headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },
      body: JSON.stringify({
        available: false,
        platform: platform,
        arch: arch,
        message: "No published release found for this platform and architecture."
      })
    };
  }

  const isNewer = compareSemver(matchingRelease.version, currentVersion) > 0;

  return {
    statusCode: 200,
    headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" },
    body: JSON.stringify({
      available: isNewer,
      latest_version: matchingRelease.version,
      current_version: currentVersion,
      title: matchingRelease.title,
      release_notes: matchingRelease.release_notes,
      download_url: matchingFile.download_url,
      filename: matchingFile.filename,
      file_size: matchingFile.file_size,
      sha256: matchingFile.sha256_hash,
      mandatory: matchingRelease.is_mandatory,
      minimum_supported_version: matchingRelease.min_supported_version
    })
  };
};
