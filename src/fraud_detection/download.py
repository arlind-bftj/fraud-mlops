import json
from pathlib import Path

import yaml

from fraud_detection.prepare import load_data


if __name__ == "__main__":
    params = yaml.safe_load(Path("params.yaml").read_text())
    _, manifest = load_data(params)
    Path("data/source.json").write_text(json.dumps(manifest, indent=2) + "\n")
