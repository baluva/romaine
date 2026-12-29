"""Catalogue de la cuisine pilote : fournisseurs, produits et recettes.

Les ventes utilisées sont réelles (boulangerie-snacking française, 2021-2022).
Les recettes, prix, conditionnements et délais sont des ordres de grandeur du métier,
saisis à la main : ils servent à convertir des ventes en matières premières.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class SupplierDef:
    key: str
    name: str
    email: str
    lead_days: int            # commande passée le matin -> livrée N jours après
    order_weekdays: tuple     # jours où le fournisseur prend les commandes (0 = lundi)


@dataclass(frozen=True)
class ProductDef:
    key: str
    name: str
    zone: str                 # froid | gel | sec
    supplier: str
    pack_kg: float            # plus petit conditionnement
    price_kg: float
    shelf_life: int           # jours entre réception et DLC/DDM
    barcode: str              # EAN-13 (préfixe 200 = usage interne)
    bin_kg: float             # capacité du bac posé sur la balance


SUPPLIERS = [
    SupplierDef("moulin", "Moulin des Alpilles", "commandes@moulin.example", 2, (0, 3)),
    SupplierDef("cremerie", "Crèmerie Sainte-Victoire", "commandes@cremerie.example", 1, (0, 2, 4)),
    SupplierDef("epicerie", "Épicerie Pro Méditerranée", "commandes@epicerie.example", 3, (1,)),
    SupplierDef("salaison", "Salaisons du Luberon", "commandes@salaison.example", 1, (0, 3)),
]

PRODUCTS = [
    ProductDef("farine_t65", "Farine de tradition T65", "sec", "moulin", 25, 0.82, 120, "2000000000015", 1500),
    ProductDef("farine_t45", "Farine de gruau T45", "sec", "moulin", 25, 0.98, 120, "2000000000022", 200),
    ProductDef("sucre", "Sucre semoule", "sec", "epicerie", 10, 1.15, 365, "2000000000039", 120),
    ProductDef("chocolat", "Bâtons de chocolat", "sec", "epicerie", 1.6, 9.80, 240, "2000000000046", 40),
    ProductDef("amandes", "Poudre d'amandes", "sec", "epicerie", 1, 11.50, 90, "2000000000053", 15),
    ProductDef("beurre", "Beurre de tourage", "froid", "cremerie", 1, 8.90, 45, "2000000000060", 80),
    ProductDef("lait", "Lait entier", "froid", "cremerie", 6, 1.05, 9, "2000000000077", 80),
    ProductDef("oeufs", "Œufs entiers liquides", "froid", "cremerie", 1, 3.90, 12, "2000000000084", 40),
    ProductDef("creme", "Crème 35 %", "froid", "cremerie", 1, 4.60, 14, "2000000000091", 25),
    ProductDef("levure", "Levure fraîche", "froid", "moulin", 0.5, 3.20, 21, "2000000000107", 25),
    ProductDef("jambon", "Jambon blanc", "froid", "salaison", 1, 10.90, 8, "2000000000114", 12),
    ProductDef("emmental", "Emmental tranché", "froid", "salaison", 1, 8.40, 21, "2000000000121", 12),
    ProductDef("fruits_rouges", "Fraises surgelées", "gel", "epicerie", 2.5, 5.60, 365, "2000000000138", 60),
    ProductDef("pommes", "Pommes en cubes surgelées", "gel", "epicerie", 2.5, 2.90, 365, "2000000000145", 40),
]

ZONES = {
    "froid": {"name": "Chambre froide", "min": 0.0, "max": 4.0, "critical": 8.0},
    "gel": {"name": "Congélateur", "min": -30.0, "max": -18.0, "critical": -12.0},
    "sec": {"name": "Réserve sèche", "min": 8.0, "max": 25.0, "critical": 32.0},
}

_VIENNOISERIE = {"farine_t45": 28, "beurre": 14, "lait": 8, "sucre": 4, "levure": 1.2, "oeufs": 3}
_SANDWICH = {"farine_t65": 90, "levure": 0.9, "jambon": 45, "emmental": 25, "beurre": 8}

# Grammes de matière première par unité vendue.
RECIPES = {
    "TRADITIONAL BAGUETTE": {"farine_t65": 180, "levure": 1.8},
    "BAGUETTE": {"farine_t65": 165, "levure": 2.5},
    "BANETTE": {"farine_t65": 180, "levure": 1.8},
    "BANETTINE": {"farine_t65": 90, "levure": 0.9},
    "CEREAL BAGUETTE": {"farine_t65": 165, "levure": 1.8},
    "BAGUETTE GRAINE": {"farine_t65": 165, "levure": 1.8},
    "SPECIAL BREAD": {"farine_t65": 270, "levure": 2.5},
    "BOULE 400G": {"farine_t65": 290, "levure": 2.8},
    "BOULE 200G": {"farine_t65": 145, "levure": 1.4},
    "CAMPAGNE": {"farine_t65": 290, "levure": 2.8},
    "COMPLET": {"farine_t65": 290, "levure": 2.8},
    "MOISSON": {"farine_t65": 290, "levure": 2.8},
    "VIK BREAD": {"farine_t65": 290, "levure": 2.8},
    "SEIGLE": {"farine_t65": 200, "levure": 2.8},
    "PAIN": {"farine_t65": 290, "levure": 3.5},
    "PAIN BANETTE": {"farine_t65": 290, "levure": 2.8},
    "FICELLE": {"farine_t65": 90, "levure": 0.9},
    "CROISSANT": _VIENNOISERIE,
    "PAIN AU CHOCOLAT": {**_VIENNOISERIE, "chocolat": 10},
    "PAIN AUX RAISINS": {**_VIENNOISERIE, "lait": 30, "oeufs": 9},
    "CROISSANT AMANDES": {**_VIENNOISERIE, "amandes": 18, "sucre": 18, "oeufs": 14, "beurre": 30},
    "PAIN CHOCO AMANDES": {**_VIENNOISERIE, "chocolat": 10, "amandes": 18, "sucre": 18, "oeufs": 14, "beurre": 30},
    "CHAUSSON AUX POMMES": {"farine_t45": 35, "beurre": 22, "pommes": 55, "sucre": 6, "oeufs": 3},
    "BRIOCHE": {"farine_t45": 160, "beurre": 75, "oeufs": 90, "sucre": 20, "lait": 20, "levure": 6},
    "KOUIGN AMANN": {"farine_t65": 40, "beurre": 32, "sucre": 30, "levure": 1},
    "GD KOUIGN AMANN": {"farine_t65": 160, "beurre": 130, "sucre": 120, "levure": 4},
    "GRAND FAR BRETON": {"farine_t45": 90, "lait": 400, "oeufs": 130, "sucre": 80, "beurre": 20},
    "FLAN": {"farine_t45": 15, "lait": 130, "oeufs": 25, "sucre": 22, "creme": 25},
    "COOKIE": {"farine_t45": 30, "beurre": 18, "sucre": 22, "oeufs": 7, "chocolat": 14},
    "ECLAIR": {"farine_t45": 12, "lait": 50, "oeufs": 22, "sucre": 16, "beurre": 8, "chocolat": 9},
    "PARIS BREST": {"farine_t45": 14, "lait": 45, "oeufs": 25, "sucre": 18, "beurre": 28, "amandes": 8},
    "MILLES FEUILLES": {"farine_t45": 30, "beurre": 22, "lait": 70, "oeufs": 16, "sucre": 20},
    "TARTELETTE": {"farine_t45": 25, "beurre": 16, "sucre": 16, "oeufs": 12, "amandes": 10, "pommes": 40, "creme": 8},
    "TARTELETTE FRAISE": {"farine_t45": 25, "beurre": 16, "sucre": 16, "oeufs": 12, "lait": 25, "fruits_rouges": 60},
    "FRAISIER": {"farine_t45": 15, "sucre": 25, "oeufs": 30, "creme": 40, "beurre": 15, "fruits_rouges": 70},
    "TARTE FRUITS 4P": {"farine_t45": 100, "beurre": 60, "sucre": 60, "oeufs": 45, "lait": 90, "fruits_rouges": 180},
    "TARTE FRUITS 6P": {"farine_t45": 150, "beurre": 90, "sucre": 90, "oeufs": 65, "lait": 130, "fruits_rouges": 270},
    "FINANCIER X5": {"farine_t45": 25, "amandes": 40, "beurre": 45, "sucre": 50, "oeufs": 40},
    "CHOU CHANTILLY": {"farine_t45": 12, "oeufs": 18, "beurre": 8, "creme": 45, "sucre": 8},
    "TROPEZIENNE": {"farine_t45": 35, "beurre": 18, "oeufs": 25, "sucre": 15, "lait": 35, "creme": 30},
    "SANDWICH COMPLET": _SANDWICH,
    "SAND JB EMMENTAL": _SANDWICH,
    "FORMULE SANDWICH": _SANDWICH,
}

PRODUCT_BY_KEY = {p.key: p for p in PRODUCTS}
SUPPLIER_BY_KEY = {s.key: s for s in SUPPLIERS}
