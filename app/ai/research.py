import re
from typing import Optional
from urllib.parse import urlparse

import httpx

from .clients import AI_MODEL, minimax_ai


def is_allowed_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").lower()
        if host in ("localhost", "127.0.0.1", "0.0.0.0"):
            return False
        if host.endswith(".local") or host.endswith(".internal"):
            return False
        if re.match(r"^10\.", host):
            return False
        if re.match(r"^172\.(1[6-9]|2\d|3[01])\.", host):
            return False
        if re.match(r"^192\.168\.", host):
            return False
        return True
    except Exception:
        return False


async def fetch_product_page(url: str) -> str:
    if not is_allowed_url(url):
        print(f"[WebResearch] Blocked disallowed URL: {url}")
        return ""

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            response = await client.get(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; KanosBot/1.0)",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
        if response.status_code >= 400:
            raise Exception(f"HTTP {response.status_code}")

        html = response.text
        cleaned = re.sub(r"<script[\s\S]*?</script>", "", html, flags=re.IGNORECASE)
        cleaned = re.sub(r"<style[\s\S]*?</style>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<nav[\s\S]*?</nav>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<footer[\s\S]*?</footer>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<header[\s\S]*?</header>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        return cleaned[:12000]
    except Exception as error:
        print(f"[WebResearch] Failed to fetch: {url} {error}")
        return ""


async def extract_page_data(page_content: str, url: str) -> str:
    if not page_content.strip():
        return ""

    try:
        response = await minimax_ai.chat.completions.create(
            model=AI_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": f"""Extract all pricing, product, and business information from this web page content. Focus on:
- Product name and description
- Prices (current, sale, original)
- Product specifications and features
- Reviews or ratings if visible
- Any competitor mentions
- Business details (location, hours, etc.)

URL: {url}
Page content:
{page_content[:10000]}

Return a structured summary of everything you found.""",
                }
            ],
        )
        return response.choices[0].message.content or ""
    except Exception:
        return f"[Fetched content from {url}: {page_content[:2000]}]"


async def deep_research(
    product_input: str,
    business_type: str,
    business_location: Optional[str] = None,
) -> tuple[str, str]:
    is_url = product_input.startswith("http://") or product_input.startswith("https://")
    page_data = ""
    web_summary = ""
    local_summary = ""

    if is_url:
        page_content = await fetch_product_page(product_input)
        if page_content:
            page_data = await extract_page_data(page_content, product_input)

    try:
        local_section = (
            f"6. **Local Market Context for {business_location}**: Cost of living, typical pricing for this type of business in that area, local economic conditions, foot traffic patterns, neighborhood demographics."
            if business_type == "in_person" and business_location
            else ""
        )
        page_data_section = f"\n=== DATA FROM PRODUCT PAGE ===\n{page_data}\n=== END ===" if page_data else ""

        web_research_prompt = f"""You are an autonomous market research AI agent. Your task is to provide comprehensive, real-world market intelligence.

Product/Business: {product_input}
{page_data_section}

Using your training data and knowledge, provide detailed research:

1. **Product Identification**: What exactly is this product? Clean name, category, typical price range.
2. **Real Competitors**: Name 5-8 REAL companies/products that compete. Include actual brand names, actual price points you know about, their market positioning, customer rating (e.g. 4.5/5), and approximate review count (e.g. "2,340 reviews on Amazon").
3. **Market Data**: Market size estimates, growth trends, seasonal patterns.
4. **Price Intelligence**: What prices are competitors actually charging? What discounts are common? What's the typical markup in this industry?
5. **Consumer Behavior**: How do buyers research and purchase this type of product? What do reviews commonly praise or criticize? What complaints are most frequent?
{local_section}

Be specific. Use real brand names, real prices, real data points. Don't hedge or be vague — give concrete numbers and names."""

        response = await minimax_ai.chat.completions.create(
            model=AI_MODEL,
            messages=[{"role": "user", "content": web_research_prompt}],
        )
        web_summary = response.choices[0].message.content or ""
    except Exception as err:
        print(f"[WebResearch] Deep research failed: {err}")

    if business_type == "in_person" and business_location:
        try:
            local_prompt = f"""You are a local market intelligence AI. Research the competitive landscape for a specific business in a specific location.

Business Type: {product_input}
Location: {business_location}

Provide detailed local intelligence:

1. **Nearby Competitors**: Name REAL businesses of this type that exist in or near {business_location}. Include:
   - Business name
   - Approximate address or neighborhood
   - Estimated price range
   - Google/Yelp rating (e.g. 4.3/5) and approximate review count (e.g. "328 reviews")
   - What reviewers commonly praise and complain about
   - How far from the center of {business_location}

2. **Local Market Dynamics**:
   - What's the typical pricing for this type of business in {business_location}?
   - Is this a high-rent area? What are typical costs?
   - What's the foot traffic like? Tourist area or residential?
   - Any seasonal patterns specific to this location?

3. **Local Consumer Profile**:
   - Who lives/works/visits this area?
   - What's the income level?
   - Price sensitivity of the local customer base?

4. **Local Competitive Advantages**:
   - What could make a business stand out in this specific location?
   - Are there underserved niches?
   - What do local reviews say about existing competitors?

Be specific and use real place names, real business names when you can, and realistic price estimates for the area."""

            local_response = await minimax_ai.chat.completions.create(
                model=AI_MODEL,
                messages=[{"role": "user", "content": local_prompt}],
            )
            local_summary = local_response.choices[0].message.content or ""
        except Exception as err:
            print(f"[WebResearch] Local research failed: {err}")

    return web_summary, local_summary
