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

# ── Topic-specific niche hashtag banks ──────────────────────────────────────
TOPIC_HASHTAGS = {
    "artificial intelligence": [
        "#artificialintelligence", "#machinelearning", "#deeplearning",
        "#llm", "#airesearch", "#generativeai", "#aitools", "#neuralnetwork",
        "#gpt5", "#aiagents",
    ],
    "big tech": [
        "#bigtech", "#siliconvalley", "#techgiant", "#techindustry",
        "#startup", "#techleader", "#digitaltransformation",
    ],
    "technology": [
        "#techinnovation", "#futuretech", "#techstartup",
        "#emergingtech", "#disruptivetech", "#teche",
    ],
    "investments": [
        "#venturecapital", "#startupcapital", "#angelinvestor", "#seriesA",
        "#techfunding", "#unicornstartup", "#startupfunding",
    ],
    "Indian startups": [
        "#indianstartup", "#indiantech", "#bangaloretech", "#mumbaitech",
        "#indiaunicorn", "#makeinindia", "#indianentrepreneur",
    ],
    "Indian AI": [
        "#indiaai", "#aiindia", "#indianai", "#bengaluruai",
        "#airesearchindia", "#indiatechstartup",
    ],
    "geopolitics": [
        "#worldpolitics", "#geopolitics", "#internationalnews",
        "#globalaffairs", "#foreignpolicy",
    ],
    "science breakthrough": [
        "#sciencebreakthrough", "#newdiscovery", "#scientificresearch",
        "#spaceexploration", "#quantumcomputing", "#biotechnology",
    ],
    "wealth and money": [
        "#wealthmanagement", "#financialfreedom", "#investing101",
        "#stockmarket", "#passiveincome",
    ],
    "nature and environment": [
        "#naturephotography", "#wildlifephotography", "#environmentalscience",
        "#climateaction", "#conservation",
    ],
    "viral story": [
        "#breakingnews", "#unexpected", "#worldnewstoday", "#viralstory",
    ],
    "history and facts": [
        "#historyfacts", "#didyouknow", "#historylovers", "#ancienthistory",
    ],
}


def _get_topic_hashtags(topic: str) -> str:
    topic_lower = topic.lower()
    for key, tags in TOPIC_HASHTAGS.items():
        if key in topic_lower or topic_lower in key:
            return " ".join(tags[:6])
    for key, tags in TOPIC_HASHTAGS.items():
        if any(word in topic_lower for word in key.split()):
            return " ".join(tags[:6])
    return "#techinnovation #airesearch #futuretech"


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _client


# ── Public API ─────────────────────────────────────────────────────────────

def _load_viral_hooks() -> list:
    """Load winning hook patterns from viral intel cache."""
    try:
        from modules.viral_scraper import load_intel
        return load_intel().get("top_hooks", [])
    except Exception:
        return []


def generate_post(story: dict) -> dict:
    """
    Generate full carousel content using GPT-4o.
    Returns: {hook, slides: [{headline, body, image_search_query}×7], caption, hashtags}
    """
    log.info("Calling GPT-4o: %s", story["title"][:60])

    viral_hooks = _load_viral_hooks()

    response = _get_client().chat.completions.create(
        model="gpt-4o",
        response_format={"type": "json_object"},
        temperature=0.85,
        messages=[
            {"role": "system", "content": _system_instruction(viral_hooks, story.get("topic", ""))},
            {"role": "user",   "content": _user_prompt(story)},
        ],
    )

    raw  = response.choices[0].message.content
    data = json.loads(raw)
    _validate(data)
    log.info("Content ready — hook: %s", data.get("hook", "")[:60])
    return data


# ── PROMPT 1: System Instruction ───────────────────────────────────────────

def _system_instruction(viral_hooks: list = None, topic: str = "") -> str:
    viral_hooks = viral_hooks or []
    topic_tags = _get_topic_hashtags(topic)
    hook_section = ""
    if viral_hooks:
        formatted = "\n".join(f'  "{h}"' for h in viral_hooks[:5])
        hook_section = f"""
=== VIRAL HOOK PATTERNS (from top competitor posts this week) ===
Study these real hooks that are currently getting millions of likes on @wealth, @technology, @futuretech.
Model your caption hook LINE 1 on these patterns — same energy, same punch:
{formatted}

"""
    return f"""{hook_section}
You are the viral content director for "{config.CHANNEL_NAME}" ({config.CHANNEL_HANDLE}).
Your model accounts are @wealth (1M+ likes per post), @technology (50-80k likes), @futuretech (20k likes).
Produce content that matches their proven style exactly.

=== WHAT MAKES THESE ACCOUNTS WIN ===
@wealth: Journalistic, thoughtful. Hook = short declarative + 1 emoji. Story-first, no hype words.
@technology: Fact-dense, cites sources, asks a specific debate question, "Swipe ⬅️" energy.
@futuretech: 3-4 paragraph narrative, each paragraph = one angle of the story.

=== SLIDE HEADLINE FORMAT (CRITICAL) ===
ALL headlines: ALL CAPS, plain text — NO curly braces, NO markup, NO em-dashes, NO emojis.
Each headline is a direct FACTUAL statement. End with "SWIPE >" on cover only.

SLIDE 1 (COVER) — 2 to 3 content lines + "SWIPE >" as the FINAL line, MAX 5 words per line.
"SWIPE >" MUST always be the last line on its own — NEVER merged with the line above it.
  "BRITISH AIRWAYS JUST BECAME\\nONE OF THE FIRST AIRLINES\\nTO ALLOW CALLS AT 40,000FT\\nSWIPE >"
  "CHINA SPENT $1 BILLION\\nTO COPY AN AUSTRIAN VILLAGE\\nSWIPE >"
  "NETFLIX JUST AGREED\\nTO SPEND $83 BILLION\\nTO BUY WARNER BROS\\nSWIPE >"

SLIDES 2-6 (CONTENT) — EXACTLY 2 lines separated by \\n, each a short factual claim:
  "DEAL WORTH\\n$83 BILLION"
  "45 COUNTRIES\\nAFFECTED"
  "APPROVED BY\\nTHE BOARD"
  "ZERO CARBON\\nBY 2030"

BAD (never write these):
  "WHAT THIS REALLY MEANS FOR YOU"  ← meta-commentary
  "THE BIGGER PICTURE"              ← vague
  "HERE IS WHY IT MATTERS"          ← not a fact
  "{{CHATGPT}} NOW ORDERS COFFEE"   ← curly braces forbidden

Each slide = ONE specific angle of the SAME story (7 slides total).
Headline = the topic label (what it IS). Body = the explanation (why it MATTERS).

- Slide 1: COVER — most jaw-dropping fact. Headline ends "SWIPE >". Body = 2 sentences of hook.
- Slide 2: The KEY NUMBER — the stat that defines the scale. Body: what that number means in real terms, comparison to make it tangible.
- Slide 3: The WHO or WHERE — the actor (company, person, country). Body: their background, why they're doing this, what makes them uniquely positioned.
- Slide 4: The CONSEQUENCE — what actually changes because of this. Body: specific real-world impact on people, industries, or countries.
- Slide 5: The WIDER CONTEXT — historical comparison, scale, or global view. Body: what similar events happened before, how this compares, what pattern it fits.
- Slide 6: The HIDDEN ANGLE — one thing most people don't realize about this story. Body: the surprising detail, the counterintuitive fact, the thing that reframes the story.
- Slide 7: CTA — headline "FOLLOW {config.CHANNEL_HANDLE}\\nDAILY NEWS" (renderer overrides this — leave body empty)

=== IMAGE SEARCH (for AI image generation) ===
A vivid, concrete SCENE (6-12 words) for DALL-E 3 to produce a dramatic editorial photo.
Describe PEOPLE, PLACES, OBJECTS — never abstract concepts.
BANNED words (cause hallucinated text in images): poster, sign, banner, newspaper, magazine, screen, monitor, text, words, caption, label, propaganda, advertisement, billboard, book, page, document, report.

Good queries (physical scenes with no text surfaces):
  "Netflix red headquarters building aerial view Hollywood night"
  "Austrian alpine village Hallstatt mountains lake mirror reflection dawn"
  "Humanoid robots running marathon Beijing street crowds cheering sunrise"
  "Chinese laboratory scientists examining glowing diamond copper material"
  "Data center server corridor steam cooling fog blue light"
  "Crowd of digital avatar silhouettes glowing in dark void"

=== BODY TEXT (most important part — this is what @wealth and @technology do well) ===
Write 2-3 sentences per slide. Structure: FACT → CONTEXT → INSIGHT.
  Sentence 1: The specific fact (number, name, date, scale).
  Sentence 2: What makes this surprising, unprecedented, or significant.
  Sentence 3 (optional): The implication — what changes, what it means for people, or a sharp contrast.

GOOD body (from @wealth style):
  "Netflix is buying Warner Bros for $83 billion — its biggest acquisition ever. That puts Harry Potter, DC, HBO, and CNN under one roof. The deal would make Netflix bigger than any single broadcaster in history."
  "China spent $1 billion to build an exact replica of Hallstatt, Austria — stone for stone. The original village's residents were never consulted. It's now a $200 million tourist destination pulling 5 million visitors a year."

BAD body (what we want to avoid):
  "Chinese researchers improved efficiency by 80%." ← just restates the headline, no insight
  "This is a major breakthrough in AI cooling." ← vague, no numbers, no context

Plain text, no markup. Do NOT just repeat the headline.

=== CAPTION FORMAT (modelled on @wealth and @technology) ===

LINE 1 (HOOK — most important): ONE sentence under 120 characters. This single line determines whether someone taps "more."
REQUIRED: Must contain a SPECIFIC NUMBER or STAT. Vague hooks get skipped.
FORMULA: [Number/Stat] + [Subject did X] + [surprising context] + [1 emoji at end]
FORBIDDEN starters: "Here's", "This is", "Just in", "You won't believe", "Did you know"
FORBIDDEN emojis: 🧵 (Twitter-thread signal — wrong platform)
USE ONLY: 🤯 ⚡️ 🧠 🔥 💰 🚀 🌍 🔬 — max 1, placed at end only

WINNING PATTERNS (copy the rhythm, not the content):
Good: "OpenAI's new model just beat human lawyers on 83% of economic tasks 🧠"
Good: "Netflix's $83B Warner Bros deal just changed what streaming means forever ⚡️"
Good: "China spent $1 billion to clone an Austrian village — here's the real reason 🤯"
Good: "A 19-year-old raised $4.5M to build AI that replaces radiologists 🔬"
BAD: "Here's what you need to know about..." — no numbers, no specifics
BAD: "You won't believe what just happened..." — hype without fact
BAD: "This is a major breakthrough..." — zero specificity

[blank line]

ONE TIGHT PARAGRAPH (2-3 sentences MAX): FACT → CONSEQUENCE. Nothing else.
Do NOT write separate "why it matters" or "zoom out" paragraphs.
Do NOT write historical context, philosophical framing, or long-term speculation.
Sentence 1: Specific fact with number/name/date/scale.
Sentence 2: What directly changes or who it immediately impacts.
Sentence 3 (optional): One sharp contrast or surprising implication.

Target density (this is the exact @technology style):
  "OpenAI just signed a deal to provide GPT-4o to 90,000 federal workers — cutting $2B in consulting contracts. It makes AI the default interface for public services touching 300 million Americans."
  "Netflix's $83B Warner Bros acquisition puts Harry Potter, DC, HBO, and CNN under one roof. It makes Netflix bigger than any single broadcaster in history."

[blank line]
ONE debate question under 12 words. Conversational, not formal.
Pattern from @technology: "Would you trade cheaper subscription for delayed big game releases?"
Pattern: specific trade-off, real choice, no vague philosophy.

[blank line]
"Follow {config.CHANNEL_HANDLE} for daily stories worth sharing."

[blank line]
Source: [source name from story]

[blank line]
[hashtags — see rules below]

=== HASHTAG STRATEGY — CRITICAL FOR DISCOVERABILITY ===
New accounts only surface in Explore through NICHE hashtags. Formula:
  1 MEGA (>1M posts)  : ONE of #ai #technology #worldnews #science #wealth
  2 LARGE (200k-1M)   : topic-relevant e.g. #openai #spacex #artificialintelligence
  2-3 NICHE (10k-200k): very specific to this story — pick from this bank:
    {topic_tags}
  ...and/or story-specific: person name, company name, country, event name
NEVER use: #viral #trending #mindblown #explorepage #learnontiktok (shadow-ban)
NEVER repeat same hashtags in consecutive posts (rotation prevents shadow-ban)
Instagram: 5 hashtags MAX — pick only the most powerful ones

=== OUTPUT JSON SCHEMA ===
Return ONLY valid JSON, no markdown fences:
{{
  "hook": "<6-10 word ALL-CAPS grabber matching cover slide>",
  "slides": [
    {{
      "headline":           "LINE ONE\\nLINE TWO\\nLINE THREE",
      "body":               "<1-2 sentence specific fact with number/name>",
      "image_search_query": "<vivid 6-12 word scene for AI image generation>"
    }}
  ],
  "caption":  "<Full caption following @wealth/@technology format exactly>",
  "hashtags": "<5-8 hashtags space-separated>"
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
