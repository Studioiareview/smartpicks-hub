import os
import json
import re
import html
from datetime import datetime, timezone
from google import genai
import requests

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
INDEXNOW_KEY = os.environ.get("INDEXNOW_KEY", "")

with open("config.json", "r", encoding="utf-8") as f:
    CONFIG = json.load(f)

SITE_NAME = CONFIG["site_name"]
SITE_URL = CONFIG["site_url"].rstrip("/")
CATEGORIES = CONFIG["categories"]
OFFERS = {item["id"]: item for item in CONFIG["offers"]}


def slugify(text):
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text.strip("-")


def pop_next_topic():
    if not os.path.exists("topics.txt"):
        return None, None
    with open("topics.txt", "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip() and "|" in line]
    if not lines:
        return None, None

    first = lines[0]
    remaining = lines[1:]
    with open("topics.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(remaining) + ("\n" if remaining else ""))

    offer_id, title = [part.strip() for part in first.split("|", 1)]
    return offer_id, title


def generate_article_html(offer, title):
    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = f"""
You are a senior product reviewer writing for a trusted US consumer review publication ({SITE_NAME}).
Write a comprehensive, honest, high-converting review/buying guide article in clean HTML body fragments (use <h2>, <h3>, <p>, <ul>, <li>, <table>, <strong> — NO <html>, <head>, or <body> tags).

Article Title: {title}
Featured Product: {offer['name']}
Category: {CATEGORIES.get(offer['category'], offer['category'])}
Price/Model: {offer['price_label']}
Core Value Proposition: {offer['summary']}

Requirements:
1. Tone: Objective, practical, American English, helpful, zero hype or fake claims.
2. Start with a sharp 2-paragraph introduction addressing the reader's exact problem and why they are researching this solution.
3. Include a structured "Quick Verdict" section, a "Key Features & What You Actually Get" section, a realistic "Pros & Cons" comparison list, and a "Who Should Buy This (And Who Should Skip It)" section.
4. Include 3 natural FAQ questions at the end.
5. Do NOT insert raw URLs; the template automatically places the official CTA boxes.
6. Length: ~900 to 1,100 words.
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    content = response.text.strip()
    content = re.sub(r"^```html\s*", "", content)
    content = re.sub(r"\s*```$", "", content)
    return content


def build_article_page(title, slug, date_iso, date_human, offer, body_html):
    cat_slug = offer["category"]
    cat_name = CATEGORIES.get(cat_slug, "Reviews")

    cta_box = f"""
    <div class="cta-card">
      <div class="cta-badge">{html.escape(offer.get('badge', 'Top Pick'))}</div>
      <h3>{html.escape(offer['name'])}</h3>
      <p>{html.escape(offer['summary'])}</p>
      <div class="cta-meta">Pricing: <strong>{html.escape(offer['price_label'])}</strong></div>
      <a href="{html.escape(offer['affiliate_url'])}" target="_blank" rel="nofollow sponsored noopener" class="btn-primary">
        {html.escape(offer['cta_text'])}
      </a>
      <span class="disclosure-mini">Official Partner Link • Instant Digital Access</span>
    </div>
    """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | {html.escape(SITE_NAME)}</title>
  <meta name="description" content="{html.escape(offer['summary'])}" />
  <link rel="canonical" href="{SITE_URL}/articles/{slug}.html" />
  <link rel="stylesheet" href="/style.css" />
</head>
<body>
  <header class="site-header">
    <div class="container header-inner">
      <a href="/" class="logo">{html.escape(SITE_NAME)}</a>
      <nav>
        <a href="/">All Reviews</a>
        <a href="/links.html">Top Deals</a>
      </nav>
    </div>
  </header>

  <main class="container article-layout">
    <div class="breadcrumb">
      <a href="/">Home</a> / <span>{html.escape(cat_name)}</span>
    </div>

    <article class="article-content">
      <span class="pill">{html.escape(cat_name)}</span>
      <h1>{html.escape(title)}</h1>
      <p class="meta">Updated {date_human} • Independent Editorial Review</p>

      <div class="affiliate-note">
        <strong>Transparency Note:</strong> We test and research digital products independently. If you purchase through links on this page, we may earn a commission at no extra cost to you.
      </div>

      {cta_box}

      <div class="prose">
        {body_html}
      </div>

      {cta_box}
    </article>
  </main>

  <footer class="site-footer">
    <div class="container">
      <p>© {datetime.now().year} {html.escape(SITE_NAME)}. All rights reserved.</p>
    </div>
  </footer>
</body>
</html>
"""


def update_feeds_and_links(published):
    rss_items = []
    for item in published[:25]:
        link = f"{SITE_URL}/articles/{item['slug']}.html"
        rss_items.append(f"""  <item>
    <title>{html.escape(item['title'])}</title>
    <link>{link}</link>
    <guid>{link}</guid>
    <pubDate>{item['rfc822']}</pubDate>
    <category>{html.escape(item['category_name'])}</category>
    <description>{html.escape(item['summary'])}</description>
  </item>""")

    rss_xml = f"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0">
<channel>
  <title>{html.escape(SITE_NAME)}</title>
  <link>{SITE_URL}</link>
  <description>{html.escape(CONFIG['tagline'])}</description>
{chr(10).join(rss_items)}
</channel>
</rss>
"""
    with open("public/rss.xml", "w", encoding="utf-8") as f:
        f.write(rss_xml)

    urls = [
        f"  <url><loc>{SITE_URL}/</loc><priority>1.0</priority></url>",
        f"  <url><loc>{SITE_URL}/links.html</loc><priority>0.8</priority></url>"
    ]
    for item in published:
        urls.append(
            f"  <url><loc>{SITE_URL}/articles/{item['slug']}.html</loc><lastmod>{item['date_iso']}</lastmod><priority>0.9</priority></url>"
        )

    sitemap_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{chr(10).join(urls)}
</urlset>
"""
    with open("public/sitemap.xml", "w", encoding="utf-8") as f:
        f.write(sitemap_xml)

    offer_cards = []
    for off in CONFIG["offers"]:
        cat_label = CATEGORIES.get(off["category"], "Featured")
        offer_cards.append(f"""
        <a href="{html.escape(off['affiliate_url'])}" target="_blank" rel="nofollow sponsored noopener" class="bio-card">
          <div class="bio-top">
            <span class="pill">{html.escape(cat_label)}</span>
            <span class="bio-price">{html.escape(off['price_label'])}</span>
          </div>
          <h3>{html.escape(off['name'])}</h3>
          <p>{html.escape(off['summary'])}</p>
          <span class="bio-cta">{html.escape(off['cta_text'])}</span>
        </a>
        """)

    links_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Top Recommended Tools & Deals | {html.escape(SITE_NAME)}</title>
  <link rel="stylesheet" href="/style.css" />
</head>
<body>
  <main class="container bio-wrapper">
    <header class="bio-header">
      <a href="/" class="logo">{html.escape(SITE_NAME)}</a>
      <p>{html.escape(CONFIG['tagline'])}</p>
    </header>
    <div class="bio-list">
      {''.join(offer_cards)}
    </div>
    <footer class="bio-footer">
      <a href="/">← Read Full Reviews & Buying Guides</a>
    </footer>
  </main>
</body>
</html>
"""
    with open("public/links.html", "w", encoding="utf-8") as f:
        f.write(links_html)


def main():
    os.makedirs("public/articles", exist_ok=True)
    offer_id, title = pop_next_topic()
    if not offer_id or offer_id not in OFFERS:
        print("No valid topic found in topics.txt.")
        return

    offer = OFFERS[offer_id]
    slug = slugify(title)
    now = datetime.now(timezone.utc)
    date_iso = now.strftime("%Y-%m-%d")
    date_human = now.strftime("%B %d, %Y")
    rfc822 = now.strftime("%a, %d %b %Y %H:%M:%S +0000")

    body_html = generate_article_html(offer, title)
    page_html = build_article_page(title, slug, date_iso, date_human, offer, body_html)

    article_path = f"public/articles/{slug}.html"
    with open(article_path, "w", encoding="utf-8") as f:
        f.write(page_html)

    pub_file = "public/published.json"
    published = []
    if os.path.exists(pub_file):
        with open(pub_file, "r", encoding="utf-8") as f:
            published = json.load(f)

    published.insert(0, {
        "title": title,
        "slug": slug,
        "category": offer["category"],
        "category_name": CATEGORIES.get(offer["category"], "Reviews"),
        "offer_name": offer["name"],
        "summary": offer["summary"],
        "date_iso": date_iso,
        "date_human": date_human,
        "rfc822": rfc822
    })

    with open(pub_file, "w", encoding="utf-8") as f:
        json.dump(published, f, indent=2)

    update_feeds_and_links(published)
    print(f"Published: {article_path}")


if __name__ == "__main__":
    main()

