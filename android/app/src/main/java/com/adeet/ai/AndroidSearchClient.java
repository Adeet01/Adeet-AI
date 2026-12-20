package com.adeet.ai;

import android.net.Uri;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;
import org.xmlpull.v1.XmlPullParser;
import org.xmlpull.v1.XmlPullParserFactory;
import java.io.StringReader;

/**
 * Pure Android HTTPS multi-source live search client.
 * Queries Google News RSS, Wikipedia API, and DuckDuckGo HTML/Instant API
 * returning structured JSON results with dates and clickable URLs.
 */
public class AndroidSearchClient {

    public static String searchLiveJson(String query, int maxResults) {
        JSONObject wrapper = new JSONObject();
        JSONArray results = new JSONArray();
        List<JSONObject> hits = new ArrayList<>();
        Set<String> seenUrls = new HashSet<>();
        String err = "";

        String clean = query != null ? query.trim() : "";
        if (clean.isEmpty()) {
            try {
                wrapper.put("ok", false);
                wrapper.put("results", results);
                wrapper.put("error", "Empty search query");
            } catch (Exception ignored) {}
            return wrapper.toString();
        }

        try {
            searchDuckDuckGoHtml(clean, maxResults, hits, seenUrls);
        } catch (Exception e) {
            err = e.getMessage();
        }

        if (hits.size() < maxResults) {
            try {
                searchGoogleNewsRss(clean, Math.max(3, maxResults - hits.size()), hits, seenUrls);
            } catch (Exception e) {
                if (err.isEmpty()) err = e.getMessage();
            }
        }

        if (hits.size() < maxResults) {
            try {
                searchWikipedia(clean, 2, hits, seenUrls);
            } catch (Exception e) {
                if (err.isEmpty()) err = e.getMessage();
            }
        }

        for (int i = 0; i < Math.min(maxResults, hits.size()); i++) {
            results.put(hits.get(i));
        }

        try {
            wrapper.put("ok", results.length() > 0);
            wrapper.put("query", clean);
            wrapper.put("results", results);
            if (!err.isEmpty() && results.length() == 0) wrapper.put("error", err);
        } catch (Exception ignored) {}
        return wrapper.toString();
    }

    private static String fetchHttpString(String urlStr) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        conn.setConnectTimeout(6000);
        conn.setReadTimeout(7000);
        conn.setRequestMethod("GET");
        conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 15) AdeetAI/2.0");
        int code = conn.getResponseCode();
        if (code < 200 || code >= 300) {
            throw new RuntimeException("HTTP " + code);
        }
        BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = br.readLine()) != null) {
            sb.append(line).append('\n');
            if (sb.length() > 260000) break;
        }
        br.close();
        conn.disconnect();
        return sb.toString();
    }

    private static void searchGoogleNewsRss(String query, int max, List<JSONObject> out, Set<String> seen) throws Exception {
        String url = "https://news.google.com/rss/search?q=" + Uri.encode(query) + "&hl=en-IN&gl=IN&ceid=IN:en";
        String xml = fetchHttpString(url);
        XmlPullParserFactory factory = XmlPullParserFactory.newInstance();
        XmlPullParser xpp = factory.newPullParser();
        xpp.setInput(new StringReader(xml));

        boolean insideItem = false;
        String title = "", link = "", pubDate = "", desc = "", source = "Google News";
        int added = 0;

        int eventType = xpp.getEventType();
        while (eventType != XmlPullParser.END_DOCUMENT && added < max) {
            if (eventType == XmlPullParser.START_TAG) {
                String tag = xpp.getName();
                if ("item".equalsIgnoreCase(tag)) {
                    insideItem = true;
                    title = ""; link = ""; pubDate = ""; desc = ""; source = "Google News";
                } else if (insideItem) {
                    if ("title".equalsIgnoreCase(tag)) title = safeNextText(xpp);
                    else if ("link".equalsIgnoreCase(tag)) link = safeNextText(xpp);
                    else if ("pubDate".equalsIgnoreCase(tag)) pubDate = safeNextText(xpp);
                    else if ("description".equalsIgnoreCase(tag)) desc = stripHtmlTags(safeNextText(xpp));
                    else if ("source".equalsIgnoreCase(tag)) source = safeNextText(xpp);
                }
            } else if (eventType == XmlPullParser.END_TAG && "item".equalsIgnoreCase(xpp.getName()) && insideItem) {
                insideItem = false;
                if (!title.isEmpty() && !link.isEmpty() && !seen.contains(link)) {
                    seen.add(link);
                    JSONObject item = new JSONObject();
                    item.put("title", title.trim());
                    item.put("url", link.trim());
                    item.put("snippet", desc.isEmpty() ? title.trim() : desc.trim());
                    item.put("published_at", pubDate.trim());
                    item.put("source", source.isEmpty() ? "News" : source.trim());
                    out.add(item);
                    added++;
                }
            }
            eventType = xpp.next();
        }
    }

    private static void searchWikipedia(String query, int max, List<JSONObject> out, Set<String> seen) throws Exception {
        String url = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" +
                Uri.encode(query) + "&utf8=&format=json&srlimit=" + max;
        String raw = fetchHttpString(url);
        JSONObject obj = new JSONObject(raw);
        JSONArray arr = obj.optJSONObject("query") != null ? obj.optJSONObject("query").optJSONArray("search") : null;
        if (arr == null) return;
        for (int i = 0; i < arr.length(); i++) {
            JSONObject s = arr.getJSONObject(i);
            String title = s.optString("title", "").trim();
            String pageUrl = "https://en.wikipedia.org/wiki/" + Uri.encode(title.replace(" ", "_"));
            if (!title.isEmpty() && !seen.contains(pageUrl)) {
                seen.add(pageUrl);
                JSONObject item = new JSONObject();
                item.put("title", title);
                item.put("url", pageUrl);
                item.put("snippet", stripHtmlTags(s.optString("snippet", "")));
                item.put("published_at", s.optString("timestamp", ""));
                item.put("source", "Wikipedia");
                out.add(item);
            }
        }
    }

    private static void searchDuckDuckGoHtml(String query, int max, List<JSONObject> out, Set<String> seen) throws Exception {
        String url = "https://html.duckduckgo.com/html/?q=" + Uri.encode(query);
        String html = fetchHttpString(url);
        Pattern p = Pattern.compile("<a[^>]+class=\"result__a\"[^>]+href=\"([^\"]+)\"[^>]*>([\\s\\S]*?)</a>[\\s\\S]*?(?:class=\"result__snippet\"[^>]*>([\\s\\S]*?)</)?", Pattern.CASE_INSENSITIVE);
        Matcher m = p.matcher(html);
        int count = 0;
        while (m.find() && count < max) {
            String rawHref = m.group(1);
            String cleanHref = decodeDdgHref(rawHref);
            String title = stripHtmlTags(m.group(2));
            String snippet = m.group(3) != null ? stripHtmlTags(m.group(3)) : title;
            if (!cleanHref.isEmpty() && cleanHref.startsWith("http") && !seen.contains(cleanHref)) {
                seen.add(cleanHref);
                JSONObject item = new JSONObject();
                item.put("title", title);
                item.put("url", cleanHref);
                item.put("snippet", snippet);
                item.put("published_at", "");
                item.put("source", "Web");
                out.add(item);
                count++;
            }
        }
    }

    private static String decodeDdgHref(String rawHref) {
        if (rawHref == null) return "";
        if (rawHref.contains("uddg=")) {
            int idx = rawHref.indexOf("uddg=");
            String sub = rawHref.substring(idx + 5);
            int amp = sub.indexOf('&');
            if (amp > 0) sub = sub.substring(0, amp);
            return Uri.decode(sub);
        }
        return rawHref.startsWith("//") ? "https:" + rawHref : rawHref;
    }

    private static String safeNextText(XmlPullParser xpp) {
        try { return xpp.nextText(); } catch (Exception e) { return ""; }
    }

    private static String stripHtmlTags(String raw) {
        if (raw == null) return "";
        return raw.replaceAll("<[^>]+>", " ")
                .replace("&amp;", "&")
                .replace("&quot;", "\"")
                .replace("&#39;", "'")
                .replace("&lt;", "<")
                .replace("&gt;", ">")
                .replace("&nbsp;", " ")
                .replaceAll("\\s+", " ")
                .trim();
    }
}
