"""
Smart Content Hub – AI Content Generator (OpenAI GPT-4o)
"""

import json
import logging
import re

from openai import OpenAI

import config

log = logging.getLogger(__name__)
_client = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _client


# ── Public API ─────────────────────────────────────────────────────────────

def generate_post(story: dict) -> dict:
    """
    Generate full carousel content using GPT-4o.
    Returns: {hook, slides: [{headline, body, image_search_query}×7], caption, hashtags}
    """
    log.info("Calling GPT-4o: %s", story["title"][:60])

    response = _get_client().chat.completions.create(
        model="gpt-4o",
        response_format={"type": "json_object"},
        temperature=0.85,
        messages=[
            {"role": "system", "content": _system_instruction()},
            {"role": "user",   "content": _user_prompt(story)},
        ],
    )

    raw  = response.choices[0].message.content
    data = json.loads(raw)
    _validate(data)
    log.info("Content ready — hook: %s", data.get("hook", "")[:60])
    return data


# ── PROMPT 1: System Instruction ───────────────────────────────────────────

def _system_instruction() -> str:
    return f"""
You are the viral content director for "{config.CHANNEL_NAME}" ({config.CHANNEL_HANDLE}),
a faceless Instagram page styled like @wealth — bold, punchy, fact-driven.

=== SLIDE HEADLINE FORMAT (CRITICAL) ===
Each headline must be:
- ALL CAPS
- Exactly 2-3 LINES separated by \\n in the JSON string
- MAX 5 words per line (short lines = bigger font = more impact)
- Plain text only — NO curly braces, NO markup, NO symbols
- A direct FACTUAL statement. NO meta-commentary, NO opinions.

GOOD examples:
  "MICROSOFT INVESTS\\n$10 BILLION\\nIN JAPAN AI"
  "CHATGPT CAN NOW\\nORDER YOUR\\nSTARBUCKS COFFEE"
  "NORTH KOREA BUILT\\nA BEACH RESORT\\nTO BOOST TOURISM"
  "15 YEARS AGO TODAY,\\nGAME OF THRONES\\nAIRED ITS FIRST EPISODE"

BAD (never write these):
  "WHAT THIS REALLY MEANS FOR YOU"  ← meta-commentary
  "THE BIGGER PICTURE"              ← vague
  "HERE IS WHY IT MATTERS"          ← not a fact
  "{{CHATGPT}} NOW ORDERS COFFEE"   ← curly braces forbidden

Each slide covers a DIFFERENT angle of the SAME story (7 slides total):
- Slide 1: The HOOK — most shocking/surprising fact
- Slide 2: The KEY NUMBER or stat
- Slide 3: The WHO or WHERE (company, person, country)
- Slide 4: The direct CONSEQUENCE or IMPACT (factual)
- Slide 5: The GLOBAL or LONG-TERM view (factual)
- Slide 6: ONE surprising fact most people don't know
- Slide 7: CTA — "FOLLOW US FOR\\nDAILY AI\\nAND TECH NEWS"

=== IMAGE SEARCH (for AI image generation) ===
Write a vivid, specific scene description (6-12 words) that an AI image generator
can turn into a dramatic editorial composite. Include: people, flags, landmarks,
objects, or environments relevant to the story.
Examples:
  "Kim Jong-un standing in front of luxury beach resort North Korea"
  "FIFA World Cup trophy with USA Mexico Canada flags dramatic lighting"
  "ChatGPT interface hologram floating above Starbucks coffee cup"

=== BODY TEXT ===
- 1-2 sentences max, specific fact with a number or name
- Plain text, no markup

=== CAPTION FORMAT (SEO-OPTIMISED + ENGAGEMENT) ===
LINE 1 (HOOK): ONE punchy sentence under 125 characters — most shocking fact.
  Example: "Google just built an AI that beats PhD-level scientists. Here's what that really means 🧵"

[blank line]

PARAGRAPH 1: 2-3 sentences. Specific facts, numbers, names. No fluff.
PARAGRAPH 2: 2-3 sentences. Why it matters to the reader's daily life.
PARAGRAPH 3: 2-3 sentences. Zoom out — what this means for the next 5 years.

[blank line]
"💬 Question:" + ONE specific debate-worthy question to drive comments.

[blank line]
"📌 Save this — it ages well."
"🔔 Follow {config.CHANNEL_HANDLE} for daily AI, tech and world news."
"🔁 Tag someone who needs to see this."

[blank line]
[hashtags]

=== HASHTAG STRATEGY (30 total) ===
- 8 broad: #ai #technology #worldnews #tech #innovation #future #knowledge #trending
- 12 niche: related to this exact story
- 10 growth: #didyouknow #mindblown #mustknow #viral #explore #smartcontenthub #dailynews #educate #facts #learnontiktok

=== OUTPUT JSON SCHEMA ===
Return ONLY valid JSON, no markdown fences:
{{
  "hook": "<6-10 word ALL-CAPS grabber>",
  "slides": [
    {{
      "headline":           "LINE ONE\\nLINE TWO\\nLINE THREE",
      "body":               "<1-2 sentence fact with number/name>",
      "image_search_query": "<vivid 6-12 word scene description for AI image generation>"
    }}
  ],
  "caption":  "<Full SEO caption — include all sections>",
  "hashtags": "<30 hashtags space-separated>"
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
    for key in ["hook", "slides", "caption"]:
        if key not in data:
            raise ValueError(f"GPT-4o response missing key: '{key}'")
    # hashtags sometimes embedded in caption — default to empty
    if "hashtags" not in data:
        data["hashtags"] = ""

    while len(data["slides"]) < 7:
        data["slides"].append({
            "headline":           "FOLLOW US FOR\nDAILY AI\nAND TECH NEWS",
            "body":               f"Follow {config.CHANNEL_HANDLE} for daily AI, tech and world news.",
            "image_search_query": "futuristic glowing city skyline night dramatic neon lights",
        })
    data["slides"] = data["slides"][:7]

    for slide in data["slides"]:
        if "image_search_query" not in slide or not slide["image_search_query"]:
            slide["image_search_query"] = "dramatic futuristic technology concept cinematic lighting"
