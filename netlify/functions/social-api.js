/**
 * Netlify Serverless Function: Official Gmail, YouTube, Instagram, Reddit & Stateless Browse APIs
 * Uses per-user encrypted OAuth tokens from Netlify Blobs via oauth_common.js.
 */

const net = require("net");
const dns = require("dns").promises;
const {
  getStoreAdapter,
  getValidAccessToken,
  jsonResp,
  listUserAccounts,
  preflightResp,
  verifyCaller,
} = require("../lib/oauth_common");

function parseApiPath(event) {
  const raw = String((event && (event.rawUrl || event.path)) || "");
  let pathname = raw;
  try {
    if (raw.startsWith("http")) pathname = new URL(raw).pathname;
  } catch (_) {}
  pathname = pathname.replace(/^\/\.netlify\/functions\/social-api/, "");
  return "/" + pathname.replace(/^\/+|\/+$/g, "");
}

async function pickAccountToken(store, uid, platform, accountId = null) {
  let targetId = accountId;
  if (!targetId) {
    const list = await listUserAccounts(store, uid, platform);
    if (!list.length) return { error: `No connected ${platform} account found. Connect it in Social OAuth first.` };
    targetId = list[0].id;
  }
  const tok = await getValidAccessToken(store, uid, targetId);
  if (tok.error) return { error: tok.error };
  if (tok.account.platform !== platform) return { error: `Account does not belong to ${platform}.` };
  return tok;
}

function encodeRawEmail({ fromEmail, to, subject, body, cc = "", bcc = "" }) {
  const lines = [
    `From: ${fromEmail || "me"}`,
    `To: ${to}`,
    ...(cc ? [`Cc: ${cc}`] : []),
    ...(bcc ? [`Bcc: ${bcc}`] : []),
    `Subject: ${subject}`,
    "MIME-Version: 1.0",
    "Content-Type: text/plain; charset=UTF-8",
    "",
    body || "",
  ];
  return Buffer.from(lines.join("\r\n"), "utf8").toString("base64url");
}

function isPrivateIp(ip) {
  if (net.isIPv4(ip)) {
    const p = ip.split(".").map(Number);
    if (p[0] === 10 || p[0] === 127 || p[0] === 0) return true;
    if (p[0] === 169 && p[1] === 254) return true;
    if (p[0] === 172 && p[1] >= 16 && p[1] <= 31) return true;
    if (p[0] === 192 && p[1] === 168) return true;
    return false;
  }
  const low = ip.toLowerCase();
  return low === "::1" || low.startsWith("fc") || low.startsWith("fd") || low.startsWith("fe80");
}

async function handleStatelessBrowse(body) {
  const targetUrl = String(body.url || "").trim();
  const query = String(body.query || "").trim();
  if (targetUrl) {
    let parsed;
    try { parsed = new URL(targetUrl); } catch (_) { return { status: "error", message: "Invalid URL." }; }
    if (!["http:", "https:"].includes(parsed.protocol)) return { status: "error", message: "Only HTTP/HTTPS URLs are permitted." };
    try {
      const addrs = await dns.lookup(parsed.hostname, { all: true });
      if (addrs.some((a) => isPrivateIp(a.address))) {
        return { status: "error", message: "Blocked internal or private network destination." };
      }
    } catch (_) {
      return { status: "error", message: `DNS resolution failed for ${parsed.hostname}` };
    }
    const r = await fetch(targetUrl, { headers: { "User-Agent": "AdeetAI-Cloud/2.0" } });
    const text = await r.text();
    const titleMatch = text.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
    const clean = text.replace(/<script[\s\S]*?<\/script>/gi, " ").replace(/<style[\s\S]*?<\/style>/gi, " ").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    return {
      status: "success",
      summary: clean.slice(0, 1400),
      sources: [{ title: titleMatch ? titleMatch[1].trim() : targetUrl, url: targetUrl, freshness: "live", published_at: new Date().toISOString() }],
    };
  }
  if (!query) return { status: "error", message: "Provide a search query or public URL." };

  const sources = [];
  try {
    const ddg = await fetch(`https://api.duckduckgo.com/?q=${encodeURIComponent(query)}&format=json&no_html=1&skip_disambig=1`);
    if (ddg.ok) {
      const d = await ddg.json();
      if (d.AbstractText) {
        sources.push({ title: d.Heading || query, url: d.AbstractURL || `https://duckduckgo.com/?q=${encodeURIComponent(query)}`, snippet: d.AbstractText, freshness: "live", published_at: "" });
      }
    }
  } catch (_) {}
  try {
    const wiki = await fetch(`https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(query)}`);
    if (wiki.ok) {
      const w = await wiki.json();
      if (w.extract) {
        sources.push({ title: w.title || query, url: (w.content_urls && w.content_urls.desktop && w.content_urls.desktop.page) || "", snippet: w.extract, freshness: "reference", published_at: "" });
      }
    }
  } catch (_) {}

  if (!sources.length) {
    return { status: "error", message: "No live serverless search sources matched. Retry with a specific topic or direct https:// URL.", sources: [] };
  }
  return {
    status: "success",
    summary: sources.map((s) => `${s.title}: ${s.snippet}`).join("\n\n").slice(0, 2000),
    sources,
  };
}

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") return preflightResp();
  const route = parseApiPath(event);
  const method = (event.httpMethod || "GET").toUpperCase();
  const qs = event.queryStringParameters || {};
  let body = {};
  try { body = JSON.parse(event.body || "{}"); } catch (_) {}

  const user = await verifyCaller(event);
  if (!user) {
    return jsonResp(401, { status: "error", code: "AUTH_REQUIRED", message: "Authentication required." });
  }

  const store = await getStoreAdapter(event);

  try {
    // ── Live Stateless Browse ──
    if (route === "/api/browse/live" && (method === "POST" || method === "GET")) {
      const res = await handleStatelessBrowse(method === "GET" ? qs : body);
      return jsonResp(res.status === "success" ? 200 : 400, res);
    }

    // ── Gmail REST API ──
    if (route === "/api/gmail/messages" && method === "GET") {
      const tok = await pickAccountToken(store, user.uid, "gmail", qs.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      const maxRes = Math.min(parseInt(qs.max || "10", 10) || 10, 20);
      const q = qs.q ? `&q=${encodeURIComponent(qs.q)}` : "";
      const listR = await fetch(`https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=${maxRes}${q}`, {
        headers: { Authorization: `Bearer ${tok.accessToken}` },
      });
      const listJ = await listR.json().catch(() => ({}));
      if (!listR.ok) return jsonResp(listR.status, { status: "error", message: (listJ.error && listJ.error.message) || "Gmail API list failed." });
      const ids = (listJ.messages || []).slice(0, 10);
      const messages = [];
      for (const item of ids) {
        const mr = await fetch(`https://gmail.googleapis.com/gmail/v1/users/me/messages/${item.id}?format=metadata&metadataHeaders=Subject&metadataHeaders=From&metadataHeaders=Date`, {
          headers: { Authorization: `Bearer ${tok.accessToken}` },
        });
        if (!mr.ok) continue;
        const md = await mr.json();
        const hdrs = (md.payload && md.payload.headers) || [];
        const getH = (n) => ((hdrs.find((h) => h.name.toLowerCase() === n.toLowerCase()) || {}).value || "");
        messages.push({ id: md.id, subject: getH("Subject") || "(No Subject)", from: getH("From"), date: getH("Date"), snippet: md.snippet || "" });
      }
      return jsonResp(200, { status: "success", account: tok.account.account_label, messages });
    }

    if (route === "/api/gmail/drafts" && method === "POST") {
      const tok = await pickAccountToken(store, user.uid, "gmail", body.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      const raw = encodeRawEmail({ fromEmail: tok.account.account_label, to: body.to || "", subject: body.subject || "", body: body.body || "", cc: body.cc || "" });
      const dr = await fetch("https://gmail.googleapis.com/gmail/v1/users/me/drafts", {
        method: "POST",
        headers: { Authorization: `Bearer ${tok.accessToken}`, "Content-Type": "application/json" },
        body: JSON.stringify({ message: { raw } }),
      });
      const dj = await dr.json().catch(() => ({}));
      if (!dr.ok) return jsonResp(dr.status, { status: "error", message: (dj.error && dj.error.message) || "Draft creation failed." });
      return jsonResp(200, { status: "success", draft_id: dj.id, message: "Gmail draft saved." });
    }

    if (route === "/api/gmail/send" && method === "POST") {
      const tok = await pickAccountToken(store, user.uid, "gmail", body.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      if (!body.confirmed) {
        return jsonResp(202, {
          status: "confirmation_required",
          requires_confirmation: true,
          preview: { from_account: tok.account.account_label, to: body.to || "", subject: body.subject || "", body_preview: String(body.body || "").slice(0, 300) },
          message: "Explicit confirmation required before sending Gmail message.",
        });
      }
      const raw = encodeRawEmail({ fromEmail: tok.account.account_label, to: body.to || "", subject: body.subject || "", body: body.body || "", cc: body.cc || "", bcc: body.bcc || "" });
      const sr = await fetch("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {
        method: "POST",
        headers: { Authorization: `Bearer ${tok.accessToken}`, "Content-Type": "application/json" },
        body: JSON.stringify({ raw }),
      });
      const sj = await sr.json().catch(() => ({}));
      if (!sr.ok) return jsonResp(sr.status, { status: "error", message: (sj.error && sj.error.message) || "Gmail send failed." });
      return jsonResp(200, { status: "success", id: sj.id, message: "Email sent cleanly via Gmail API." });
    }

    // ── YouTube Data API v3 ──
    if (route === "/api/youtube/channel" && method === "GET") {
      const tok = await pickAccountToken(store, user.uid, "youtube", qs.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      const yr = await fetch("https://www.googleapis.com/youtube/v3/channels?part=snippet,statistics&mine=true", {
        headers: { Authorization: `Bearer ${tok.accessToken}` },
      });
      const yj = await yr.json().catch(() => ({}));
      if (!yr.ok) return jsonResp(yr.status, { status: "error", message: (yj.error && yj.error.message) || "YouTube channel fetch failed." });
      return jsonResp(200, { status: "success", channels: yj.items || [], account: tok.account.account_label });
    }

    if (route === "/api/youtube/search" && method === "GET") {
      const tok = await pickAccountToken(store, user.uid, "youtube", qs.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      const q = String(qs.q || "").trim();
      if (!q) return jsonResp(400, { status: "error", message: "Missing search query q." });
      const yr = await fetch(`https://www.googleapis.com/youtube/v3/search?part=snippet&type=video&maxResults=10&q=${encodeURIComponent(q)}`, {
        headers: { Authorization: `Bearer ${tok.accessToken}` },
      });
      const yj = await yr.json().catch(() => ({}));
      if (!yr.ok) return jsonResp(yr.status, { status: "error", message: (yj.error && yj.error.message) || "YouTube search failed." });
      return jsonResp(200, { status: "success", items: yj.items || [] });
    }

    // ── Instagram Graph API ──
    if (route === "/api/instagram/profile" && method === "GET") {
      const tok = await pickAccountToken(store, user.uid, "instagram", qs.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      return jsonResp(200, { status: "success", account: tok.account });
    }

    // ── Reddit OAuth API ──
    if (route === "/api/reddit/search" && method === "GET") {
      const tok = await pickAccountToken(store, user.uid, "reddit", qs.account_id);
      if (tok.error) return jsonResp(400, { status: "error", message: tok.error });
      const q = String(qs.q || "technology").trim();
      const rr = await fetch(`https://oauth.reddit.com/search?q=${encodeURIComponent(q)}&limit=10`, {
        headers: { Authorization: `Bearer ${tok.accessToken}`, "User-Agent": "AdeetAI-Assistant/2.1" },
      });
      const rj = await rr.json().catch(() => ({}));
      if (!rr.ok) return jsonResp(rr.status, { status: "error", message: rj.message || "Reddit search failed." });
      return jsonResp(200, { status: "success", posts: ((rj.data && rj.data.children) || []).map((c) => c.data) });
    }

    // ── Publishing Drafts (Serverless Store Fallback) ──
    if (route === "/api/publishing/drafts") {
      const dk = `pub_drafts:${user.uid}`;
      const cur = (await store.get(dk, { type: "json" })) || { drafts: [] };
      if (method === "GET") {
        return jsonResp(200, { status: "success", drafts: cur.drafts || [] });
      }
      if (method === "POST") {
        const draft = {
          id: `dr_${Date.now()}`,
          title: String(body.title || "").slice(0, 200),
          caption: String(body.caption || "").slice(0, 4000),
          subreddit: String(body.subreddit || "").slice(0, 60),
          tags: body.tags || [],
          created_at: new Date().toISOString(),
        };
        cur.drafts = [draft, ...(cur.drafts || [])].slice(0, 30);
        await store.setJSON(dk, cur);
        return jsonResp(200, { status: "success", draft });
      }
    }

    return jsonResp(404, { status: "error", message: `Unsupported route on Netlify Social API: ${route}` });
  } catch (e) {
    return jsonResp(500, { status: "error", message: e.message || "Serverless API error." });
  }
};
