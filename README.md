# Réseau de télécommunications : suite intégrée d'aide à la décision pour le déploiement

## 1. Idée centrale

Un opérateur privé déploie un réseau mobile sur plusieurs années (par exemple 3 périodes d'un an). Trois décisions sont étroitement liées, et les résoudre séparément donne de mauvaises réponses :

1. **Où et quand** construire les tours, sous des budgets annuels (un choix d'investissement discret).
2. **Comment** partager le spectre radio entre les sites ouverts, puis acheminer le trafic à travers les liens de backhaul et décider quels liens améliorer.
3. **Comment réagir** quand un lien tombe en panne : rerouter le trafic.

Le projet construit une seule application où la sortie de chaque étape alimente la suivante. L'utilisateur charge des données (sites et zones sous forme de coordonnées), saisit quelques paramètres (revenu par personne, taux de couverture exigé, rayon de couverture), lance la chaîne, puis compare des scénarios grâce à des KPI, des graphiques et une carte interactive.

### Un opérateur guidé par le profit

L'opérateur est une entreprise privée : il maximise son profit.

$$\text{profit} = \text{revenus} - \text{coûts de construction} - \text{coûts d'exploitation}$$

- Chaque personne couverte paie un montant annuel estimé $\rho$ (saisi par l'utilisateur). Une zone $z$ de population $p_z$ rapporte donc $\rho\, p_z$ par période où elle est couverte, **quel que soit le nombre de sites qui l'atteignent** : une personne ne paie qu'une fois.
- Comme chaque période de couverture rapporte de l'argent, construire tôt devient intéressant. Ce sont les budgets annuels qui limitent la vitesse du déploiement.
- Une zone qui coûte plus cher à couvrir qu'elle ne rapporte peut être abandonnée, tant que l'obligation de licence est respectée.
- **Obligation de licence :** couvrir au moins 90 % de la population à la fin de l'horizon (seulement à la dernière période, car au début le réseau n'existe pas encore).

### Couverture des trois classes exigées par l'énoncé

| Module | Problème | Classe | Variables |
|---|---|---|---|
| M1 | Localisation et phasage des sites | **PLNE** | binaires uniquement |
| M2 | Allocation du spectre radio multi-bandes | **PL** | continues uniquement |
| M3 | Capacité du backhaul avec améliorations de liens | **PLM** | flots continus + améliorations binaires |
| M4 | Reroutage après panne (plus court chemin) | **PLNE** | binaires uniquement |

Chaque classe vient d'un problème distinct : le PL (spectre) n'est pas le PLM (backhaul) avec des variables fixées, c'est un autre problème avec son propre objectif, ses propres variables et ses propres contraintes.

---

## 2. Architecture

```
 CSV / Excel / JSON  ──►  loader.py  ──►  DataFrames pandas
                                              │
                                              ▼
                       ┌─────────────────────────────────────────┐
                       │               pipeline.py               │
                       │                                         │
                       │  M1 sites ─► M2 spectre ─► M3 backhaul  │
                       │  (PLNE)       (PL)          (PLM)       │
                       │                              │          │
                       │                         M4 reroutage    │
                       │                            (PLNE)       │
                       └─────────────────────────────────────────┘
                                              │
                       KPI + surcharges de scénarios (pipeline.py)
                                              │
                                              ▼
                      app.py (Streamlit) ── cartes Folium, graphiques Plotly,
                                            comparaison de scénarios, export Excel
```

Chaque module est une fonction pure : `solve(params, data) -> results`. Aucun code d'interface ni d'entrées/sorties fichier à l'intérieur. C'est ce qui rend les modules testables, enchaînables et remplaçables.

---

## 3. Hypothèses de modélisation

- **Un seul fournisseur, une seule technologie, un déploiement court** : tous les sites ont le **même rayon de couverture** $R$ (en km), saisi par l'utilisateur. Les sites diffèrent par leurs coûts, pas par leur portée.
- **Coûts propres à chaque site** : le coût de construction $f_k$ dépend du terrain, du prix du terrain, de l'accès et du raccordement ; le coût d'exploitation $o_k$ dépend du loyer, de l'énergie et de la maintenance. Ce sont des hypothèses, documentées dans `assumptions.md`.
- **Couverture binaire** : une zone est couverte ou non (pas de modèle de qualité de signal).
- **Revenu forfaitaire** : $\rho$ identique pour tous les habitants, par période.
- **Une période = un an**, donc $\rho$ est un revenu annuel par personne.
- **Physique radio simplifiée** : pas d'interférences, efficacité spectrale fonction de la distance seulement.

---

## 4. Les modules

### 4.1 Calcul de la matrice de couverture (prétraitement)

Sites et zones sont donnés par leurs coordonnées (latitude, longitude). La distance entre un site $k$ et une zone $z$ se calcule avec la formule de haversine :

$$d_{kz} = 2\,r \arcsin\sqrt{\sin^2\!\left(\frac{\varphi_z - \varphi_k}{2}\right) + \cos\varphi_k \cos\varphi_z \sin^2\!\left(\frac{\lambda_z - \lambda_k}{2}\right)}, \qquad r = 6371 \text{ km}$$

$$a_{kz} = \begin{cases} 1 & \text{si } d_{kz} \le R \\ 0 & \text{sinon} \end{cases}$$

Changer $R$ dans l'interface recalcule la matrice, donc c'est un scénario facile à lancer.

### 4.2 Module 1 : Localisation et phasage des sites (PLNE)

**Objectif :** choisir quels sites construire, et à quelle période, pour maximiser le profit sous les budgets annuels et l'obligation de couverture finale.

**Ensembles**
- $K$ : sites candidats, $Z$ : zones, $T = \{1, \dots, T\}$ : périodes

**Paramètres**
- $f_k$ : coût fixe de construction du site $k$ (colonne `prix_construction`)
- $o_k$ : coût d'exploitation du site $k$ par période (colonne `prix_operation`)
- $p_z$ : population de la zone $z$
- $\rho$ : revenu annuel par personne couverte
- $a_{kz} \in \{0,1\}$ : 1 si le site $k$ atteint la zone $z$ (calculé à partir de $R$)
- $B_t$ : budget de construction à la période $t$
- $\alpha$ : part minimale de population couverte à la fin (par défaut 0,9)

**Variables**
- $b_{kt} \in \{0,1\}$ : 1 si le site $k$ est construit **exactement** à la période $t$ (l'événement)
- $y_{kt} \in \{0,1\}$ : 1 si le site $k$ **existe** à la période $t$ (l'état)
- $c_{zt} \in \{0,1\}$ : 1 si la zone $z$ est couverte à la période $t$

**Modèle**

$$\max \;\; \sum_{z,t} \rho\, p_z\, c_{zt} \;-\; \sum_{k,t} f_k\, b_{kt} \;-\; \sum_{k,t} o_k\, y_{kt}$$

$$\text{s.c.} \quad y_{kt} = y_{k,t-1} + b_{kt} \quad \forall k, t, \qquad y_{k,0} = 0$$

$$c_{zt} \le \sum_{k} a_{kz}\, y_{kt} \quad \forall z, t$$

$$\sum_{k} f_k\, b_{kt} \le B_t \quad \forall t$$

$$\sum_{z} p_z\, c_{zT} \ge \alpha \sum_{z} p_z$$

$$y_{kt},\, b_{kt},\, c_{zt} \in \{0,1\}$$

**Lecture des contraintes**
- **Lien événement/état :** le site existe maintenant s'il existait avant ou s'il vient d'être construit. Comme $y$ est binaire, on ne peut pas construire deux fois le même site, et un site ne disparaît pas.
- **Couverture :** une zone ne compte comme couverte que si au moins un site construit l'atteint. Le terme $a_{kz}\, y_{kt}$ vaut 1 seulement si le site atteint la zone **et** existe. Le revenu n'est compté qu'une fois par zone, même si plusieurs sites la couvrent.
- **Budget :** le coût de construction des sites bâtis pendant la période $t$ ne dépasse pas $B_t$ (il utilise $b$, car on paie à la construction).
- **Obligation de licence :** à la dernière période, au moins $\alpha$ de la population totale est couverte. Les périodes précédentes ne sont pas contraintes.

**Contrainte optionnelle (rentabilité) :** pour garantir que le plan n'est pas déficitaire, on peut ajouter

$$\sum_{z,t} \rho\, p_z\, c_{zt} - \sum_{k,t} f_k\, b_{kt} - \sum_{k,t} o_k\, y_{kt} \ge 0$$

Dans ce cas, le modèle devient infaisable si l'obligation de couverture ne peut pas être remplie de façon rentable pour la valeur choisie de $\rho$, ce qui signifie que l'opérateur refuserait la licence.

**Sortie transmise :** les sites ouverts par période ($y_{kt}$), les zones couvertes ($c_{zt}$).

### 4.3 Module 2 : Allocation du spectre multi-bandes (PL)

**Objectif :** pour chaque période, répartir le spectre de chaque bande de fréquences entre les sites ouverts, et décider quel site sert quelle zone couverte et sur quelle bande, au moindre coût de spectre.

**Pourquoi plusieurs bandes :** un opérateur dispose de plusieurs bandes aux propriétés opposées. Les basses fréquences (700 MHz) portent loin mais transportent peu de Mbps par MHz et coûtent cher ; les hautes fréquences (3500 MHz) transportent beaucoup mais seulement près du site, et coûtent moins cher. Chaque bande est un « produit » distinct : c'est un problème d'allocation multi-produits.

**Ensembles :** $K_t = \{k : y_{kt} = 1\}$ sites ouverts, $Z_t = \{z : c_{zt} = 1\}$ zones couvertes, $B$ : bandes de fréquences (fichier `bands.csv`).

**Paramètres**
- $d_{zt}$ : demande de la zone $z$ (en Mbps) $= p_z \cdot \delta_t$, avec $\delta_t$ la demande par habitant à la période $t$ (croissante dans le temps)
- $r_b = \theta_b\, R$ : portée de la bande $b$ (km), avec $\theta_b \in (0,1]$ la portée relative (colonne `portee_rel`). Au moins une bande a $\theta_b = 1$, pour que toute zone couverte par M1 puisse être servie
- $\eta_{kzb}$ : efficacité spectrale du site $k$ vers la zone $z$ sur la bande $b$ (Mbps par MHz), décroissante linéairement avec la distance jusqu'à la portée de la bande :
  $\eta_{kzb} = \eta^{\max}_b\left(1 - (1-\varepsilon)\,\dfrac{d_{kz}}{r_b}\right)$, où $\varepsilon$ est la fraction de $\eta^{\max}_b$ restante au bord
- $\pi_{kb} = \pi_k \cdot \kappa_b$ : coût du MHz de la bande $b$ au site $k$ par période, avec $\pi_k$ le prix de base du site (colonne `prix_mhz`) et $\kappa_b$ le coefficient de la bande (colonne `coef_prix`)
- $W_{bt}$ : largeur totale disponible dans la bande $b$ à la période $t$ (MHz). Elle peut croître dans le temps (licences acquises progressivement) : fichier optionnel `spectrum.csv`, sinon la valeur constante `largeur_totale` de `bands.csv`
- $w^{\max}_b$ : largeur maximale par site dans la bande $b$
- $M$ : pénalité (grande) par Mbps non servi
- $\gamma \in [0,1]$ : part maximale de demande non servie tolérée dans chaque zone (service minimum garanti ; $\gamma = 1$ désactive la contrainte)
- $F \ge 0$ : poids de l'équité, pénalité sur la pire part non servie ($F = 0$ désactive le terme)

**Arcs admissibles :** $(k, z, b, t)$ existe si $k \in K_t$, $z \in Z_t$, $a_{kz} = 1$ et $d_{kz} \le r_b$.

**Données des bandes** (`data/bands.csv`) :

| Bande | $W_b$ (MHz, défaut) | $w^{\max}_b$ (MHz) | $\eta^{\max}_b$ (Mbps/MHz) | $\theta_b$ | $\kappa_b$ |
|---|---|---|---|---|---|
| B700 | 30 | 10 | 1,5 | 1,0 | 1,5 |
| B1800 | 60 | 30 | 3,0 | 0,6 | 1,0 |
| B3500 | 120 | 60 | 6,0 | 0,3 | 0,4 |

**Autres valeurs par défaut** (modifiables dans `DEFAULT_PARAMS` de `modules/m2_spectrum.py`, puis dans l'interface) :

| Paramètre | Valeur |
|---|---|
| $\delta_t$ | 0,003 / 0,004 / 0,005 Mbps par habitant (demande moyenne à l'heure de pointe) |
| $\varepsilon$ | 0,3 |
| $M$ | $10^5$ par Mbps |
| $\gamma$ | 1 (désactivé) |
| $F$ | 0 (désactivé) |
| $W_{bt}$ (`spectrum.csv`) | B700 : 30 / 30 / 30, B1800 : 60 / 60 / 60, B3500 : 80 / 100 / 120 MHz |

$M$ doit dépasser le coût maximal de service d'un Mbps ($\max_{k,b} \pi_{kb} / \min \eta$), sinon le modèle préfère ne pas servir la demande.

**Variables (toutes continues)**
- $w_{kbt} \ge 0$ : largeur de la bande $b$ allouée au site $k$
- $x_{kzbt} \ge 0$ : trafic servi à la zone $z$ par le site $k$ sur la bande $b$ (seulement sur les arcs admissibles)
- $s_{zt} \ge 0$ : demande non servie de la zone $z$
- $\varphi_t \in [0,1]$ : pire part de demande non servie parmi les zones à la période $t$

**Modèle**

$$\min \;\; \sum_{k,b,t} \pi_{kb}\, w_{kbt} + M \sum_{z,t} s_{zt} + F \sum_{t} \varphi_t$$

$$\text{s.c.} \quad \sum_{k,b} x_{kzbt} + s_{zt} = d_{zt} \quad \forall z \in Z_t, t \qquad \text{(demande)}$$

$$\sum_{z} \frac{x_{kzbt}}{\eta_{kzb}} \le w_{kbt} \quad \forall k \in K_t, b, t \qquad \text{(spectre consommé)}$$

$$w_{kbt} \le w^{\max}_b \quad \forall k, b, t \qquad \text{(limite par site)}$$

$$\sum_{k} w_{kbt} \le W_{bt} \quad \forall b, t \qquad \text{(largeur de chaque bande)}$$

$$s_{zt} \le \varphi_t\, d_{zt} \quad \forall z \in Z_t, t \qquad \text{(équité : } \varphi_t \text{ majore la part non servie de chaque zone)}$$

$$s_{zt} \le \gamma\, d_{zt} \quad \forall z \in Z_t, t \qquad \text{(service minimum garanti)}$$

$$w_{kbt},\, x_{kzbt},\, s_{zt} \ge 0, \qquad 0 \le \varphi_t \le 1$$

**Équité (min-max linéarisé) :** sans le terme $F$, le modèle minimise seulement le trafic perdu total et peut sacrifier entièrement une zone mal placée (par exemple hors de portée de la bande 3500). $\varphi_t$ est un majorant de toutes les parts non servies $s_{zt}/d_{zt}$ ; en le pénalisant, on minimise la pire de ces parts, ce qui reste linéaire car $d_{zt}$ est une donnée. La contrainte $\gamma$ est la version stricte : si le réseau ne peut pas garantir $1-\gamma$ de la demande partout, le modèle est infaisable.

**Pourquoi c'est un PL pur :** aucune variable entière. Les décisions discrètes (quels sites existent, quelles zones sont couvertes) viennent de M1 et entrent ici comme des données. C'est un problème d'allocation de ressources multi-produits, avec ses propres variables et ses propres contraintes.

**Résultat utile pour le rapport :** le dual de la contrainte $\sum_k w_{kbt} \le W_{bt}$ donne, pour chaque bande et chaque période, le prix fantôme d'un MHz supplémentaire (`constr.Pi` dans gurobipy). Il indique quelle bande il serait le plus rentable d'acheter.

**Résultat sur les données actuelles :** la bande 3500 (la moins chère par Mbps) est remplie en premier, puis la 1800 ; la 700, chère, ne sert que quand les autres sont pleines ou trop courtes. À la période 3, les bandes 1800 et 3500 sont saturées (prix fantômes ≈ 4 700 et 6 500 par MHz) et 6,1 Mbps sur 385 ne sont pas servis.

**Effet de l'équité (demande +30 % à la période 3, $\delta_3 = 0{,}0065$) :**

| Réglage | Non servi total | Pire zone |
|---|---|---|
| Coût minimal ($F = 0$, $\gamma = 1$) | 108,0 Mbps | 88 % (Z8) |
| $F = 10^7$ | 116,7 Mbps | 30 % |
| $\gamma = 0{,}4$ | 114,4 Mbps | 40 % |
| $\gamma = 0{,}2$ | infaisable | |

L'équité coûte environ 9 Mbps de trafic perdu en plus, mais aucune zone ne perd plus de 30 % de sa demande au lieu de 88 %.

**Sortie transmise :** la charge de chaque site, $L_{kt} = \sum_{z,b} x_{kzbt}$, disponible sous deux formes :
- `resultat["load"]` : dictionnaire `{(site, période): Mbps}` ;
- `m2_spectrum.to_frames(resultat, data)["site_load"]` : DataFrame `site, period, lat, lon, load_mbps, mhz_total` (format conseillé pour M3).

**Tables de restitution** (`to_frames`, pour l'interface et l'export Excel avec `export_excel`) :

| Table | Colonnes | Usage |
|---|---|---|
| `site_load` | site, period, lat, lon, load_mbps, mhz_total | entrée de M3, carte des sites |
| `band_alloc` | site, bande, period, mhz, mhz_max, utilisation | barres empilées par bande |
| `zone_service` | zone, period, lat, lon, population, demand_mbps, served_mbps, unserved_mbps, unserved_share | carte des zones colorées par part non servie |
| `spectrum` | bande, period, used_mhz, available_mhz, utilisation, shadow_price | saturation et prix fantôme par bande |
| `flows` | site, zone, bande, period, mbps | lignes site → zone sur la carte |
| `kpi` | period, demand_mbps, unserved_mbps, served_share, worst_unserved_share, spectrum_mhz, spectrum_cost | cartes KPI, comparaison de scénarios |

### 4.4 Module 3 : Capacité du backhaul avec améliorations de liens (PLM)

**Objectif :** acheminer la charge de chaque site jusqu'au nœud cœur à travers les liens de backhaul au moindre coût, en décidant quels liens améliorer.

**Ensembles et paramètres**
- $N$ : nœuds (sites ouverts et nœud cœur $c$), $A$ : liens de backhaul
- $L_{kt}$ : charge du site $k$ (issue de M2)
- $C_{ij}$ : capacité de base du lien $(i,j)$, $\Delta C_{ij}$ : capacité ajoutée si le lien est amélioré
- $q_{ij}$ : coût unitaire d'acheminement, $g_{ij}$ : coût fixe d'amélioration
- $M$ : pénalité (grande) par Mbps perdu

**Variables**
- $x_{ijt} \ge 0$ : trafic sur le lien $(i,j)$ à la période $t$ (**continue**)
- $u_{ij} \in \{0,1\}$ : 1 si le lien $(i,j)$ est amélioré (**binaire**)
- $e_{kt} \ge 0$ : trafic du site $k$ perdu faute de capacité de backhaul

**Modèle**

$$\min \;\; \sum_{(i,j),t} q_{ij}\, x_{ijt} + \sum_{(i,j)} g_{ij}\, u_{ij} + M \sum_{k,t} e_{kt}$$

$$\text{s.c.} \quad \sum_{j} x_{kjt} - \sum_{j} x_{jkt} = L_{kt} - e_{kt} \quad \forall k \ne c, t$$

$$\sum_{j} x_{cjt} - \sum_{j} x_{jct} = -\sum_{k \ne c} \left(L_{kt} - e_{kt}\right) \quad \forall t$$

$$x_{ijt} \le C_{ij} + \Delta C_{ij}\, u_{ij} \quad \forall (i,j), t$$

$$x_{ijt},\, e_{kt} \ge 0, \qquad u_{ij} \in \{0,1\}$$

**Pourquoi c'est un PLM :** les flots sont continus, mais la décision d'amélioration est binaire et liée à la capacité par la dernière contrainte. Ce module est mixte parce qu'il contient les deux types de variables.

**Sortie transmise :** les charges des liens $x_{ijt}$, les taux d'utilisation $x_{ijt} / (C_{ij} + \Delta C_{ij} u_{ij})$, et la liste des liens critiques (utilisation au-dessus d'un seuil).

### 4.5 Module 4 : Reroutage après panne (PLNE)

**Objectif :** quand un lien tombe en panne, trouver le meilleur chemin de remplacement entre un nœud source $s$ et le nœud cœur $t$.

**Variable**
- $w_{ij} \in \{0,1\}$ : 1 si l'arc $(i,j)$ est sur le chemin retenu

**Modèle**

$$\min \;\; \sum_{(i,j) \in A} \text{coût}_{ij}\, w_{ij}$$

$$\text{s.c.} \quad \sum_{j} w_{ij} - \sum_{j} w_{ji} = \begin{cases} 1 & i = s \\ -1 & i = t \\ 0 & \text{sinon} \end{cases}, \qquad w_{ij} = 0 \;\; \text{si } (i,j) \text{ est en panne}$$

**Lien avec le reste :** les nœuds à protéger en priorité sont ceux dont les liens ont été signalés comme critiques par M3, et le coût d'un arc peut dépendre de sa charge.

---

## 5. Comment les modules sont liés

| De | Vers | Ce qui est transmis |
|---|---|---|
| Données | Prétraitement | coordonnées des sites et des zones, rayon $R$ |
| Prétraitement | M1 | matrice de couverture $a_{kz}$ |
| M1 | M2 | sites ouverts $y_{kt}$, zones couvertes $c_{zt}$ |
| M2 | M3 | charge de chaque site $L_{kt}$ |
| M3 | M4 | liens critiques, charges, utilisation |
| Tous | KPI | profit, population couverte par période, coûts, spectre utilisé, utilisation des liens, trafic perdu, écart MIP |

La chaîne est séquentielle, et chaque transmission est un simple objet Python (dictionnaire ou DataFrame). Chaque module peut aussi être lancé seul dans l'interface.

---

## 6. Technologies et rôle de chacune

| Technologie | Rôle |
|---|---|
| **Python** | tout le projet |
| **gurobipy** | construit et résout les modèles (`addVars`, `quicksum`, `addConstrs`), limite de temps et rapport d'écart |
| **pandas / openpyxl** | lecture des CSV et Excel, stockage des données et des résultats |
| **numpy** | calcul des distances haversine et de la matrice de couverture |
| **json** | définition des scénarios |
| **Streamlit** | l'interface : barre latérale pour les paramètres, onglets par module, boutons « Résoudre », `st.session_state` pour conserver les résultats |
| **Folium** (+ `streamlit-folium`) | carte interactive, centrée automatiquement sur les données avec `fit_bounds`, sites colorés par période d'ouverture, zones couvertes ou non |
| **Plotly** | graphiques de KPI et comparaison de scénarios |
| **Export Excel** | bouton de téléchargement des résultats |

---

## 7. Données

Les données sont un mélange d'ancrages réels et de valeurs synthétiques :

- **Réel :** coordonnées de villes ou de quartiers (OpenStreetMap), population par gouvernorat (INS) pour pondérer les zones.
- **Synthétique :** coûts par site, capacités des liens, efficacités spectrales, demande par habitant, générés par un script avec graine fixe (`generate_data.py`) pour la reproductibilité+possibilité d'importer vos fichiers de données. Les coûts utilisent un coût de base multiplié par un facteur propre au site (terrain, loyer, accès).
- **Hypothèses :** chaque valeur est listée dans `assumptions.md` avec la manière dont elle a été estimée.

Fichiers par instance :

```
sites.csv        id, name, lat, lon, prix_construction, prix_operation, prix_mhz
zones.csv        id, name, lat, lon, population
links.csv        origine, destination, capacite, capacite_amelioration, cout_unitaire, cout_amelioration
budget.xlsx      period, budget
bands.csv        id, frequence_mhz, largeur_totale, largeur_max_site, eta_max, portee_rel, coef_prix
spectrum.csv     bande, period, largeur_totale   (optionnel : largeur de chaque bande par période)
scenarios.json   surcharges de paramètres nommées
```

Correspondance colonnes / paramètres du modèle :

| Fichier | Colonne | Paramètre |
|---|---|---|
| `sites.csv` | `prix_construction` | $f_k$ (coût de construction) |
| `sites.csv` | `prix_operation` | $o_k$ (coût d'exploitation par période) |
| `sites.csv` | `prix_mhz` | $\pi_k$ (coût du MHz par période, M2) |
| `zones.csv` | `population` | $p_z$ |
| `budget.xlsx` | `budget` | $B_t$ |
| `bands.csv` | `largeur_totale`, `largeur_max_site`, `eta_max`, `portee_rel`, `coef_prix` | $W_b$, $w^{\max}_b$, $\eta^{\max}_b$, $\theta_b$, $\kappa_b$ (M2) |
| `spectrum.csv` | `largeur_totale` | $W_{bt}$ (M2, remplace $W_b$) |

Les sites n'ont pas de colonne de capacité : la capacité radio d'un site est limitée dans M2 par la largeur maximale $w^{\max}_b$ de chaque bande (`bands.csv`).

Paramètres saisis dans l'interface : revenu annuel par personne $\rho$, rayon de couverture $R$, taux de couverture exigé $\alpha$, demande par habitant $\delta_t$.

Les coordonnées étant de simples colonnes `lat` et `lon`, la carte fonctionne pour n'importe quel endroit du monde : elle se centre sur les points chargés.

Deux instances : `small/` (5 sites, résoluble à la main pour valider Gurobi) et `main/` (environ 12 sites, 30 zones, 3 périodes).

**Vérifications du générateur :**
- Le budget cumulé permet d'atteindre la couverture exigée avec un ensemble de sites réalisable, sinon M1 est infaisable.
- La valeur de $\rho$ est calibrée avec les coûts pour que le scénario de base soit rentable, sinon le solveur ne construit presque rien (ou perd de l'argent si l'obligation est active).
- La capacité totale du backhaul permet d'écouler la charge.

---

## 8. Analyse de scénarios

Un scénario est un dictionnaire de surcharges appliquées à une copie des données de base, puis la chaîne complète est relancée :

| Scénario | Surcharge |
|---|---|
| Base | aucune |
| Revenu faible / élevé | modifier $\rho$ |
| Obligation de couverture | $\alpha$ = 0,8 / 0,9 / 0,95 |
| Rayon de couverture | modifier $R$ |
| Panne de site | retirer un site $k$ des candidats |
| Hausse de la demande | multiplier $\delta_t$ par 1,3 |
| Hausse des coûts | multiplier $q_{ij}$ ou $f_k$ par 1,25 |
| Réduction du budget | réduire $B_t$ de 20 % |
| Panne d'un lien | $w_{ij} = 0$ sur le lien, relancer M4 |

Pour chaque scénario, l'application stocke les KPI et les affiche côte à côte (tableau et graphiques en barres), avec les cartes correspondantes. Le rapport analyse pourquoi les solutions changent : quels sites sont construits plus tôt quand $\rho$ augmente, quelles zones sont abandonnées quand l'obligation est faible, quels liens saturent quand la demande monte.

### 8.1 Mise en œuvre (`scenarios.py`)

Les scénarios sont définis dans `data/scenarios.json`. Clés possibles (toutes optionnelles) :

| Clé | Effet | Exemple |
|---|---|---|
| `m1`, `m2` | surcharge des paramètres d'un module | `"m2": {"fairness_weight": 1e7}` |
| `delta_factor` | multiplie la demande par habitant $\delta_t$ | `1.3` |
| `multiply` | multiplie une colonne de données (`table.colonne`) ou le budget | `{"sites.prix_mhz": 1.25}`, `{"budget": 0.8}` |
| `remove_sites` | retire des sites candidats (panne) | `["S4"]` |
| `drop_bands` | retire des bandes de fréquences | `["B3500"]` |

```bash
python scenarios.py     # tableau comparatif + sensibilité au spectre, écrits dans results/scenarios.xlsx
```

En Python : `table, details = scenarios.run_scenarios()` (une ligne de KPI par scénario) et `scenarios.spectrum_sensitivity(factors)` (prix fantôme et trafic perdu en fonction de la largeur de spectre).

### 8.2 Résultats sur les données actuelles (M1 + M2)

| Scénario | M1 | Part servie | Pire zone | Coût spectre | Lecture |
|---|---|---|---|---|---|
| Base | S4 / S2 / S1 | 99,1 % | 9 % | 986 780 | bandes 1800 et 3500 saturées à $t=3$ |
| Demande +30 % | idem | 87,3 % | 88 % | 1 125 054 | la zone Z8, hors de portée de la 3500, est sacrifiée |
| Demande +30 % + équité | idem | 86,4 % | 30 % | 1 143 128 | ~9 Mbps perdus en plus, mais plus aucune zone abandonnée |
| Demande +30 % + service min. 60 % | idem | 86,6 % | 40 % | 1 135 916 | contrainte stricte, entre les deux |
| Spectre −20 % | idem | 89,8 % | 84 % | 901 207 | moins de spectre acheté, beaucoup plus de trafic perdu |
| Sans bande 3500 | idem | 52,2 % | 100 % | 870 000 | la 3500 porte l'essentiel du trafic |
| Prix du spectre +25 % | idem | 99,1 % | 9 % | 1 233 475 | même allocation, coût +25 % : la pénalité $M$ domine |
| Revenu 80 au lieu de 120 | idem | 99,1 % | 9 % | 986 780 | profit M1 divisé par ~2, plan inchangé (obligation de licence) |
| Panne du site S4 | infaisable | | | | sans S4, impossible d'atteindre 90 % de couverture |
| Budget −20 % | infaisable | | | | un seul site par an ne suffit plus pour la couverture exigée |

**Sensibilité au spectre (période 3, demande de base) :** tant que le spectre est inférieur à la dotation actuelle, chaque MHz retiré fait perdre environ 3,7 Mbps (prix fantômes de 100 000 à 200 000 par MHz). Au-delà de +10 %, le prix fantôme tombe à 0 et il reste 6,1 Mbps non servis : le goulot n'est plus la largeur des bandes mais la limite par site $w^{\max}_b$ du site S4. La solution est alors un site de plus (M1), pas plus de spectre.

---


## 9. Arborescence du projet

```
telecom-or-suite/
├── README.md
├── requirements.txt
├── app.py                  # application Streamlit, onglets
├── generate_data.py        # générateur avec graine + vérifications de faisabilité
├── loader.py               # lecteurs CSV / Excel / JSON + validation des colonnes
├── pipeline.py             # chargement des données, M1 -> M2 -> M3 -> M4
├── scenarios.py            # scénarios (data/scenarios.json), KPI comparés, sensibilité
├── tests/
│   └── test_m2.py          # tests unitaires de M2 (solutions calculées à la main)
├── modules/
│   ├── geo.py              # distances haversine, matrice de couverture
│   ├── m1_placement.py     # PLNE
│   ├── m2_spectrum.py      # PL
│   ├── m3_backhaul.py      # PLM
│   └── m4_rerouting.py     # PLNE
├── data/
│   ├── small/
│   ├── main/
│   └── assumptions.md
└── report/
    └── rapport.pdf
```

### État actuel et exécution

Faits : `modules/geo.py`, `modules/m1_placement.py`, `modules/m2_spectrum.py` et un `pipeline.py` minimal (chargement des données de `data/`, puis M1 -> M2).

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux/macOS : source .venv/bin/activate)
pip install gurobipy pandas numpy openpyxl
python pipeline.py
```

Tests (M2 sur des instances calculables à la main, puis non-régression sur `data/`) :

```bash
python -m unittest discover -s tests -v
```

`tests/test_m2.py` vérifie notamment : la largeur allouée ($10 / 5 = 2$ MHz), le prix fantôme exact de $W$ ($5 \times 10^5 - 100 = 499\,900$), le choix de bande selon la portée et le prix, l'égalisation des parts non servies par le terme d'équité ($u = 1 - 2/8{,}667 = 0{,}769$), l'infaisabilité de $\gamma$ trop strict, et la cohérence des tables `to_frames`.

Chaque module s'appelle aussi seul : `m1_placement.solve(params, data)` puis `m2_spectrum.solve(params, data, resultat_m1)`, où `data = pipeline.load_data()`. Les paramètres absents prennent les valeurs de `DEFAULT_PARAMS`.

Pour l'interface et l'export de M2 :

```python
from modules import m2_spectrum
tables = m2_spectrum.to_frames(res["m2"], data)        # dict de DataFrames ({} si non optimal)
m2_spectrum.export_excel(tables, "resultats_m2.xlsx")  # ou un io.BytesIO pour st.download_button
```

---

## 10. Limites et perspectives

- Petites instances uniquement, volontairement, pour que chaque résolution se termine en quelques secondes.
- Rayon de couverture unique et couverture binaire : pas de modèle de propagation ni d'interférences.
- Coûts et revenus basés sur des hypothèses, pas sur des données d'opérateur.
- Les modules sont enchaînés séquentiellement : M1 ne tient pas compte du coût de spectre ni de backhaul que les modules suivants rencontreront. Un modèle joint serait meilleur mais beaucoup plus difficile à résoudre.
- Extensions possibles : revenu variable selon les zones, portées différentes par site, tournée de maintenance avec fenêtres de temps pour M4, méthode de décomposition ou heuristique pour des instances plus grandes.