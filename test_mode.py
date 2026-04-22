"""
Smart Content Hub – OFFLINE TEST MODE
=======================================
Tests the ENTIRE pipeline using mock data.

API usage:
  [FREE]   Unsplash: 5 photo downloads (FREE — 50/hour, never costs money)
  [SKIPPED] Gemini, NewsAPI, Instagram, imgbb — zero calls

Usage:
  python test_mode.py             # Full test with REAL Unsplash photos
  python test_mode.py --no-images # Skip Unsplash, use gradient backgrounds
  python test_mode.py --slack     # Also sends ONE Slack test message
  python test_mode.py --open      # Opens output folder when done (Windows)
  python test_mode.py --topic ev  # Test with an electric vehicles story
"""

import sys
import argparse
import logging
import subprocess
from datetime import datetime
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)

import config
import modules.logger as db


# ── Mock Stories — one per topic so you can preview any category ───────────

MOCK_STORIES = {

    "ai": {
        "story": {
            "title":            "Google DeepMind Releases Gemini 2.0 Ultra with Record-Breaking Benchmark Scores",
            "summary":          "Google DeepMind unveiled Gemini 2.0 Ultra, outperforming GPT-4o on 30 of 32 benchmarks.",
            "source":           "TechCrunch (MOCK)",
            "url":              "https://example.com",
            "topic":            "artificial intelligence",
            "trending_keyword": "Gemini 2.0 Ultra",
            "trending_traffic": "1,200,000",
        },
        "post": {
            "hook": "GOOGLE AI JUST BEAT EVERY MODEL ON EARTH",
            "slides": [
                {
                    "category":           "AI NEWS",
                    "headline":           "GOOGLE AI\n{JUST BEAT}\nEVERY MODEL",
                    "body":               "Google DeepMind's Gemini 2.0 Ultra tops 30 of 32 global AI benchmarks. No single model has ever dominated this many tests at once.",
                    "image_search_query": "artificial intelligence robot neural network glowing",
                },
                {
                    "category":           "THE NUMBER",
                    "headline":           "SCORES IN\n{TOP 92%}\nOF ALL TESTS",
                    "body":               "Gemini 2.0 Ultra hit 92.3% on MMLU — the hardest AI knowledge benchmark. It beats PhD-level scientists in biology, chemistry and physics.",
                    "image_search_query": "data center server room blue glowing lights",
                },
                {
                    "category":           "WHO DID IT",
                    "headline":           "{GOOGLE DEEPMIND}\nDROPPED THE\nBIGGEST BOMB",
                    "body":               "DeepMind, based in London, is Google's elite AI division. They built Gemini 2.0 Ultra with a team of 1,000+ researchers over 18 months.",
                    "image_search_query": "google headquarters london office building modern",
                },
                {
                    "category":           "THE IMPACT",
                    "headline":           "YOUR GMAIL\n{GETS SMARTER}\nOVERNIGHT",
                    "body":               "Google is rolling this into Search, Gmail, Docs and Android immediately. 3 billion people will have PhD-level AI in their pocket.",
                    "image_search_query": "person smartphone technology app futuristic interface",
                },
                {
                    "category":           "GLOBAL VIEW",
                    "headline":           "{3 BILLION}\nPEOPLE WILL\nFEEL THIS",
                    "body":               "Gemini 2.0 Ultra rolls into Android, making it the most widely deployed advanced AI in history. Every Google product gets smarter simultaneously.",
                    "image_search_query": "global network earth connections technology satellite",
                },
                {
                    "category":           "DID YOU KNOW",
                    "headline":           "OPENAI SPENT\n{$100M}\nTO TRAIN GPT-4",
                    "body":               "Google trained Gemini Ultra for an estimated $191 million. The AI arms race is now the most expensive R&D competition in human history.",
                    "image_search_query": "money finance investment technology growth chart",
                },
                {
                    "category":           "FOLLOW US",
                    "headline":           "FOLLOW FOR\n{DAILY AI}\nAND TECH NEWS",
                    "body":               "Follow @smart.contenthub for daily AI, tech and world news. Save this post. Share it with someone who needs to know.",
                    "image_search_query": "futuristic city skyline neon lights night",
                },
            ],
            "caption":  "Google just changed the AI game AGAIN.\n\nGemini 2.0 Ultra beats GPT-4o on 30 out of 32 benchmark tests. No AI model has ever held this many records at once.\n\nThis is coming to every Google product you use daily. What changes first?\n\nSources: Google Blog, TechCrunch\n\nWhich industry do you think gets transformed first?",
            "hashtags": "#ai #google #gemini #artificialintelligence #technology #future #machinelearning #tech #innovation #aitools #gemini2 #aifuture #techinsights #smartcontenthub #airevolution #deeplearning #futureofwork #technews #aibusiness #googleai #deepmind #aibreakthrough #techtrends #aiworld #llm #gpt #aipowered #techupdates #aitoday #smarttech",
        },
    },

    "ev": {
        "story": {
            "title":            "Tesla Unveils Model Y Refresh with 400-Mile Range and Faster Charging",
            "summary":          "Tesla has announced a refreshed Model Y with a 400-mile EPA range, 350kW charging, and a redesigned interior with a rear display.",
            "source":           "Electrek (MOCK)",
            "url":              "https://example.com",
            "topic":            "technology",
            "trending_keyword": "Tesla Model Y 2026",
            "trending_traffic": "850,000",
        },
        "post": {
            "hook": "TESLA JUST MADE EVERY OTHER EV OBSOLETE",
            "slides": [
                {
                    "category":           "JUST IN",
                    "headline":           "TESLA JUST MADE\n{EVERY EV}\nOBSOLETE",
                    "body":               "Tesla dropped the biggest Model Y update ever. 400-mile range, 350kW charging, redesigned interior. One car now outsells most entire brands.",
                    "image_search_query": "Tesla electric car driving highway sunset",
                },
                {
                    "category":           "THE RANGE",
                    "headline":           "{400 MILES}\nON A SINGLE\nCHARGE",
                    "body":               "400 miles means New York to Boston and back without stopping. The 350kW charging adds 200 miles in just 15 minutes flat.",
                    "image_search_query": "electric vehicle charging station fast charger night",
                },
                {
                    "category":           "THE PRICE",
                    "headline":           "SAME PRICE\nAS A {TOYOTA}\nRAV4",
                    "body":               "At $43,990 before the $7,500 federal tax credit, it undercuts most comparable gas SUVs on total 5-year ownership cost.",
                    "image_search_query": "electric car interior luxury dashboard technology screen",
                },
                {
                    "category":           "THE SHIFT",
                    "headline":           "GAS CARS\n{ARE DYING}\nFAST",
                    "body":               "EV sales hit 18% of all new cars globally in 2025, up from just 4% in 2020. Legacy automakers are losing billions trying to catch up.",
                    "image_search_query": "electric vehicles city road traffic sustainable future",
                },
                {
                    "category":           "GLOBAL SHIFT",
                    "headline":           "{1 IN 5}\nNEW CARS\nNOW ELECTRIC",
                    "body":               "EV sales hit 18% of all new cars globally in 2025, up from just 4% in 2020. Legacy automakers are losing billions trying to catch up.",
                    "image_search_query": "electric vehicles city road traffic sustainable future",
                },
                {
                    "category":           "DID YOU KNOW",
                    "headline":           "TESLA MADE\n{$0 IN ADS}\nEVER",
                    "body":               "Tesla has never run a traditional ad campaign. Yet it's the world's most recognized EV brand — entirely through product launches and social media.",
                    "image_search_query": "tesla showroom modern design minimalist interior",
                },
                {
                    "category":           "FOLLOW US",
                    "headline":           "FOLLOW FOR\n{DAILY TECH}\nNEWS",
                    "body":               "Follow @smart.contenthub for daily AI, tech and world news. Save this post.",
                    "image_search_query": "sunset highway road electric car clean energy",
                },
            ],
            "caption":  "Tesla just raised the bar — again.\n\nThe refreshed Model Y gets 400 miles of range, 350kW charging, and a completely redesigned interior with a rear entertainment display.\n\nAt $43,990 before the $7,500 federal tax credit, this is now cheaper to own over 5 years than most comparable gas SUVs when you factor in fuel savings.\n\nThe EV tipping point is here. Will you make the switch?\n\nSources: Tesla, Electrek, EPA\n\nWhat's the ONE thing stopping you from going electric?",
            "hashtags": "#tesla #electricvehicle #ev #teslamodely #electriccar #sustainability #cleanenergy #technology #future #innovation #evlife #teslaowners #electricmobility #greentech #carbonfree #netzero #cleantech #evcharging #smartcontenthub #technews #futureofmobility #teslafamily #evrevolution #electricfuture #greenenergy #tesla2026 #modely #evtravel #sustainableliving #teslalife",
        },
    },

    "geopolitics": {
        "story": {
            "title":            "US and EU Announce Landmark AI Safety Treaty at G7 Summit",
            "summary":          "The G7 nations have signed a binding AI Safety Treaty, establishing international red lines on autonomous weapons and mandatory incident reporting.",
            "source":           "Reuters (MOCK)",
            "url":              "https://example.com",
            "topic":            "geopolitics",
            "trending_keyword": "G7 AI Treaty",
            "trending_traffic": "620,000",
        },
        "post": {
            "hook": "G7 JUST SIGNED THE WORLD'S FIRST AI SAFETY TREATY",
            "slides": [
                {
                    "category":           "BREAKING",
                    "headline":           "G7 SIGNED THE\n{WORLD'S FIRST}\nAI TREATY",
                    "body":               "The US, EU, UK, Japan and Canada signed a binding AI Safety Treaty banning autonomous weapons and mandating 72-hour incident reporting.",
                    "image_search_query": "G7 world leaders summit conference diplomacy flags",
                },
                {
                    "category":           "BANNED",
                    "headline":           "{AUTONOMOUS}\nWEAPONS BANNED\nGLOBALLY",
                    "body":               "No AI system can now make life-or-death military decisions without human approval in G7 nations. Violators face trade sanctions within 18 months.",
                    "image_search_query": "military technology drone surveillance aerial defense",
                },
                {
                    "category":           "THE FINE",
                    "headline":           "{6% OF REVENUE}\nFINE FOR\nAI VIOLATIONS",
                    "body":               "Every AI firm in G7 nations must file safety reports with a new international body. Fines are larger than GDPR — up to 6% of global revenue.",
                    "image_search_query": "government law contract signing business regulation",
                },
                {
                    "category":           "THE DIVIDE",
                    "headline":           "CHINA AND RUSSIA\n{REFUSED}\nTO SIGN",
                    "body":               "Two of the world's largest AI powers rejected the treaty entirely. This splits the world into two AI blocs for the first time since the Cold War.",
                    "image_search_query": "world map geopolitics global politics divide night",
                },
                {
                    "category":           "LONG TERM",
                    "headline":           "THIS SETS UP\n{THE NEXT}\n50 YEARS",
                    "body":               "The AI bloc split mirrors the nuclear era: two superpowers, two systems, zero common rules. The consequences will outlast every current world leader.",
                    "image_search_query": "cold war history political divide newspaper archive",
                },
                {
                    "category":           "DID YOU KNOW",
                    "headline":           "THE EU ALREADY\n{FINED META}\n$1.3 BILLION",
                    "body":               "Before AI treaties, the EU's GDPR fined Meta $1.3B in 2023 for data transfers. The new AI framework gives regulators even more power.",
                    "image_search_query": "european union parliament building brussels architecture",
                },
                {
                    "category":           "FOLLOW US",
                    "headline":           "FOLLOW FOR\n{WORLD NEWS}\nDAILY",
                    "body":               "Follow @smart.contenthub for daily AI, tech and world news. Share this with someone interested in global affairs.",
                    "image_search_query": "globe earth night city lights aerial view",
                },
            ],
            "caption":  "The world just changed.\n\nThe G7 nations signed a landmark AI Safety Treaty that bans autonomous lethal weapons and requires mandatory incident reporting within 72 hours.\n\nChina and Russia refused to sign — setting up the most significant geopolitical divide since the Cold War. Every AI company operating in G7 nations now faces GDPR-style global regulation.\n\nIs this the right move, or will it just push dangerous AI development underground?\n\nSources: Reuters, BBC, EU Commission\n\nDo you think global AI regulation will actually work?",
            "hashtags": "#geopolitics #ai #g7 #worldnews #artificialintelligence #international #politics #diplomacy #technology #future #aisafety #globalpolitics #worldaffairs #smartcontenthub #internationalnews #regulation #aitreaty #nationalsecurity #globaltech #foreignpolicy #unitednations #aigovernance #techpolicy #worldorder #geopol #ailaw #bigtech #airegulation #geopoliticalnews #futureofai",
        },
    },

}


# ── Test Runner ────────────────────────────────────────────────────────────

def run_test(topic_key: str = "ai", use_images: bool = True,
             test_slack: bool = False, open_output: bool = False):

    topic_data = MOCK_STORIES.get(topic_key, MOCK_STORIES["ai"])
    MOCK_STORY = topic_data["story"]
    MOCK_POST  = topic_data["post"]

    sep = "=" * 62
    print(f"\n{sep}")
    print(f"  Smart Content Hub — OFFLINE TEST (topic: {topic_key.upper()})")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(sep)

    db.init_db()
    log.info("[1/5] Database OK: %s", config.DB_PATH)

    log.info("[2/5] Mock story: %s", MOCK_STORY["title"][:65])
    log.info("      Topic   : %s | Trending: '%s'", MOCK_STORY["topic"], MOCK_STORY.get("trending_keyword", "N/A"))

    log.info("[3/5] Mock AI content — %d slides:", len(MOCK_POST["slides"]))
    for i, slide in enumerate(MOCK_POST["slides"], 1):
        log.info("      Slide %d: %s", i, slide["headline"][:55])

    # ── Image rendering ────────────────────────────────────────────────────
    log.info("[4/5] Rendering carousel images...")
    if use_images:
        log.info("      Using REAL Unsplash photos (free — 5 calls only)")
    else:
        log.info("      Using gradient backgrounds (--no-images flag set)")

    from modules.image_renderer import render_slide, fetch_unsplash_image
    theme   = config.get_theme(MOCK_STORY["topic"])
    out_dir = config.OUTPUT_DIR / f"test_{topic_key}"
    out_dir.mkdir(parents=True, exist_ok=True)
    slides  = MOCK_POST["slides"]
    total   = len(slides)
    saved   = []

    for i, slide in enumerate(slides):
        bg_path = None

        if use_images:
            # Use real Unsplash — completely FREE, 50 requests/hour limit
            bg_path = fetch_unsplash_image(
                search_query=slide["image_search_query"],
                output_path=out_dir / f"bg_{i+1:02d}.jpg",
            )
            if bg_path:
                log.info("      Slide %d: Unsplash photo downloaded", i+1)
            else:
                log.info("      Slide %d: Unsplash failed, using gradient", i+1)

        img  = render_slide(
            slide_index=i,
            total_slides=total,
            headline=slide["headline"],
            body=slide["body"],
            topic=MOCK_STORY["topic"],
            theme=theme,
            bg_image_path=bg_path,
            is_cover=(i == 0),
            category=slide.get("category", ""),
        )
        path = out_dir / f"slide_{i+1:02d}.png"
        img.save(str(path), "PNG")
        saved.append(path)
        log.info("      Saved: %s (%d KB)", path.name, path.stat().st_size // 1024)

    # ── DB log ─────────────────────────────────────────────────────────────
    log.info("[5/5] Logging to database...")
    post_id = db.log_post(
        topic=MOCK_STORY["topic"],
        headline=MOCK_STORY["title"],
        news_url=MOCK_STORY["url"],
        caption=MOCK_POST["caption"],
    )
    db.update_post_status(post_id, "test_mode")

    # ── Optional Slack ─────────────────────────────────────────────────────
    if test_slack:
        log.info("")
        log.info("[SLACK] Sending test message to %s ...", config.SLACK_CHANNEL)
        try:
            from modules.slack_notifier import send_post_notification
            send_post_notification(MOCK_STORY, "https://www.instagram.com/p/TEST_MODE/", slide_count=total)
            log.info("[SLACK] Sent! Check your Slack channel.")
        except Exception as exc:
            log.error("[SLACK] Failed: %s", exc)

    # ── Summary ────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("  TEST COMPLETE!")
    print(sep)
    print(f"\n  Output folder: {out_dir}")
    print(f"  Slides:")
    for p in saved:
        print(f"    {p.name}  ({p.stat().st_size // 1024} KB)")

    api_calls = len(slides) if use_images else 0
    print(f"""
  API calls used:
    Unsplash : {api_calls} (free — limit is 50/hour)
    Gemini   : 0 (saved)
    NewsAPI  : 0 (saved)
    Instagram: 0 (saved)

  Available test topics:
    python test_mode.py --topic ai           (default)
    python test_mode.py --topic ev           (electric vehicles)
    python test_mode.py --topic geopolitics  (world news)
""")

    if open_output and sys.platform == "win32":
        subprocess.Popen(f'explorer "{out_dir}"')

    return True


# ── Entry Point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Smart Content Hub — offline test")
    parser.add_argument("--topic",      default="ai", choices=["ai", "ev", "geopolitics"],
                        help="Which mock story to test (default: ai)")
    parser.add_argument("--no-images",  action="store_true", help="Use gradients instead of Unsplash")
    parser.add_argument("--slack",      action="store_true", help="Send ONE Slack test message")
    parser.add_argument("--open",       action="store_true", help="Open output folder when done")
    args = parser.parse_args()

    success = run_test(
        topic_key=args.topic,
        use_images=not args.no_images,
        test_slack=args.slack,
        open_output=args.open,
    )
    sys.exit(0 if success else 1)
