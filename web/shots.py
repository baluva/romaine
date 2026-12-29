"""Captures de l'application. python web/shots.py <adresse de la démo>"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
demo = sys.argv[1]
HIDE = ".demo{display:none}"
out = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=1.5)
    pg.on("pageerror", lambda e: print("erreur:", e))
    pg.goto(demo); pg.wait_for_selector(".urgent", timeout=60000); pg.add_style_tag(content=HIDE)
    pg.screenshot(path=out / "03_alarme.png")
    for name, tab, sel in (("01_cuisine", "cuisine", ".beam"), ("02_commandes", "commandes", ".tline"), ("05_fiabilite", "fiabilite", ".errors")):
        pg.goto("about:blank"); pg.goto(demo + "#" + tab); pg.wait_for_selector(sel); pg.add_style_tag(content=HIDE); pg.wait_for_timeout(1200); pg.screenshot(path=out / f"{name}.png")
    pg.goto("about:blank"); pg.goto(demo + "#cuisine"); pg.locator(".beam", has_text="Beurre").click(); pg.wait_for_selector(".usage"); pg.wait_for_timeout(500)
    pg.screenshot(path=out / "04_produit.png")
    b.close()
