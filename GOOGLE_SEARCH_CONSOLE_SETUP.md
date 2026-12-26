# Google Search Console Setup & Indexing Guide — Adeet AI

**Property URL:** `https://adeet-ai-official.netlify.app/`  
**Founder & Creator:** Adeet Kumar  
**Sitemap URL:** `https://adeet-ai-official.netlify.app/sitemap.xml`  
**Robots URL:** `https://adeet-ai-official.netlify.app/robots.txt`  

---

## 1. Verify Website Ownership

1. Open Google Search Console (`https://search.google.com/search-console`).
2. Add a **URL prefix** property for `https://adeet-ai-official.netlify.app/`.
3. Choose **HTML file** or **HTML tag** verification using the existing verification token/file already configured for the property (`googled7debad294beca97.html` or Search Console's current verification tag if rotated).
4. Click **Verify** after the latest site build is deployed to Netlify.

## 2. Submit the XML Sitemap

1. In the Search Console sidebar, open **Indexing -> Sitemaps**.
2. Enter `sitemap.xml` under **Add a new sitemap** (full URL: `https://adeet-ai-official.netlify.app/sitemap.xml`).
3. Click **Submit** and confirm Status reports **Success** and discovers all 10 public URLs (`/`, `/about`, `/download`, `/features`, `/versions`, `/changelog`, `/requirements`, `/contact`, `/privacy`, `/terms`).

## 3. Request Indexing of Main Public Pages

Use the top **URL Inspection** bar on the deployed site and click **Request Indexing** (respecting Google Search Console's daily quota) for:
1. `https://adeet-ai-official.netlify.app/`
2. `https://adeet-ai-official.netlify.app/about`
3. `https://adeet-ai-official.netlify.app/download`
4. `https://adeet-ai-official.netlify.app/features`
5. `https://adeet-ai-official.netlify.app/versions`
6. `https://adeet-ai-official.netlify.app/changelog`
7. `https://adeet-ai-official.netlify.app/requirements`
8. `https://adeet-ai-official.netlify.app/contact`
9. `https://adeet-ai-official.netlify.app/privacy`
10. `https://adeet-ai-official.netlify.app/terms`

## 4. Monitor Indexing, Structured Data, and Errors

- Check **Indexing -> Pages** after 48–72 hours for 404s, redirect issues, or canonical mismatches.
- Verify **Enhancements / Rich Results** parses the JSON-LD `@graph` cleanly (`WebSite`, `Organization`, `SoftwareApplication`, `AboutPage`, `Person` for `Adeet Kumar`) with zero syntax warnings.
- Confirm `/api/`, `/.netlify/`, `/creator`, `/studio`, and `/*.md` remain excluded as intended via `robots.txt` and `X-Robots-Tag: noindex, nofollow` headers in `netlify.toml`.
- Search indexing and entity recognition depend on Google's own crawling and ranking algorithms; no external automated tool or markup guarantees indexing timing or a Google Knowledge Panel.
