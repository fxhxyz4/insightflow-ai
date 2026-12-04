from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "news.db"
SNAPSHOT_DIR = DATA_DIR / "snapshot"

SEED = 42

USER_AGENT = "Mozilla/5.0 (compatible; insightflow-ai/0.1; student course project)"
REQUEST_TIMEOUT = 15

CATEGORIES = ["programming", "economics", "design", "marketing", "science", "world"]

FEEDS = [
    {"name": "Hacker News", "url": "https://hnrss.org/frontpage", "category": "programming"},
    {"name": "DEV.to", "url": "https://dev.to/feed", "category": "programming"},
    {"name": "GitHub Blog", "url": "https://github.blog/feed/", "category": "programming"},
    {"name": "Stack Overflow Blog", "url": "https://stackoverflow.blog/feed/", "category": "programming"},
    {"name": "BBC Business", "url": "http://feeds.bbci.co.uk/news/business/rss.xml", "category": "economics"},
    {
        "name": "NYT Business",
        "url": "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
        "category": "economics",
    },
    {"name": "CNBC Economy", "url": "https://www.cnbc.com/id/20910258/device/rss/rss.html", "category": "economics"},
    {"name": "NYT Economy", "url": "https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml", "category": "economics"},
    {"name": "Smashing Magazine", "url": "https://www.smashingmagazine.com/feed/", "category": "design"},
    {"name": "A List Apart", "url": "https://alistapart.com/main/feed/", "category": "design"},
    {"name": "Dezeen", "url": "https://www.dezeen.com/feed/", "category": "design"},
    {"name": "NN/g", "url": "https://www.nngroup.com/feed/rss/", "category": "design"},
    {"name": "HubSpot Marketing", "url": "https://blog.hubspot.com/marketing/rss.xml", "category": "marketing"},
    {"name": "Neil Patel", "url": "https://neilpatel.com/blog/feed/", "category": "marketing"},
    {"name": "Search Engine Journal", "url": "https://www.searchenginejournal.com/feed/", "category": "marketing"},
    {"name": "Social Media Examiner", "url": "https://www.socialmediaexaminer.com/feed/", "category": "marketing"},
    {"name": "ScienceDaily", "url": "https://www.sciencedaily.com/rss/all.xml", "category": "science"},
    {"name": "Phys.org", "url": "https://phys.org/rss-feed/", "category": "science"},
    {"name": "Nature", "url": "https://www.nature.com/nature.rss", "category": "science"},
    {"name": "BBC World", "url": "http://feeds.bbci.co.uk/news/world/rss.xml", "category": "world"},
    {"name": "NYT World", "url": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "category": "world"},
    {"name": "Al Jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml", "category": "world"},
    {"name": "NPR World", "url": "https://feeds.npr.org/1004/rss.xml", "category": "world"},
    {"name": "BBC Top Stories", "url": "http://feeds.bbci.co.uk/news/rss.xml", "category": None},
    {"name": "TechCrunch", "url": "https://techcrunch.com/feed/", "category": None},
    {"name": "Ars Technica", "url": "https://arstechnica.com/feed/", "category": None},
    {"name": "The Verge", "url": "https://www.theverge.com/rss/index.xml", "category": None},
]
