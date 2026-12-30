"""Fast application smoke test: python validation/smoke_test.py"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from backend.main import app, MANIFEST

client = TestClient(app)
assert client.get('/').status_code == 200
obs = client.get('/api/observations')
assert obs.status_code == 200 and len(obs.json()['images']) == 9
image_id = 'IMG_ENH_32_IR1_20190512_092410_COMPOSITE'
for x, y, lat, lon in ((772,1009,0.0,128.2),(528,664,16.020381,116.575095)):
    point = client.get(f'/api/coordinate/{image_id}', params={'x':x,'y':y}).json()
    assert point['visible'] and abs(point['latitude']-lat)<1e-5 and abs(point['longitude']-lon)<1e-5
# Exercise one representative map metadata/image route; all nine map products were
# covered by the prior build's validation record, while temporal_smoke_test covers
# all six newly added channel/time comparisons.
meta = client.get(f'/api/map/{image_id}', params={'product':'enhanced'})
assert meta.status_code == 200
png = client.get(meta.json()['image_url'])
assert png.status_code == 200 and png.headers['content-type']=='image/png'
print('PASS: home, observation inventory, two navigation reference pixels, and representative enhanced map.')
