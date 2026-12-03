"""Lecture et validation des données (CSV / Excel / JSON).

Chaque lecteur accepte un chemin de fichier ou un objet fichier (UploadedFile de
Streamlit, io.BytesIO muni d'un attribut .name). Le format est déduit de
l'extension : .xlsx/.xls -> Excel, sinon CSV. Toutes les erreurs sont des
ValueError avec un message en français qui nomme le fichier et la colonne fautive.
"""
import copy
import json
from pathlib import Path

import pandas as pd

import utils

DATA_DIR = Path(__file__).parent / "data"

SAMPLE_FILES = {
    "sites": DATA_DIR / "sites.csv",
    "zones": DATA_DIR / "zones.csv",
    "budget": DATA_DIR / "budget.xlsx",
    "bands": DATA_DIR / "bands.csv",
    "spectrum": DATA_DIR / "spectrum.csv",
    "links": DATA_DIR / "links.csv",
    "params": DATA_DIR / "params.json",
    "scenarios": DATA_DIR / "scenarios.json",
    "m4_scenarios": DATA_DIR / "m4_scenarios.json",
}

# Libellés français des tables (messages d'erreur, interface)
LABELS = {
    "sites": "sites", "zones": "zones", "budget": "budget", "bands": "bandes",
    "spectrum": "spectre", "links": "liens", "params": "paramètres",
    "scenarios": "scénarios", "m4_scenarios": "scénarios de panne",
}

# Tables : colonne d'index, colonnes numériques obligatoires (>= 0 sauf lat/lon), optionnelles
SCHEMAS = {
    "sites": {"index": "id", "numeric": ["lat", "lon", "prix_construction", "prix_operation"],
              "optional_numeric": ["prix_mhz"]},
    "zones": {"index": "id", "numeric": ["lat", "lon", "population"], "optional_numeric": []},
    "budget": {"index": "period", "numeric": ["budget"], "optional_numeric": []},
    "bands": {"index": "id", "numeric": ["portee_rel", "eta_max", "coef_prix", "largeur_totale",
                                         "largeur_max_site"],
              "optional_numeric": ["frequence_mhz"]},
    "spectrum": {"index": None, "text": ["bande"], "numeric": ["period", "largeur_totale"],
                 "optional_numeric": []},
    "links": {"index": None, "text": ["origine", "destination"],
              "numeric": ["capacite", "capacite_amelioration", "cout_unitaire", "cout_amelioration"],
              "optional_numeric": []},
}
SIGNED = {"lat", "lon"}          # colonnes numériques qui peuvent être négatives
REQUIRED_TABLES = ("sites", "zones", "budget")
OPTIONAL_TABLES = ("bands", "spectrum", "links")


# --------------------------------------------------------------------------------------
# Lecture brute
# --------------------------------------------------------------------------------------
def _name(src) -> str:
    return str(getattr(src, "name", src))


def _rewind(src):
    if hasattr(src, "seek"):
        src.seek(0)


def read_table(src) -> pd.DataFrame:
    """Lit un CSV ou un Excel (chemin ou objet fichier)."""
    name = _name(src)
    _rewind(src)
    try:
        if name.lower().endswith((".xlsx", ".xls")):
            return pd.read_excel(src)
        return pd.read_csv(src)
    except FileNotFoundError:
        raise ValueError(f"{Path(name).name} : fichier introuvable.") from None
    except pd.errors.EmptyDataError:
        raise ValueError(f"{Path(name).name} : le fichier est vide.") from None
    except Exception as e:  # format illisible
        raise ValueError(f"{Path(name).name} : impossible de lire le fichier ({e}).") from None


def read_json(src) -> dict:
    name = _name(src)
    _rewind(src)
    try:
        if hasattr(src, "read"):
            raw = src.read()
            text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
        else:
            text = Path(src).read_text(encoding="utf-8-sig")
        obj = json.loads(text)
    except FileNotFoundError:
        raise ValueError(f"{Path(name).name} : fichier introuvable.") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"{Path(name).name} : JSON invalide ({e}).") from None
    if not isinstance(obj, dict):
        raise ValueError(f"{Path(name).name} : le JSON doit être un objet {{...}}.")
    return obj


# --------------------------------------------------------------------------------------
# Validation d'une table
# --------------------------------------------------------------------------------------
def validate_table(df: pd.DataFrame, table: str, filename: str | None = None) -> pd.DataFrame:
    """Vérifie colonnes, types, signes et doublons ; renvoie la table indexée et typée."""
    schema = SCHEMAS[table]
    fname = filename or f"{table}"
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        raise ValueError(f"{fname} : la table est vide.")

    required = ([schema["index"]] if schema["index"] else []) + schema.get("text", []) + schema["numeric"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"{fname} : colonne(s) manquante(s) {missing} "
                         f"(colonnes attendues : {required}).")

    for col in schema["numeric"] + [c for c in schema["optional_numeric"] if c in df.columns]:
        conv = pd.to_numeric(df[col], errors="coerce")
        bad = conv.isna()
        if bad.any():
            row = int(bad.to_numpy().nonzero()[0][0]) + 2      # +2 : en-tête + base 1
            raise ValueError(f"{fname} : colonne « {col} » non numérique ou vide (ligne {row}).")
        if col not in SIGNED and (conv < 0).any():
            raise ValueError(f"{fname} : colonne « {col} » contient des valeurs négatives.")
        df[col] = conv
    for col in schema.get("text", []):
        if df[col].isna().any():
            raise ValueError(f"{fname} : colonne « {col} » contient des cellules vides.")
        df[col] = df[col].astype(str).str.strip()

    idx = schema["index"]
    if idx:
        if df[idx].isna().any():
            raise ValueError(f"{fname} : colonne « {idx} » contient des cellules vides.")
        if table == "budget":
            df[idx] = _as_periods(df[idx], fname)
        else:
            df[idx] = df[idx].astype(str).str.strip()
        dup = df[idx][df[idx].duplicated()].unique().tolist()
        if dup:
            raise ValueError(f"{fname} : identifiant(s) en double dans « {idx} » : {dup}.")
        df = df.set_index(idx)
        if table == "budget":
            try:
                df = df.sort_index()
            except TypeError:
                raise ValueError(f"{fname} : les périodes ne peuvent pas être triées "
                                 f"(mélange de nombres et de textes ?).") from None
    if table == "spectrum":
        df["period"] = _as_periods(df["period"], fname)
    if table == "bands" and (df["portee_rel"] <= 0).any():
        raise ValueError(f"{fname} : « portee_rel » doit être strictement positive.")
    if table == "bands" and (df["eta_max"] <= 0).any():
        raise ValueError(f"{fname} : « eta_max » doit être strictement positive.")
    return df


def _as_periods(col: pd.Series, fname: str) -> pd.Series:
    """Périodes entières si possible (1, 2, 3), sinon texte."""
    num = pd.to_numeric(col, errors="coerce")
    if num.notna().all():
        if (num == num.round()).all():
            return num.astype(int)
        return num
    if num.notna().any():
        raise ValueError(f"{fname} : les périodes mélangent nombres et textes ; impossible de les trier.")
    return col.astype(str).str.strip()


def load_table(src, table: str) -> pd.DataFrame:
    return validate_table(read_table(src), table, Path(_name(src)).name)


def load_sites(src):
    return load_table(src, "sites")


def load_zones(src):
    return load_table(src, "zones")


def load_budget(src) -> pd.Series:
    return load_table(src, "budget")["budget"]


def load_bands(src):
    return load_table(src, "bands")


def load_spectrum(src):
    return load_table(src, "spectrum").reset_index(drop=True)


def load_links(src):
    return load_table(src, "links").reset_index(drop=True)


def load_scenarios(src) -> dict:
    sc = read_json(src)
    for name, v in sc.items():
        if not isinstance(v, dict):
            raise ValueError(f"{Path(_name(src)).name} : le scénario « {name} » doit être un objet {{...}}.")
    return sc


def load_m4_scenarios(src) -> dict:
    return load_scenarios(src)


# --------------------------------------------------------------------------------------
# Paramètres (data/params.json)
# --------------------------------------------------------------------------------------
NETWORK_DEFAULTS = {"core": "CORE", "core_lat": None, "core_lon": None}


def default_params() -> dict:
    """Valeurs par défaut des modules (DEFAULT_PARAMS de chacun)."""
    from modules import m1_placement, m2_spectrum, m3_backhaul, m4_rerouting
    m4 = {k: v for k, v in m4_rerouting.DEFAULT_PARAMS.items() if k not in ("verbose", "core")}
    return {"m1": dict(m1_placement.DEFAULT_PARAMS), "m2": copy.deepcopy(m2_spectrum.DEFAULT_PARAMS),
            "m3": dict(m3_backhaul.DEFAULT_PARAMS), "m4": copy.deepcopy(m4),
            "network": dict(NETWORK_DEFAULTS)}


def merge_params(*layers: dict | None) -> dict:
    """Fusion par module : défauts des modules < couches suivantes (JSON, interface)."""
    out = default_params()
    for layer in layers:
        for section, values in (layer or {}).items():
            if isinstance(values, dict):
                out.setdefault(section, {}).update(copy.deepcopy(values))
            else:
                out[section] = copy.deepcopy(values)
    return out


def load_params(src=None) -> dict:
    """Lit un params.json et le fusionne avec les défauts des modules."""
    user = read_json(src) if src is not None else {}
    for section in ("m1", "m2", "m3", "m4", "network"):
        if section in user and not isinstance(user[section], dict):
            raise ValueError(f"{Path(_name(src)).name} : la section « {section} » doit être un objet {{...}}.")
    return merge_params(user)


def fit_delta(delta, n_periods: int) -> tuple[list, bool]:
    """Ajuste delta à n valeurs (une par période) en répétant la dernière valeur.

    Renvoie (liste, ajusté?) ; ajusté vaut True si la longueur d'origine était différente.
    """
    delta = list(delta or [])
    if len(delta) == n_periods:
        return [float(v) for v in delta], False
    if not delta:
        delta = [0.004]
    fitted = (delta + [delta[-1]] * n_periods)[:n_periods]
    return [float(v) for v in fitted], True


# --------------------------------------------------------------------------------------
# Jeu de données complet
# --------------------------------------------------------------------------------------
def network_info(sites: pd.DataFrame | None, network: dict | None) -> dict:
    """Position du nœud cœur pour les cartes (centroïde des sites par défaut)."""
    net = {**NETWORK_DEFAULTS, **(network or {})}
    if sites is not None and not sites.empty:
        if net.get("core_lat") is None:
            net["core_lat"] = float(sites["lat"].mean())
        if net.get("core_lon") is None:
            net["core_lon"] = float(sites["lon"].mean())
    return net


def load_all(sources: dict | None = None, *, sample: bool = False, network: dict | None = None,
             strict: bool = True) -> tuple[dict, dict]:
    """Construit le dictionnaire de données à partir de fichiers.

    sources : {"sites": src, "zones": src, "budget": src, "bands": src, "spectrum": src,
               "links": src} ; une source None = table absente.
    sample  : True -> fichiers d'exemple du dossier data/ (les sources fournies sont prioritaires).
    Renvoie (data, rapport) ; rapport[table] = "ok", "absent" ou message d'erreur.
    strict  : lève la première ValueError rencontrée au lieu de la noter dans le rapport.
    """
    src = {}
    if sample:
        src.update({t: SAMPLE_FILES[t] for t in REQUIRED_TABLES + OPTIONAL_TABLES
                    if Path(SAMPLE_FILES[t]).exists()})
    src.update({k: v for k, v in (sources or {}).items() if v is not None})

    loaders = {"sites": load_sites, "zones": load_zones, "budget": load_budget, "bands": load_bands,
               "spectrum": load_spectrum, "links": load_links}
    data, report = {}, {}
    for table, fn in loaders.items():
        if table not in src:
            data[table] = None
            report[table] = "absent"
            continue
        try:
            data[table] = fn(src[table])
            report[table] = "ok"
        except ValueError as e:
            if strict:
                raise
            data[table] = None
            report[table] = str(e)

    sites, zones = data["sites"], data["zones"]
    data["dist"] = utils.dist_matrix(sites, zones) if sites is not None and zones is not None else None
    data["network"] = network_info(sites, network)
    return data, report


# --------------------------------------------------------------------------------------
# Validations par module (appelées par pipeline.py avant chaque résolution)
# --------------------------------------------------------------------------------------
def check_m1(data: dict) -> None:
    for t in REQUIRED_TABLES:
        if data.get(t) is None:
            raise ValueError(f"M1 : la table « {LABELS[t]} » est manquante ou invalide.")
    if len(data["budget"]) == 0:
        raise ValueError("M1 : le budget ne contient aucune période.")


def check_m2(data: dict, n_periods: int | None = None, delta=None) -> None:
    check_m1(data)
    if data.get("bands") is None:
        raise ValueError("M2 : le fichier des bandes (bands.csv) est manquant ou invalide.")
    if "prix_mhz" not in data["sites"].columns:
        raise ValueError("M2 : sites.csv doit contenir la colonne « prix_mhz » (coût du MHz par site).")
    if data["bands"]["portee_rel"].max() < 1.0:
        raise ValueError("M2 : au moins une bande doit avoir portee_rel = 1 (portée égale au rayon), "
                         "sinon certaines zones couvertes ne peuvent être servies par aucune bande.")
    sp = data.get("spectrum")
    if sp is not None:
        unknown = sorted(set(sp["bande"]) - set(data["bands"].index))
        if unknown:
            raise ValueError(f"spectrum.csv : bande(s) inconnue(s) dans bands.csv : {unknown}.")
    if n_periods is not None and delta is not None and len(delta) != n_periods:
        raise ValueError(f"M2 : delta doit contenir {n_periods} valeur(s), une par période du budget "
                         f"(reçu {len(delta)}).")


def check_links(data: dict, core: str, module: str = "M3") -> None:
    links = data.get("links")
    if links is None:
        raise ValueError(f"{module} : le fichier des liens (links.csv) est manquant ou invalide.")
    nodes = set(links["origine"]) | set(links["destination"])
    if core not in nodes:
        raise ValueError(f"{module} : le nœud cœur « {core} » n'apparaît dans aucun lien de links.csv.")
    if data.get("sites") is not None:
        unknown = sorted(nodes - {core} - set(data["sites"].index))
        if unknown:
            raise ValueError(f"links.csv : nœud(s) {unknown} absent(s) de sites.csv.")


# --------------------------------------------------------------------------------------
# Compatibilité : ancienne API (sites, zones, budget)
# --------------------------------------------------------------------------------------
def load_data(sites_src=SAMPLE_FILES["sites"], zones_src=SAMPLE_FILES["zones"],
              budget_src=SAMPLE_FILES["budget"]):
    return load_sites(sites_src), load_zones(zones_src), load_budget(budget_src)
