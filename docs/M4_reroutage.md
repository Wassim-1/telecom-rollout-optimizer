# Module 4 : Reroutage après panne (PLNE)

## Problème

Une panne (lien de backhaul coupé ou site hors service) casse les chemins qui
acheminaient le trafic des sites vers le nœud cœur. Le module cherche, pour
**chaque site ouvert**, un nouveau chemin **unique** (le trafic d'un site n'est
pas fractionné) vers le cœur sur le réseau restant, en respectant la capacité
des liens survivants et une limite de latence. Si aucun chemin ne convient, le
trafic du site est délesté, avec une pénalité qui dépend de sa priorité.

Le plus court chemin du README (une source $s$, le cœur $t$) est le cas
particulier à un seul site, de charge 1, sans limite de capacité
(`m4_rerouting.shortest_path`).

## Ensembles

- $N$ : nœuds (sites et nœud cœur $c$)
- $E$ : liens de backhaul (non orientés), $E^{\text{panne}} \subseteq E$ : liens en panne
- $N^{\text{panne}}$ : sites en panne (tous leurs liens tombent avec eux)
- $A$ : arcs orientés des liens survivants, chaque lien $\{i,j\}$ donne $(i,j)$ et $(j,i)$
- $K$ : sites ouverts encore en service ($k \notin N^{\text{panne}}$)

## Paramètres

| Symbole | Signification | Origine |
|---|---|---|
| $L_k$ | charge du site $k$ (Mbps) | M2 ($L_{kt}$ pour la période étudiée) |
| $C_{ij}$, $\Delta C_{ij}$ | capacité de base, capacité ajoutée par amélioration | `links.csv` |
| $u_{ij} \in \{0,1\}$ | lien amélioré | M3 |
| $\bar C_{ij} = C_{ij} + \Delta C_{ij}\,u_{ij}$ | capacité effective | calculée |
| $q_{ij}$ | coût unitaire d'acheminement | `links.csv` |
| $\mu_{ij}$ | utilisation du lien avant panne | M3 |
| $\beta$ | sensibilité du coût à la charge | interface (défaut 1) |
| $\text{coût}_{ij} = q_{ij}(1 + \beta\,\mu_{ij})$ | coût d'un arc, plus cher s'il était déjà chargé | calculé |
| $\pi_k$ | priorité du site (2 s'il passait par un lien critique de M3, sinon 1) | M3 + interface |
| $M$ | pénalité par Mbps délesté | interface (défaut $10^6$) |
| $H$ | nombre maximal de sauts (latence) | interface, optionnel |

## Variables (toutes binaires)

- $w_{ijk} \in \{0,1\}$ : 1 si l'arc $(i,j)$ est sur le chemin du site $k$
- $\delta_k \in \{0,1\}$ : 1 si le trafic du site $k$ est délesté

## Modèle

$$\min \;\; \sum_{k \in K} \sum_{(i,j) \in A} L_k\,\text{coût}_{ij}\,w_{ijk} \;+\; M \sum_{k \in K} \pi_k\,L_k\,\delta_k$$

sous les contraintes :

**Conservation du flot** (un chemin de $k$ vers le cœur, ou rien si délesté)

$$\sum_{j:(i,j)\in A} w_{ijk} - \sum_{j:(j,i)\in A} w_{jik} = \begin{cases} 1 - \delta_k & i = k \\ -(1 - \delta_k) & i = c \\ 0 & \text{sinon} \end{cases} \qquad \forall i \in N,\ k \in K$$

**Chemin élémentaire** (chaque nœud traversé au plus une fois)

$$\sum_{j:(j,i)\in A} w_{jik} \le 1 \qquad \forall i \in N,\ k \in K$$

**Capacité des liens survivants** (les deux sens partagent la capacité)

$$\sum_{k \in K} L_k\,(w_{ijk} + w_{jik}) \le \bar C_{ij} \qquad \forall \{i,j\} \in E \setminus E^{\text{panne}}$$

**Pannes** : les arcs des liens en panne et des liens touchant un site en panne
ne font pas partie de $A$, ce qui revient à $w_{ijk} = 0$ sur ces arcs.

**Latence** (optionnelle)

$$\sum_{(i,j) \in A} w_{ijk} \le H \qquad \forall k \in K$$

$$w_{ijk},\ \delta_k \in \{0,1\}$$

Un petit coût $\varepsilon = 10^{-3}$ par arc est ajouté dans le code pour qu'aucun
cycle inutile n'apparaisse quand un coût est nul.

## Pourquoi c'est un PLNE

Toutes les variables sont binaires. Le choix d'un chemin unique par site
(routage non fractionnable) combiné aux capacités en fait un problème de
multiflot entier, plus dur que $|K|$ plus courts chemins indépendants : deux
sites peuvent se disputer le même lien, et le solveur doit choisir qui passe
et qui est délesté.

## Lien avec les autres modules

| Entrée | Vient de |
|---|---|
| charges $L_k$ | M2 |
| améliorations $u_{ij}$ (capacités effectives) | M3 |
| utilisations $\mu_{ij}$ (coût selon la charge) | M3 |
| liens critiques ($\mu_{ij} \ge 0{,}8$) → priorités $\pi_k$ | M3 |

| Sortie | Usage |
|---|---|
| chemin de chaque site, sites délestés | carte et tableau |
| charge et utilisation des liens après panne | graphiques |
| KPI : trafic perdu, taux de service, coût de routage, utilisation max | comparaison de scénarios |
| sites impactés (chemin avant ≠ après) | analyse |

## Utilisation dans le code

```python
from modules import m4_rerouting as m4

data = {
    "links": links_df,                       # links.csv
    "loads": {"S1": 200, "S2": 250, ...},    # M2
    "upgrades": {("S2", "S4"): 1},           # M3
    "utilization": {("S1", "CORE"): 0.67},   # M3
}
res = m4.solve_with_failure({"failed_links": [("S4", "CORE")], "max_hops": 3}, data)
res["apres"]["sites"], res["apres"]["links"], res["apres"]["kpi"], res["comparaison"]
```

`solve(params, data)` est une fonction pure (pas d'E/S), prête à être appelée
depuis `pipeline.py` et l'interface Streamlit.

Démo autonome : `python scripts/demo_m4.py` depuis la racine (tous les scénarios de
`data/m4_scenarios.json`, export dans `results/m4_results.xlsx`). Dans la chaîne
intégrée (`pipeline.run_m4`, onglet « M4 – Panne »), les charges viennent de M2 et
l'utilisation / les améliorations de M3. La démo, elle, calcule des charges simples (zone → site le plus proche,
$\delta = 0{,}01$ Mbps/hab.) et une utilisation en étoile (chaque site sur son
lien direct vers le cœur).

## Résultats sur l'instance de test

Charges : S1 = 200, S2 = 250, S3 = 50, S4 = 320 Mbps (total 820).

| Scénario | Trafic perdu | Taux de service | Coût routage | Sites impactés |
|---|---|---|---|---|
| base | 0 | 100 % | 2873 | – |
| panne S4–CORE | 250 | 69,5 % | 2373 | S2, S4 |
| panne S4–CORE + améliorations S3–S4, S3–CORE | 0 | 100 % | 2788 | – |
| panne S2–CORE | 0 | 100 % | 3060 | S1, S2, S3 |
| double panne S2–CORE et S4–CORE | 320 | 61 % | 1908 | S1, S2, S3, S4 |
| panne du site S3 | 50 | 93,9 % | 2890 | S1, S3 |
| panne S2–CORE, max 2 sauts | 250 | 69,5 % | 1802 | S2 |

**Lecture :**
- Panne S4–CORE : S4 (priorité 2, car son lien direct était critique à 80 %)
  passe par S2. Le lien S2–CORE ne peut plus porter aussi le trafic de S2
  (320 + 250 > 350), donc S2 est délesté : le modèle sacrifie le site le moins
  prioritaire.
- Avec les améliorations de M3 sur S3–S4 et S3–CORE, la même panne ne coûte
  plus aucun trafic : c'est l'argument pour améliorer ces liens dans M3.
- Panne S2–CORE : tout le trafic est sauvé, mais il faut rerouter trois sites
  et le coût monte de 6,5 %.
- Limite de 2 sauts : le détour court S2 → S1 → CORE n'a pas la capacité
  (S1–S2 = 200 < 250) et le seul détour réalisable fait 3 sauts
  (S2 → S4 → S3 → CORE), donc S2 est délesté. La contrainte de latence a un
  coût en trafic perdu.
