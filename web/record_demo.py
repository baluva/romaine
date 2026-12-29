"""Enregistre une matinée depuis l'API pour la démo publique (lancer simulator/live.py en parallèle)."""
import json
import sys
import time
import urllib.request
from pathlib import Path

OUT = Path(__file__).parent / "demo"
OUT.mkdir(exist_ok=True)


def get(path):
    return json.load(urllib.request.urlopen(f"http://127.0.0.1:8010/api/{path}"))


def save(name, data):
    (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


base = get("overview")
save("overview", base)
for path in ["movements", "alerts", "suppliers", "orders", "evaluation", *(f"products/{p['key']}" for p in base["products"])]:
    save(path.replace("/", "_"), get(path))
frames, seen = [], base["clock"][:15]
while len(frames) < int(sys.argv[1]):
    o = get("overview")
    if o["clock"][:15] != seen:      # une image toutes les dix minutes de cuisine
        seen = o["clock"][:15]
        keep = ("net_kg", "runs_out", "suggested_kg", "need_kg", "safety_kg", "on_order_kg", "lots")
        frames.append({"clock": o["clock"], "temps": {z["key"]: z["temp"] for z in o["zones"]}, "alerts": o["alerts"],
                       "products": {p["key"]: {k: p[k] for k in keep} for p in o["products"]}})
    time.sleep(0.4)
save("frames", frames)
save("alerts", get("alerts"))
save("movements", get("movements"))
print(len(frames), frames[0]["clock"], frames[-1]["clock"], [a["message"] for f in frames for a in f["alerts"] if a["code"] == "temp"][:12])
