"""Static integration checks for the five added archive-analysis workspaces."""
from pathlib import Path
import re
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
html=(ROOT/'frontend/index.html').read_text(encoding='utf-8')
js=(ROOT/'frontend/app.js').read_text(encoding='utf-8')
ids=re.findall(r'\bid="([A-Za-z0-9_-]+)"',html)
counts=Counter(ids)
assert not [k for k,v in counts.items() if v>1], 'Duplicate HTML IDs'
html_ids=set(ids)
missing=set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)',js))-html_ids
assert not missing, f'Missing JS element references: {sorted(missing)}'
for workspace in ('statsWorkspace','animationWorkspace','trackMapWorkspace','reportWorkspace','datasetWorkspace'):
    assert f'id="{workspace}"' in html
for nav in ('statsNav','animationNav','trackMapNav','reportNav','datasetNav'):
    assert f'id="{nav}"' in html
for marker in ('runStatistics','renderAnimation','runTrackMap','generateReport','renderDataset'):
    assert marker in js
print('PASS: all five workspaces, navigation controls, action handlers, unique IDs, and JS element references.')
