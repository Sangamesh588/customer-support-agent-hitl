"""Central configuration and policy constants (enforced in backend code)."""
from pathlib import Path
import os
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "orders.db"
POLICY_PATH = DATA_DIR / "refund_policy.md"
EVAL_PATH = DATA_DIR / "eval_50_bitext.json"
QDRANT_DIR = ROOT_DIR / "qdrant_storage"
COLLECTION_NAME = "auracart_policy_and_faqs"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"

# Hard-coded policy rules (never delegated to LLM prompt alone)
MAX_REFUND_DAYS = 30
HIGH_VALUE_THRESHOLD_USD = 200.0
NON_REFUNDABLE_CATEGORIES = frozenset({"digital", "gift_card", "hygiene", "final_sale"})
CANCELLABLE_STATUSES = frozenset({"pending", "processing"})
REFUNDABLE_STATUSES = frozenset({"delivered", "processing", "pending"})

# LLM Settings
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GOOGLE_GENAI_USE_VERTEXAI = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "false").strip().lower() in ("1", "true", "yes")
