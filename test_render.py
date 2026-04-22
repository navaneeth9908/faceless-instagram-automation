"""
Quick test: renders sample carousel slides WITHOUT needing any API keys.
Run: python test_render.py
Check the output/ folder for the generated images.
"""
import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pathlib import Path
from modules.image_renderer import render_carousel

# ── Sample post data (simulating what GPT-4o-mini would return) ────────────
SAMPLE_POST = {
    "hook": "MICROSOFT INVESTS $10 BILLION IN JAPAN AI HUB",
    "slides": [
        {
            "headline": "MICROSOFT INVESTS $10 BILLION IN JAPAN AI HUB",
            "body": (
                "Microsoft is making its biggest single-country AI bet ever. "
                "$10 billion over 4 years to build data centers and train 1 million engineers. "
                "This is a seismic shift in the global AI race."
            ),
        },
        {
            "headline": "KEY FACT: THE SCALE IS UNPRECEDENTED",
            "body": (
                "Japan will get 3 new hyper-scale data centers with next-gen NVIDIA GPUs. "
                "Partners include SoftBank and Sakura Internet — Japan's biggest cloud player. "
                "Computing capacity will grow 300% by 2027."
            ),
        },
        {
            "headline": "WHAT THIS REALLY MEANS",
            "body": (
                "By keeping AI data inside Japan, Microsoft aligns with strict local data laws "
                "and wins trust from enterprise and government clients. "
                "This positions Japan as a sovereign AI powerhouse."
            ),
        },
        {
            "headline": "THE BIGGER PICTURE",
            "body": (
                "As the US-China AI rivalry intensifies, Japan becomes a critical neutral hub. "
                "This deal could spark $50B+ in follow-on investment from other tech giants. "
                "Asia's AI future is being written right now."
            ),
        },
        {
            "headline": "FOLLOW FOR DAILY AI & TECH INSIGHTS",
            "body": (
                "Follow @smart.contenthub for the latest in AI, tech & world news every day. "
                "Save this post to come back to it later. "
                "Share it with someone who needs to know this."
            ),
        },
    ],
    "caption": "Test caption",
    "hashtags": "#ai #technology #microsoft #japan #future",
}

SAMPLE_STORY = {
    "title": "Microsoft Invests $10 Billion in Japan AI Infrastructure",
    "topic": "artificial intelligence",
    "source": "Reuters",
    "url": "https://example.com",
    "summary": "Microsoft is investing $10 billion to expand AI infrastructure in Japan.",
}

if __name__ == "__main__":
    out_dir = Path("output") / "test_render"
    print(f"\n  Rendering 5 sample slides to {out_dir}/ ...\n")
    paths = render_carousel(SAMPLE_POST, SAMPLE_STORY, out_dir)
    print(f"\n  Done! Open these files to preview:")
    for p in paths:
        print(f"    {p}")
    print()
