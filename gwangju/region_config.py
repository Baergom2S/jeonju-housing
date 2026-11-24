import json
from pathlib import Path
REGION=json.loads((Path(__file__).parent/'region.json').read_text(encoding='utf-8'))
