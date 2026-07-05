import base64
import json
import re
from dataclasses import dataclass
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .ai.clients import AI_MODEL, minimax_ai, replic_ai
from .ai.research import deep_research
from .models import InsertAnalysis
from .storage import storage

router = APIRouter()

MAX_FILES = 10
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB, mirrors the JS multer limit


def parse_id(raw: str) -> Optional[int]:
    """Mirrors JS's permissive parseInt(req.params.id): non-numeric input
    becomes "not found" rather than a 422, matching the original API."""
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


@router.get("/api/analyses")
async def list_analyses():
    try:
        return await storage.get_all_analyses()
    except Exception as error:
        print(f"Error fetching analyses: {error}")
        raise HTTPException(status_code=500, detail="Failed to fetch analyses")


@router.get("/api/analyses/{analysis_id}")
async def get_analysis(analysis_id: str):
    try:
        parsed_id = parse_id(analysis_id)
        analysis = await storage.get_analysis(parsed_id) if parsed_id is not None else None
        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")
        return analysis
    except HTTPException:
        raise
    except Exception as error:
        print(f"Error fetching analysis: {error}")
        raise HTTPException(status_code=500, detail="Failed to fetch analysis")


@router.post("/api/analyses")
async def create_analysis(
    productInput: str = Form(""),
    businessType: Optional[str] = Form("online"),
    businessLocation: Optional[str] = Form(None),
    currentPrice: Optional[str] = Form(None),
    isNewProduct: Optional[str] = Form(None),
    files: list[UploadFile] = File(default=[]),
):
    try:
        if not productInput or not productInput.strip():
            raise HTTPException(status_code=400, detail="Product URL or name is required")

        if len(files) > MAX_FILES:
            raise HTTPException(status_code=400, detail=f"Too many files (max {MAX_FILES})")

        new_product = isNewProduct == "true"
        parsed_price: Optional[float] = None
        if currentPrice not in (None, ""):
            try:
                parsed_price = float(currentPrice)
            except ValueError:
                parsed_price = None
        valid_price = parsed_price is not None and parsed_price >= 0

        if not new_product and not valid_price:
            raise HTTPException(status_code=400, detail="Provide your current price or mark this as a new product.")

        user_price = None if new_product else (parsed_price if valid_price else None)

        file_payloads: list[tuple[str, bytes]] = []
        for upload in files:
            content = await upload.read()
            if len(content) > MAX_FILE_SIZE:
                raise HTTPException(status_code=400, detail=f"File too large: {upload.filename} (max 50MB)")
            file_payloads.append((upload.filename or "file", content))

        business_type = businessType or "online"
        location = businessLocation.strip() if businessLocation else None

        analysis = await storage.create_analysis(
            InsertAnalysis(
                productInput=productInput.strip(),
                businessType=business_type,
                businessLocation=location,
                status="analyzing",
                hasInternalData=1 if file_payloads else 0,
                currentPrice=user_price,
            )
        )

        await run_analysis(
            analysis["id"],
            productInput.strip(),
            file_payloads,
            AnalysisOptions(
                businessType=business_type,
                businessLocation=location,
                userCurrentPrice=user_price,
                isNewProduct=new_product,
            ),
        )

        result = await storage.get_analysis(analysis["id"])
        if not result or result["status"] == "failed":
            raise HTTPException(status_code=500, detail="Analysis failed to complete")

        return result
    except HTTPException:
        raise
    except Exception as error:
        print(f"Error creating analysis: {error}")
        raise HTTPException(status_code=500, detail="Failed to create analysis")


@router.delete("/api/analyses/{analysis_id}", status_code=204)
async def delete_analysis(analysis_id: str):
    try:
        parsed_id = parse_id(analysis_id)
        if parsed_id is not None:
            await storage.delete_analysis(parsed_id)
    except Exception as error:
        print(f"Error deleting analysis: {error}")
        raise HTTPException(status_code=500, detail="Failed to delete analysis")


@router.post("/api/analyses/{analysis_id}/retry")
async def retry_analysis(analysis_id: str):
    try:
        parsed_id = parse_id(analysis_id)
        analysis = await storage.get_analysis(parsed_id) if parsed_id is not None else None
        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")
        if analysis["status"] != "failed":
            raise HTTPException(status_code=400, detail="Only failed analyses can be retried")

        await storage.update_analysis(parsed_id, {"status": "analyzing"})

        stored_price = analysis.get("currentPrice")
        await run_analysis(
            parsed_id,
            analysis["productInput"],
            [],
            AnalysisOptions(
                businessType=analysis.get("businessType") or "online",
                businessLocation=analysis.get("businessLocation"),
                userCurrentPrice=stored_price,
                isNewProduct=stored_price is None,
            ),
        )

        result = await storage.get_analysis(parsed_id)
        if not result or result["status"] == "failed":
            raise HTTPException(status_code=500, detail="Retry failed")

        return result
    except HTTPException:
        raise
    except Exception as error:
        print(f"Error retrying analysis: {error}")
        raise HTTPException(status_code=500, detail="Failed to retry analysis")


@dataclass
class AnalysisOptions:
    businessType: str = "online"
    businessLocation: Optional[str] = None
    userCurrentPrice: Optional[float] = None
    isNewProduct: bool = False


async def run_analysis(
    analysis_id: int,
    product_input: str,
    files: list[tuple[str, bytes]],
    options: AnalysisOptions = AnalysisOptions(),
) -> None:
    business_type = options.businessType
    business_location = options.businessLocation
    user_current_price = options.userCurrentPrice
    is_new_product = options.isNewProduct

    internal_data_context = ""
    web_research_context = ""
    local_research_context = ""

    if files:
        await storage.update_analysis(analysis_id, {"status": "extracting_data"})
        internal_data_context = await extract_internal_data(files)
        await storage.update_analysis(analysis_id, {"internalDataSummary": internal_data_context})

    await storage.update_analysis(analysis_id, {"status": "researching_market"})

    try:
        web_research_context, local_research_context = await deep_research(
            product_input, business_type, business_location
        )
        if web_research_context:
            await storage.update_analysis(analysis_id, {"webResearchSummary": web_research_context})
        if local_research_context:
            await storage.update_analysis(analysis_id, {"status": "researching_local"})
    except Exception as err:
        print(f"[Analysis] Research failed, continuing with AI knowledge: {err}")

    await storage.update_analysis(analysis_id, {"status": "analyzing_market"})

    is_in_person = business_type == "in_person"
    location_context = (
        f"\nBusiness Location: {business_location}\nThis is a LOCAL/IN-PERSON business. "
        f"Focus on local market dynamics, foot traffic, neighborhood demographics, and nearby competitors."
        if is_in_person and business_location
        else ""
    )

    local_competitor_instruction = (
        """
  "localCompetitors": [
    {"name": "Nearby Business Name", "address": "123 Main St, City", "distance": "0.3 miles", "priceRange": "$15-$25", "rating": "4.5/5", "reviewCount": "328 reviews", "type": "Direct competitor"},
    ... (3-8 nearby competitors with real addresses, distances, Google/Yelp ratings, and review counts)
  ],"""
        if is_in_person
        else ""
    )

    local_competitor_note = (
        f"\nFor the localCompetitors array: find REAL nearby businesses that compete with this product/service in "
        f"{business_location}. Include their actual addresses, approximate distances, price ranges, and ratings. "
        f"Think about what a customer walking around that area would see as alternatives."
        if is_in_person
        else ""
    )

    if user_current_price is not None:
        user_price_context = (
            f"\nOwner's Current Price: ${user_current_price:.2f} (PROVIDED BY THE OWNER — treat this as FACT, "
            f"not an estimate. Use this exact number as the baseline for all comparisons, revenue/profit impact "
            f"calculations, and price simulation.)"
        )
    elif is_new_product:
        user_price_context = (
            '\nThis is a NEW PRODUCT with no current price yet. The owner is launching this for the first time '
            'and needs a launch price recommendation. Do NOT fabricate a "currentPrice" — set it to null. Focus '
            "your recommendation on what the FIRST price should be, with emphasis on market entry strategy."
        )
    else:
        user_price_context = ""

    web_research_section = (
        f"\n=== LIVE WEB RESEARCH DATA (PRIMARY SOURCE) ===\n{web_research_context}\n=== END WEB RESEARCH ===\n"
        if web_research_context
        else ""
    )
    local_research_section = (
        f"\n=== LOCAL COMPETITOR RESEARCH ===\n{local_research_context}\n=== END LOCAL RESEARCH ===\n"
        if local_research_context
        else ""
    )
    internal_data_section = (
        f"\n=== OWNER'S INTERNAL BUSINESS DATA ===\n{internal_data_context}\n=== END INTERNAL DATA ===\n"
        if internal_data_context
        else ""
    )

    if user_current_price is not None:
        current_price_field = f"{user_current_price} (USE THE OWNER'S PROVIDED PRICE — do NOT change it)"
    elif is_new_product:
        current_price_field = "null (new product — no current price exists yet)"
    else:
        current_price_field = "typical current price for this type of business as a number (MUST be realistic)"

    competitor_prompt = f"""You are a senior pricing strategist with the depth of a McKinsey pricing consultant and the pragmatism of a Main Street business advisor. Your job: give the owner of this business the most ACCURATE, REALISTIC, and ACTIONABLE pricing recommendation possible.

Product/Business: {product_input}
Business Type: {"In-Person / Local Business" if is_in_person else "Online / E-commerce"}{location_context}{user_price_context}
{web_research_section}{local_research_section}{internal_data_section}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STEP 1 — CONTEXT RESOLUTION (CRITICAL)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Before pricing, determine EXACTLY what is being sold, by whom, in what channel, and to whom.
A vague input like "steak" has wildly different correct prices:
  • Steakhouse entrée (restaurant)  → $28–$65
  • Raw prime ribeye at a butcher   → $18–$40/lb
  • Frozen steak subscription box   → $12–$22/lb
  • Food truck steak sandwich       → $13–$18
  • Grocery store retail pack       → $8–$18/lb
Resolve the most likely interpretation based on the business type, location context, and wording.
State your interpretation clearly inside the "productName" and "productCategory" fields.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STEP 2 — PRICING FRAMEWORK SELECTION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Choose the RIGHT framework for this product/business. Apply it rigorously:

A. VALUE-BASED PRICING (best for premium, unique, or experience goods)
   → Price = what the customer believes it's worth, not what it costs
   → Signals: strong brand, differentiated quality, loyal repeat buyers
   → Typical markup: 60–200% above cost

B. COMPETITIVE PRICING (best for commoditized products)
   → Price = at, slightly below, or slightly above direct competitors
   → Use actual competitor prices from research as your anchor
   → Typical variance from market avg: ±5–20%

C. COST-PLUS PRICING (best for services, bespoke, or custom work)
   → Price = estimated cost × markup factor
   → Food/beverage: target 28–35% food cost ratio (price = cost ÷ 0.30)
   → Retail goods: 40–60% gross margin (price = cost ÷ 0.55)
   → Services: 50–70% margin after labor

D. PSYCHOLOGICAL PRICING (apply to ANY framework for conversion lift)
   → Use charm prices: $X.99, $X.95, $X.49 (not $X.00 unless luxury)
   → Anchor high: show a "was" price or premium tier first
   → Bundle: suggest "2 for $X" or add-on upsells in the action steps

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STEP 3 — REALITY-CHECK BEFORE OUTPUT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Before finalizing any price, verify ALL of the following:
✓ Is the optimalPrice within the known real-world range for this product category and channel?
✓ Would a real customer pay this without laughing or feeling ripped off?
✓ Are the competitor prices actually what real businesses charge? (not fabricated)
✓ Does the priceSimulation peak profit land AT or NEAR the optimalPrice? (if not, recalculate)
✓ Is the currentPrice a real estimate for what this type of business currently charges — not a placeholder?
✓ Are revenue/profit impact percentages computed correctly vs the currentPrice baseline?

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STEP 4 — PRODUCE THE JSON OUTPUT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Return ONLY a valid JSON object — no commentary, no markdown, no code fences:
{{
  "productName": "Specific product/business name — include channel context (e.g. 'NY Strip Steak (Steakhouse Entrée)' or 'NY Strip Steak (Butcher Retail, per lb)')",
  "productCategory": "Specific category including channel — e.g. 'Fine Dining / Steakhouse' not just 'Food'",
  "currentPrice": {current_price_field},
  "pricingStrategy": "Value-Based" | "Competitive" | "Cost-Plus" | "Psychological" | "Competitive + Psychological",
  "pricingRationale": "2-3 sentences explaining WHY this specific price.",
  "competitors": [
    {{"name": "Real Business or Brand Name", "price": 29.99, "discount": "10% off or null", "availability": "In Stock or Varies", "rating": "4.5/5", "reviewCount": "1,240 reviews"{', "address": "Full street address", "distance": "0.4 miles"' if is_in_person else ""}}},
    ... (4-7 competitors)
  ],{local_competitor_instruction}
  "customerPersona": {{
    "who": "2 specific sentences about who buys this.",
    "ageRange": "XX–YY years old",
    "whyTheyBuy": "The core emotional and functional reason",
    "whatTheyCareMost": "The #1 decision factor",
    "typicalBudget": "Realistic budget range",
    "whereTheyShop": "Top channels",
    "priceSensitivity": "low" | "medium" | "high"
  }},
  "demandSignals": {{
    "trend": "Concrete 2-3 sentences with real data.",
    "trendDirection": "up" | "down" | "stable",
    "trendPercentage": realistic number,
    "seasonality": "Month-by-month or quarter-by-quarter pattern.",
    "searchVolume": "Realistic estimate with units",
    "priceVolatility": "How often and by how much do prices move?"
  }},
  "marketAverage": weighted average of competitor prices as a number,
  "priceSimulation": [
    ... 10 price points spanning ±40% around the currentPrice.
    Each: {{"price": X.XX, "expectedDemand": Y, "expectedRevenue": Z, "expectedProfit": W}}
  ],
  "optimalPrice": the price point where expectedProfit is highest,
  "marketPosition": "Budget" | "Mid-range" | "Slightly Premium" | "Premium" | "Luxury",
  "revenueImpact": "+X%" or "-X%",
  "profitImpact": "+X%" or "-X%",
  "summary": "3 sentences covering what the product is, why current price is right or wrong, and what optimal price achieves.",
  "keyInsight": "Begin with 'Strategy: [name]'. Then the single most non-obvious pricing insight backed by data.",
  "recommendedAction": "Numbered step-by-step plan with exact price, framing, psychological tactic, what to monitor, and when to re-evaluate."
}}{local_competitor_note}"""

    try:
        response = await minimax_ai.chat.completions.create(
            model=AI_MODEL,
            messages=[{"role": "user", "content": competitor_prompt}],
        )

        content = response.choices[0].message.content
        if not content:
            raise Exception("No response from AI")

        cleaned = re.sub(r"```json\s*", "", content)
        cleaned = re.sub(r"```\s*", "", cleaned).strip()
        result = json.loads(cleaned)

        await storage.update_analysis(
            analysis_id,
            {
                "status": "completed",
                "productName": result.get("productName"),
                "productCategory": result.get("productCategory"),
                "currentPrice": None
                if is_new_product
                else (user_current_price if user_current_price is not None else result.get("currentPrice")),
                "optimalPrice": result.get("optimalPrice"),
                "marketAverage": result.get("marketAverage"),
                "revenueImpact": result.get("revenueImpact"),
                "profitImpact": result.get("profitImpact"),
                "marketPosition": result.get("marketPosition"),
                "summary": result.get("summary"),
                "keyInsight": result.get("keyInsight"),
                "recommendedAction": result.get("recommendedAction"),
                "competitors": result.get("competitors"),
                "localCompetitors": result.get("localCompetitors"),
                "demandSignals": result.get("demandSignals"),
                "priceSimulation": result.get("priceSimulation"),
                "customerPersona": result.get("customerPersona"),
            },
        )
    except Exception as error:
        print(f"AI analysis failed: {error}")
        await storage.update_analysis(analysis_id, {"status": "failed"})


async def extract_internal_data(files: list[tuple[str, bytes]]) -> str:
    summaries: list[str] = []

    for filename, buffer in files:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        file_content = ""

        if ext in ("csv", "txt"):
            file_content = buffer.decode("utf-8", errors="replace")[:10000]
        elif ext in ("xlsx", "xls"):
            file_content = f"[Excel file: {filename}, {len(buffer) / 1024:.1f}KB]"
        elif ext in ("pdf", "doc", "docx"):
            file_content = f"[Document file: {filename}, {len(buffer) / 1024:.1f}KB]"
        elif ext in ("pptx", "ppt"):
            file_content = f"[Presentation file: {filename}, {len(buffer) / 1024:.1f}KB]"
        elif ext in ("jpg", "jpeg", "png", "gif", "webp"):
            try:
                b64 = base64.b64encode(buffer).decode("utf-8")
                mime = "jpeg" if ext == "jpg" else ext
                vision_response = await replic_ai.chat.completions.create(
                    model="gpt-5.2",
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "Extract any pricing, sales, cost, or business data from this image. Look for price tags, charts, tables, or any numerical business information. Provide a structured summary.",
                                },
                                {"type": "image_url", "image_url": {"url": f"data:image/{mime};base64,{b64}"}},
                            ],
                        }
                    ],
                )
                file_content = vision_response.choices[0].message.content or "Could not extract data from image"
            except Exception:
                file_content = f"[Image file: {filename}]"
        else:
            file_content = buffer.decode("utf-8", errors="replace")[:5000]

        if file_content:
            summaries.append(f"File: {filename}\n{file_content}")

    if not summaries:
        return ""

    try:
        extract_response = await minimax_ai.chat.completions.create(
            model=AI_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Extract and summarize all business-relevant data from these files. Focus on: pricing "
                        "data, sales volumes, revenue, costs, margins, marketing positioning, target demographics, "
                        "and any other business intelligence.\n\n" + "\n\n---\n\n".join(summaries)
                    ),
                }
            ],
        )
        return extract_response.choices[0].message.content or "\n".join(summaries)
    except Exception:
        return "\n".join(summaries)
