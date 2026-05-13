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

# ── Topic-specific hashtag banks (mega + mid + niche tiers) ─────────────────
TOPIC_HASHTAGS = {
    "artificial intelligence": [
        # mega (>1M)
        "#ai", "#technology", "#innovation",
        # mid (200k-1M)
        "#artificialintelligence", "#machinelearning", "#openai", "#chatgpt", "#deeplearning",
        # niche (10k-200k)
        "#llm", "#airesearch", "#generativeai", "#aitools", "#neuralnetwork",
        "#aiagents", "#gpt4", "#aifuture", "#promptengineering",
    ],
    "big tech": [
        "#technology", "#tech", "#innovation",
        "#bigtech", "#siliconvalley", "#techgiant", "#techindustry", "#startup",
        "#techleader", "#digitaltransformation", "#techworld", "#businesstech",
        "#techmogul", "#disruptivetech", "#techstartup",
    ],
    "technology": [
        "#technology", "#tech", "#innovation",
        "#techinnovation", "#futuretech", "#techstartup", "#emergingtech", "#digital",
        "#disruptivetech", "#techtrends", "#techworld", "#digitalnews",
        "#techupdates", "#technologynews", "#gadgets",
    ],
    "investments": [
        "#investing", "#startup", "#money",
        "#venturecapital", "#angelinvestor", "#seriesA", "#techfunding", "#unicornstartup",
        "#startupfunding", "#vc", "#privateequity", "#investorlife",
        "#startuplife", "#fundraising", "#businessgrowth",
    ],
    "Indian startups": [
        "#india", "#startup", "#innovation",
        "#indianstartup", "#indiantech", "#bangaloretech", "#mumbaitech", "#indiaunicorn",
        "#makeinindia", "#indianentrepreneur", "#indiastartupecosystem",
        "#startupindia", "#techinindia", "#indiastartup",
    ],
    "Indian AI": [
        "#india", "#ai", "#technology",
        "#indiaai", "#aiindia", "#indianai", "#bengaluruai", "#airesearchindia",
        "#indiatechstartup", "#iit", "#indiantech", "#aiinindia",
        "#indiatechnology", "#indiastartup", "#techinindia",
    ],
    "geopolitics": [
        "#worldnews", "#politics", "#news",
        "#worldpolitics", "#geopolitics", "#internationalnews", "#globalaffairs", "#foreignpolicy",
        "#breaking", "#currentevents", "#globalnews",
        "#worldaffairs", "#politicsnews", "#geopolitical",
    ],
    "science breakthrough": [
        "#science", "#space", "#technology",
        "#sciencebreakthrough", "#newdiscovery", "#scientificresearch", "#spaceexploration", "#nasa",
        "#quantumcomputing", "#biotechnology", "#physics", "#sciencenews",
        "#scientificdiscovery", "#astrophysics", "#biology",
    ],
    "wealth and money": [
        "#money", "#wealth", "#investing",
        "#wealthmanagement", "#financialfreedom", "#investing101", "#stockmarket", "#passiveincome",
        "#richlife", "#billionaire", "#personalfinance",
        "#financenews", "#wealthbuilding", "#moneymakers",
    ],
    "nature and environment": [
        "#nature", "#wildlife", "#environment",
        "#naturephotography", "#wildlifephotography", "#environmentalscience", "#climateaction", "#conservation",
        "#earthday", "#savetheplanet", "#ecofriendly",
        "#naturelover", "#climatechange", "#biodiversity",
    ],
    "viral story": [
        "#viral", "#worldnews", "#breaking",
        "#breakingnews", "#unexpected", "#worldnewstoday", "#viralstory", "#interestingfacts",
        "#trending", "#mindblowing", "#mustwatch",
        "#shockingfacts", "#viralcontent", "#incrediblenews",
    ],
    "history and facts": [
        "#history", "#facts", "#didyouknow",
        "#historyfacts", "#historylovers", "#ancienthistory", "#historicfacts", "#interestinghistory",
        "#learnhistory", "#historygeek", "#todayinhistory",
        "#factsoftheday", "#amazingfacts", "#historybuff",
    ],
}


def _get_topic_hashtags(topic: str) -> str:
    topic_lower = topic.lower()
    for key, tags in TOPIC_HASHTAGS.items():
        if key in topic_lower or topic_lower in key:
            return " ".join(tags)
    for key, tags in TOPIC_HASHTAGS.items():
        if any(word in topic_lower for word in key.split()):
            return " ".join(tags)
    return "#ai #technology #innovation #techinnovation #airesearch #futuretech #aitools #techworld #machinelearning #artificialintelligence #openai #deeplearning #generativeai #llm #aiagents"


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


def _load_competitor_context() -> str:
    """Load top competitor post snippets to inject as style examples."""
    try:
        from modules.viral_scraper import load_intel
        intel = load_intel()
        top_posts = intel.get("top_posts", [])[:6]
        if not top_posts:
            return ""
        lines = []
        for p in top_posts:
            acc   = p.get("account", "")
            cap   = (p.get("caption") or "").strip()[:120]
            likes = p.get("likes", 0)
            if acc and cap:
                lines.append(f'@{acc} ({likes:,} likes): "{cap}"')
        return "\n".join(lines)
    except Exception:
        return ""


def generate_post(story: dict) -> dict:
    """
    Generate full carousel content using GPT-4o.
    Returns: {hook, slides: [{headline, body, image_search_query}×7], caption, hashtags}
    """
    log.info("Calling GPT-4o: %s", story["title"][:60])

    viral_hooks        = _load_viral_hooks()
    competitor_context = _load_competitor_context()

    response = _get_client().chat.completions.create(
        model="gpt-4o",
        response_format={"type": "json_object"},
        temperature=0.85,
        messages=[
            {"role": "system", "content": _system_instruction(
                viral_hooks, story.get("topic", ""), competitor_context)},
            {"role": "user",   "content": _user_prompt(story)},
        ],
    )

    raw  = response.choices[0].message.content
    data = json.loads(raw)
    _validate(data)
    log.info("Content ready — hook: %s", data.get("hook", "")[:60])
    return data


# ── PROMPT 1: System Instruction ───────────────────────────────────────────

def _system_instruction(viral_hooks: list = None, topic: str = "",
                        competitor_context: str = "") -> str:
    viral_hooks = viral_hooks or []
    topic_tags  = _get_topic_hashtags(topic)

    hook_section = ""
    if viral_hooks:
        formatted = "\n".join(f'  "{h}"' for h in viral_hooks[:5])
        hook_section = f"""
=== VIRAL HOOK PATTERNS (from top competitor posts this week) ===
These real hooks are getting 50k-500k likes RIGHT NOW on competitor accounts.
Model your cover headline AND caption hook on these patterns — same energy, same urgency:
{formatted}

"""

    competitor_section = ""
    if competitor_context:
        competitor_section = f"""
=== TOP PERFORMING COMPETITOR POSTS (real data from this week) ===
Study what's working in our niche right now. Notice: specific numbers, emotional hooks, short punchy lines:
{competitor_context}

KEY PATTERNS from high-performing posts above:
- Hooks that name a company + action + number outperform generic statements 3x
- "Comment [keyword] below" lines drive algorithmic distribution
- Short paragraphs (1-2 sentences) outperform long ones
- Questions at the end get 4x more comments than statements

"""

    return f"""{hook_section}{competitor_section}
You are the viral content director for "{config.CHANNEL_NAME}" ({config.CHANNEL_HANDLE}).
Your model accounts are @wealth (1M+ likes per post), @technology (50-80k likes), @futuretech (20k likes).
Produce content that matches their proven style exactly.

=== WHAT MAKES THESE ACCOUNTS WIN ===
@wealth: Journalistic, thoughtful. Hook = short declarative + 1 emoji. Story-first, no hype words.
@technology: Fact-dense, cites sources, asks a specific debate question, "Swipe ⬅️" energy.
@futuretech: 3-4 paragraph narrative, each paragraph = one angle of the story.

=== SLIDE 1 (COVER) — SHOCK FORMULA ===
The cover headline is the single most important element. It must STOP the scroll.
FORMULA for maximum shock: [ENTITY] JUST [UNPRECEDENTED ACTION] — pick the most jaw-dropping angle.
If money involved: lead with the number. If it's a change: lead with the scale. If it's a person: name them.

COVER headline: 2-3 content lines + "SWIPE >" as the LAST standalone line, MAX 5 words per line.
SHOCK EXAMPLES (study the urgency and specificity):
  "OPENAI JUST BUILT\\nAN AI THAT PASSES\\nMED SCHOOL EXAMS\\nSWIPE >"
  "CHINA SPENT $1 BILLION\\nTO COPY AN AUSTRIAN VILLAGE\\nSWIPE >"
  "NETFLIX JUST AGREED\\nTO SPEND $83 BILLION\\nTO BUY WARNER BROS\\nSWIPE >"
  "A 19-YEAR-OLD\\nJUST RAISED $4.5M\\nTO REPLACE DOCTORS\\nSWIPE >"

BAD covers (do NOT write these):
  "THE FUTURE OF AI" — vague, no shock
  "WHAT THIS MEANS" — meta-commentary, no fact
  "BIG NEWS TODAY" — zero specificity

=== SLIDES 2-6 (CONTENT) ===
ALL headlines: ALL CAPS, plain text — NO curly braces, NO markup, NO em-dashes, NO emojis.
EXACTLY 2 lines separated by \\n, each a short factual claim:
  "DEAL WORTH\\n$83 BILLION"
  "45 COUNTRIES\\nAFFECTED"

Each slide = ONE specific angle of the SAME story (7 slides total):
- Slide 1: COVER — most jaw-dropping fact (shock formula above)
- Slide 2: The KEY NUMBER — the stat that defines the scale. Body: what that number means in real terms.
- Slide 3: The WHO or WHERE — the actor (company, person, country). Body: their background and motive.
- Slide 4: The CONSEQUENCE — what actually changes. Body: specific real-world impact on people/industries.
- Slide 5: The WIDER CONTEXT — historical comparison or global view. Body: what pattern this fits.
- Slide 6: The HIDDEN ANGLE — one thing most people don't realize. Body: the counterintuitive fact.
- Slide 7: CTA — headline "FOLLOW {config.CHANNEL_HANDLE}\\nDAILY NEWS" (leave body empty)

=== IMAGE SEARCH (for AI image generation) ===
A vivid, concrete SCENE (6-12 words) for DALL-E 3. Describe PEOPLE, PLACES, OBJECTS — never abstractions.
BANNED words (cause hallucinated text): poster, sign, banner, newspaper, magazine, screen, monitor, text, words, caption, label, billboard, book, document, report.

Good: "Netflix red headquarters aerial view Hollywood night dramatic", "Humanoid robots running marathon Beijing crowds cheering"

=== BODY TEXT ===
Write 2-3 sentences per slide. Structure: FACT → CONTEXT → INSIGHT.
GOOD: "Netflix is buying Warner Bros for $83B — its biggest acquisition ever. That puts Harry Potter, DC, HBO, and CNN under one roof. It makes Netflix bigger than any single broadcaster in history."
BAD: "This is a major breakthrough." — vague, no numbers, no context.
Plain text, no markup. Do NOT repeat the headline.

=== CAPTION FORMAT — CRITICAL FOR GROWTH ===

LINE 1 (HOOK): ONE sentence under 120 characters. Must contain a SPECIFIC NUMBER or STAT.
FORMULA: [Number/Stat] + [Subject did X] + [surprising context] + [1 emoji at end]
FORBIDDEN starters: "Here's", "This is", "Just in", "You won't believe", "Did you know"
USE ONLY: 🤯 ⚡️ 🧠 🔥 💰 🚀 🌍 🔬 — max 1 emoji, at end only

WINNING HOOKS:
  "OpenAI's model just beat human lawyers on 83% of economic tasks 🧠"
  "China spent $1 billion to clone an Austrian village — here's why 🤯"
  "A 19-year-old raised $4.5M to build AI that replaces radiologists 🔬"

[blank line]

ONE TIGHT PARAGRAPH (2-3 sentences MAX): FACT → CONSEQUENCE.
Sentence 1: Specific fact with number/name/date/scale.
Sentence 2: What directly changes or who it impacts.
Sentence 3 (optional): One sharp contrast or surprising implication.

[blank line]
ONE debate question under 12 words. Specific trade-off, real choice, not vague philosophy.
Example: "Would you trust an AI doctor over a human one?"

[blank line]
COMMENT CTA (mandatory — drives algorithmic distribution):
Pick the keyword most relevant to this story's topic:
  AI stories     → Comment "AI" below 👇
  Tech stories   → Comment "TECH" below 👇
  Money stories  → Comment "MONEY" below 👇
  Science stories→ Comment "SCIENCE" below 👇
  World news     → Comment "NEWS" below 👇
Write it exactly as: Comment "[KEYWORD]" below for the full breakdown 👇

[blank line]
"Follow {config.CHANNEL_HANDLE} for daily stories worth sharing."

[blank line]
Source: [source name from story]

[blank line]
[hashtags]

=== HASHTAG STRATEGY — 15-20 HASHTAGS FOR MAXIMUM REACH ===
New accounts surface in Explore ONLY through hashtags. Use the full formula:
  3 MEGA (>1M posts)   : broad category e.g. #ai #technology #innovation
  5 MID (200k-1M)      : topic-specific e.g. #openai #artificialintelligence
  7+ NICHE (10k-200k)  : very specific to this story — from this bank:
    {topic_tags}
  ...add story-specific: person name, company name, country, event
NEVER use: #mindblown #explorepage #learnontiktok (shadow-ban triggers)
ROTATE hashtags — never repeat the same set in consecutive posts

=== OUTPUT JSON SCHEMA ===
Return ONLY valid JSON, no markdown fences:
{{
  "hook": "<6-10 word ALL-CAPS grabber matching cover slide>",
  "slides": [
    {{
      "headline":           "LINE ONE\\nLINE TWO\\nLINE THREE",
      "body":               "<2-3 sentence specific fact with number/name/insight>",
      "image_search_query": "<vivid 6-12 word scene for AI image generation>"
    }}
  ],
  "caption":  "<Full caption following format above — hook + paragraph + question + CTA + follow + source>",
  "hashtags": "<15-20 hashtags space-separated, 3 mega + 5 mid + 7+ niche>"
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
