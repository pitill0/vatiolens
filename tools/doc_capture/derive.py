#!/usr/bin/env python3
"""Derive editorial crops without altering observations. Requires Pillow."""
from pathlib import Path
import hashlib, json
from PIL import Image, ImageOps
ROOT = Path(__file__).resolve().parents[2] / 'assets/manuals/web'
PLAN = {'overview-light': {'source': 'overview-light.png', 'crop': [220, 0, 2660, 2500], 'border_px': 32}, 'overview-dark': {'source': 'overview-dark.png', 'crop': [220, 0, 2660, 2500], 'border_px': 32}, 'history-24h': {'source': 'history-24h.png', 'crop': [220, 0, 2660, 2700], 'border_px': 32}, 'daily-counters': {'source': 'daily-counters.png', 'crop': [0, 0, 2360, 582], 'border_px': 32}, 'diagnostics': {'source': 'diagnostics.png', 'crop': [220, 0, 2660, 1160], 'border_px': 32}, 'mobile-flow': {'source': 'overview-mobile.png', 'crop': [0, 0, 780, 2040], 'border_px': 32}, 'mobile-counters': {'source': 'overview-mobile.png', 'crop': [0, 2040, 780, 2860], 'border_px': 32}, 'degraded-grid': {'source': 'degraded-grid.png', 'crop': [220, 0, 2660, 2500], 'border_px': 32}}
def main():
    manifest = json.loads((ROOT/'originals/manifest.json').read_text())
    for name, info in manifest['screenshots'].items():
        data = (ROOT/'originals'/name).read_bytes()
        if hashlib.sha256(data).hexdigest() != info['sha256']:
            raise ValueError('original hash mismatch: '+name)
    results = {}
    for name, spec in sorted(PLAN.items()):
        with Image.open(ROOT/'originals'/spec['source']) as image:
            x0,y0,x1,y1 = spec['crop']
            if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height):
                raise ValueError('invalid crop: '+name)
            result = ImageOps.expand(image.convert('RGB').crop(spec['crop']), border=spec['border_px'], fill='white')
            target = ROOT/(name+'.png')
            result.save(target, format='PNG', compress_level=9)
            results[target.name] = {**spec, 'width_px':result.width, 'height_px':result.height, 'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
    (ROOT/'editorial-manifest.json').write_text(json.dumps(results, indent=2, sort_keys=True)+'\n')
if __name__ == '__main__':
    main()
