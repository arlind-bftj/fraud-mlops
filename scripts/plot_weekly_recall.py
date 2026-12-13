"""Script reproductible pour tracer le rappel hebdomadaire des trois stratégies (#30)."""
from pathlib import Path
import sys

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fraud_detection.weekly_recall_plot import main


if __name__ == "__main__":
    raise SystemExit(main())
