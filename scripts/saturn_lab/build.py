"""Bundle the local Three.js runtime and reference into a single offline HTML."""
import base64
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT / 'output/saturn-lab'
OUT.mkdir(parents=True, exist_ok=True)
three = base64.b64encode((ROOT/'static/vendor/three.module.min.js').read_bytes()).decode()
js = (HERE/'lab.js').read_text(encoding='utf-8').replace('__THREE__', 'data:text/javascript;base64,'+three)
html = (HERE/'index.html').read_text(encoding='utf-8').replace('/*LAB_SCRIPT*/', js.replace('</script', '<\\/script'))
ref = OUT/'reference.jpg'
if ref.exists():
    html = html.replace('id="reference"', 'id="reference" src="data:image/jpeg;base64,'+base64.b64encode(ref.read_bytes()).decode()+'"')
(OUT/'saturn-lab.html').write_text(html, encoding='utf-8')
print(OUT/'saturn-lab.html')
