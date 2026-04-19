"""
Smart Content Hub – AI Content Generator (Google Gemini FREE)

Uses gemini-1.5-flash (FREE: 15 requests/min, 1,500/day).

=====================================================================
 PROMPT TRANSPARENCY
=====================================================================

SYSTEM INSTRUCTION:
  You are the viral content strategist for "Smart Content Hub"...
  (sets persona, writing rules, Unsplash search query rules)

USER PROMPT (filled live at runtime):
  HEADLINE   : {article title}
  SUMMARY    : {article summary}
  TOPIC      : {category}
  TRENDING   : {Google Trends keyword + traffic}

OUTPUT JSON SCHEMA (what Gemini returns):
  {
    "hook": str,               # ALL CAPS headline for slide 1
    "slides": [                # Exactly 5 items
      {
        "headline":           str,   # ALL CAPS, max 8 words
        "body":               str,   # 2-3 punchy sentences
        "image_search_query": str    # Short Unsplash search (e.g. "japan data center night")
      }
    ],
    "caption":  str,           # ~200 word Instagram caption
    "hashtags": str            # 30 space-separated hashtags
  }
=====================================================================
"""

import json
import logging
import re

from google import genai
from google.genai import types

import config

log = logging.getLogger(__name__)
_client = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=config.GEMINI_API_KEY)
    return _client


# ── Public API ─────────────────────────────────────────────────────────────

def generate_post(story: dict) -> dict:
    """
    Generate full carousel content using Gemini (free).
    Returns: {hook, slides: [{headline, body, image_search_query}×5], caption, hashtags}
    """
    system_instr = _system_instruction()
    user_msg     = _user_prompt(story)
    log.info("Calling Gemini (%s): %s", config.GEMINI_MODEL, story["title"][:60])

    client   = _get_client()
    response = client.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=user_msg,
        config=types.GenerateContentConfig(
            system_instruction=system_instr,
            response_mime_type="application/json",
            temperature=0.85,
        ),
    )

    raw = response.text
    # Strip any markdown code fences Gemini may add
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    raw = re.sub(r"\s*```$", "", raw)

    data = json.loads(raw)
    _validate(data)
    log.info("Content ready — hook: %s", data.get("hook", "")[:60])
    return data


# ── PROMPT 1: System Instruction ───────────────────────────────────────────

def _system_instruction() -> str:
    return f"""
You are the viral content director for "{config.CHANNEL_NAME}" ({config.CHANNEL_HANDLE}),
a faceless Instagram page covering AI, technology, and geopolitics.

=== SLIDE HEADLINE FORMAT (CRITICAL) ===
Each headline must be:
- Exactly 2-3 LINES separated by \\n in the JSON string
- MAX 5 words per line
- Wrap 1-3 KEY WORDS per slide in {{curly braces}} — these display in accent color
- A direct FACTUAL statement. NO meta-commentary.

GOOD examples:
  "MICROSOFT INVESTS\\n{{$10 BILLION}}\\nIN JAPAN AI"
  "{{CHATGPT}} CAN NOW\\nORDER YOUR\\nSTARBUCKS COFFEE"
  "THE WORLD'S MOST\\n{{POWERFUL AI}}\\nJUST LAUNCHED"

BAD (never write these):
  "WHAT THIS REALLY MEANS FOR YOU"  ← meta-commentary
  "THE BIGGER PICTURE"              ← vague
  "HERE IS WHY IT MATTERS"          ← not a fact

Each slide covers a DIFFERENT angle of the SAME story (7 slides total):
- Slide 1: The HOOK — most shocking/viral angle
- Slide 2: The KEY NUMBER or stat
- Slide 3: The WHO or WHERE (company, person, country)
- Slide 4: The direct CONSEQUENCE or IMPACT (factual)
- Slide 5: The GLOBAL or LONG-TERM view (factual, no commentary)
- Slide 6: ONE surprising or counterintuitive angle most people don't know
- Slide 7: CTA — "FOLLOW US FOR\\n{{DAILY AI}}\\nAND TECH NEWS"

=== CATEGORY LABEL ===
Each slide also needs a "category" field: 1-2 word label shown above the headline.
Examples: "BREAKING", "AI NEWS", "TECH UPDATE", "WORLD NEWS", "JUST IN"

=== BODY TEXT ===
- 1-2 sentences max, specific fact with a number or name
- Plain text, no markup

=== UNSPLASH IMAGE SEARCH ===
3-6 concrete, photogenic keywords. Think like a photographer.

=== OUTPUT JSON SCHEMA ===
Return ONLY valid JSON, no markdown:
{{
  "hook": "<6-10 word ALL-CAPS grabber>",
  "slides": [
    {{
      "category":           "<1-2 word label>",
      "headline":           "LINE ONE\\n{{HIGHLIGHTED}}\\nLINE THREE",
      "body":               "<1-2 sentence fact with number/name>",
      "image_search_query": "<3-6 photogenic keywords>"
    }}
  ],
=== CAPTION FORMAT (SEO-OPTIMISED + ENGAGEMENT) ===
The caption must follow this exact structure:

LINE 1 (HOOK): ONE punchy sentence under 125 characters — the most shocking fact.
  This is what shows before Instagram's "more" button. Make it unmissable.
  Example: "Google just built an AI that beats PhD-level scientists. Here's what that really means 🧵"

GAP

PARAGRAPH 1 (The news): 2-3 sentences. Specific facts, numbers, names. No fluff.

PARAGRAPH 2 (Why it matters): 2-3 sentences. Connect it to the reader's daily life.

PARAGRAPH 3 (The bigger trend): 2-3 sentences. Zoom out — what does this mean for the next 5 years?

GAP
"💬 Question:" + ONE specific debate-worthy question to drive comments.
  Good: "Do you think AI will make your job easier or replace it entirely?"
  Bad: "What do you think?" (too vague)

GAP
"📌 Save this — it ages well."
"🔔 Follow @smartcontenthub for daily AI, tech and world news."
"🔁 Tag someone who needs to see this."

GAP
[hashtags on a separate line]

=== HASHTAG STRATEGY (30 total) ===
- 8 broad/discovery: #ai #technology #worldnews #tech #innovation #future #knowledge #trending
- 12 niche/topic-specific: related to this exact story
- 10 growth/engagement: #learnontiktok #didyouknow #mindblown #mustknow #viral #explore
  #smartcontenthub #dailynews #educate #facts

=== OUTPUT JSON SCHEMA ===
Return ONLY valid JSON, no markdown:
{{
  "hook": "<6-10 word ALL-CAPS grabber>",
  "slides": [
    {{
      "category":           "<1-2 word label>",
      "headline":           "LINE ONE\\n{{HIGHLIGHTED}}\\nLINE THREE",
      "body":               "<1-2 sentence fact with number/name>",
      "image_search_query": "<3-6 photogenic keywords>"
    }}
  ],
  "caption":  "<Full SEO caption as described above — include all sections>",
  "hashtags": "<30 hashtags space-separated on one line>"
}}
""".strip()


# ── PROMPT 2: User Prompt (filled live from news data) ─────────────────────

def _user_prompt(story: dict) -> str:
    trending_line = ""
    if story.get("trending_keyword"):
        trending_line = (
            f"\nTRENDING NOW: '{story['trending_keyword']}'"
            f" (~{story.get('trending_traffic', '?')} searches today on Google)"
        )

    return f"""
Create a 7-slide Instagram carousel for this breaking story:

HEADLINE : {story["title"]}
SUMMARY  : {story["summary"]}
SOURCE   : {story["source"]}
TOPIC    : {story["topic"]}{trending_line}

Critical rules:
- Use SPECIFIC facts, numbers, names from the story above
- image_search_query: photogenic and concrete (3-6 words)
- Slide 7 is always the CTA slide
- Caption hook MUST be under 125 characters (what shows before Instagram's "more")
- Caption question MUST be specific enough to make someone stop scrolling to answer
- Return ONLY the JSON object — no preamble, no markdown fences
""".strip()


# ── Validator ──────────────────────────────────────────────────────────────

def _validate(data: dict):
    for key in ["hook", "slides", "caption", "hashtags"]:
        if key not in data:
            raise ValueError(f"Gemini response missing key: '{key}'")

    while len(data["slides"]) < 7:
        data["slides"].append({
            "category":           "FOLLOW US",
            "headline":           f"FOLLOW US FOR\n{{DAILY AI}}\nAND TECH NEWS",
            "body":               f"Follow {config.CHANNEL_HANDLE} for daily AI, tech and world news.",
            "image_search_query": "futuristic city neon lights night",
        })
    data["slides"] = data["slides"][:7]

    for slide in data["slides"]:
        if "image_search_query" not in slide or not slide["image_search_query"]:
            slide["image_search_query"] = "technology concept futuristic"
        if "category" not in slide or not slide["category"]:
            slide["category"] = "TRENDING"
