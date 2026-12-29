# Romaine

**Une réserve qui se compte toute seule et prépare les commandes.**

[Voir la démo](https://baluva.github.io/romaine/) (une matinée enregistrée, rejouée en boucle)

![La cuisine](docs/screenshots/01_cuisine.png)

Le nom vient de la balance romaine, celle des marchés, avec son fléau gradué et son poids qui coulisse. L'écran
principal en reprend le principe : un fléau par produit, gradué en jours, et le poids s'arrête au jour où le
produit manquera.

## L'histoire

Dans une cuisine, le stock est souvent un cahier. On compte à la main, le soir, quand on est fatigué.
On découvre qu'il manque du beurre le samedi matin, et on jette le lait commandé « au cas où ».

Romaine part d'une idée simple : **personne n'a à saisir une quantité**. Chaque bac est posé sur une
balance. Se servir, c'est déjà enregistrer la sortie. Un scan dit ce qui arrive ou ce qu'on jette, la
balance dit combien. À partir de là, le logiciel sait ce qui reste, prévoit ce qui va partir et prépare
le bon de commande. Une sonde par zone surveille le froid.

## Ce que ça donne

Testé sur **six mois de ventes réelles jamais vues** par le modèle (avril à septembre 2022), en rejouant
la même demi-année avec les mêmes fournisseurs :

| Façon de commander | Ruptures (jours × produits) | Jeté | Stock moyen |
|---|---:|---:|---:|
| **Romaine** | **46** | **184 €** | **727 €** |
| Seuil fixe serré (× 1,25) | 94 | 396 € | 907 € |
| Seuil fixe moyen (× 1,5) | 84 | 865 € | 1 159 € |
| Seuil fixe large (× 2) | 74 | 2 132 € | 1 676 € |

L'erreur de prévision, de un à sept jours à l'avance, est de 34,0 % par produit et par jour, contre 41,1 %
pour la moyenne des quatre mêmes jours de semaine. En avril et en mai, cette moyenne simple fait pourtant
mieux que le modèle, qui n'avait encore vu qu'un printemps.

![Commandes](docs/screenshots/02_commandes.png)

## Ce qui est réel, ce qui est simulé

- **Réel** : les ventes ([French bakery daily sales](https://www.kaggle.com/datasets/matthieugimbert/french-bakery-daily-sales),
  234 005 lignes d'une boulangerie française, 2021-2022). Faute de données ouvertes de restaurant, c'est
  une boulangerie-snacking qui sert de cuisine pilote.
- **Estimé** : les recettes qui convertissent les ventes en ingrédients, les prix, les délais.
- **Simulé** : les capteurs. Le firmware ESP32 est écrit et compile, mais **il n'a pas encore tourné sur
  une vraie balance**. `simulator/` publie les mêmes messages MQTT, avec le bruit, les bacs soulevés, les
  portes ouvertes et les livraisons incomplètes.

## Comment ça marche

```
ESP32 (HX711, DS18B20, RC522)  ─┐
                                ├─ MQTT ─> ingestion ─> PostgreSQL ─> FastAPI ─> application web
cuisine virtuelle (simulator/) ─┘             │              │
                                        poids -> mouvement   └─> prévision -> commande, alertes
```

Les points qui m'ont demandé du travail :

- **Un poids n'est pas un stock.** Le plateau oscille, le zéro dérive, et surtout on soulève le bac pour
  l'emmener : 0 kg ne veut pas dire « tout consommé ». `weighing.py` attend un palier stable et reconnaît
  un bac absent. Remettre un reste dans le bac n'est pas une livraison.
- **Les messages arrivent deux fois, ou en retard.** Chaque mesure porte un numéro et une heure ; une
  contrainte unique rend l'ingestion idempotente, et l'ESP32 garde une heure de mesures si le Wi-Fi tombe.
- **Une porte ouverte n'est pas une panne.** L'alarme attend 15 minutes au-dessus du maximum, ou trois
  mesures au-dessus du seuil critique.
- **Ne pas tricher avec le futur.** Le modèle est réentraîné chaque mois sur le passé seul, et un test
  vérifie que modifier l'avenir ne change aucune variable.
- **Prévoir ne suffit pas.** La commande couvre jusqu'à la livraison *suivante*, ajoute une marge tirée des
  erreurs récentes du modèle, et plafonne les produits frais à ce qui sera utilisé avant la date limite.

![Alarme de la chambre froide](docs/screenshots/03_alarme.png)

## Lancer

```bash
docker compose up -d                                   # PostgreSQL et Mosquitto
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
(cd web && npm ci && npm run build)
python simulator/seed.py                               # rejoue dix semaines de capteurs (deux à dix minutes)

export MQTT_USER=romaine MQTT_PASSWORD=romaine
cd backend && uvicorn romaine.main:app --port 8010  # http://127.0.0.1:8010
python simulator/live.py --incident                    # dans un autre terminal : la suite de la journée
```

Tests : `pytest` (PostgreSQL requis, base `romaine_test`). Évaluation : `python ml/evaluate.py`.

## Brancher un vrai ESP32

| Composant | Broches ESP32 |
|---|---|
| HX711 + cellule de charge | DOUT 32, SCK 33 |
| DS18B20 (4,7 kΩ entre DATA et 3V3) | DATA 4 |
| RC522 (3,3 V) | SS 5, RST 27, SCK 18, MISO 19, MOSI 23 |
| Interrupteur réception / rebut | 25 vers la masse |

Copier `firmware/src/secrets.example.h` en `secrets.h`, choisir le produit et la zone dans `config.h`,
étalonner la balance avec un poids connu, puis `pio run -t upload`. Un lecteur de code-barres USB marche
sans rien installer : il écrit dans le champ de la page « Scans et mouvements ».

## Limites

- Une balance par produit : pertinent pour les produits chers ou critiques, pas pour toute une réserve.
- Si quelqu'un se sert pendant qu'on range une livraison, la balance ne voit que la différence.
- Le firmware publie en QoS 0 : un message envoyé juste au moment d'une coupure peut être perdu.
- Pas de comptes utilisateurs : une clé d'accès optionnelle (`API_KEY`) protège les écritures. À garder sur
  le réseau de la cuisine.
- Ce n'est pas un enregistreur de température certifié pour un contrôle sanitaire.
