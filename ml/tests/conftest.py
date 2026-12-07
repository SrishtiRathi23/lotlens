"""Put ml/ on the path (common.py then adds backend/ for the shared core modules)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
