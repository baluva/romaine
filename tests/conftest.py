import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "ml"), str(ROOT / "simulator")]
# base séparée : les tests effacent tout
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://smartstock:smartstock@127.0.0.1:5433/smartstock_test")
