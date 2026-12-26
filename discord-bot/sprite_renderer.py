"""Terraria wiki sprite lookup, batch CDN resolver, live Recipes API, and PNG renderers."""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import json
import logging
import os
import re
import unicodedata
from typing import Optional
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("terraria-sprites")

_INDEX_PATH = os.path.join(os.path.dirname(__file__), "wiki_index.json")
_CACHE_DIR = "/tmp/terraria_sprites"
_WIKI_API = "https://terraria.wiki.gg/api.php"
_UA = {"User-Agent": "TerrariaDiscordBot/1.2 (student-project)"}

_ITEMS: dict[str, dict[str, str]] = {}
_NAME_TO_ID: dict[str, int] = {}
_ES_TO_ID: dict[str, int] = {}
_NPCS: dict[str, dict[str, str]] = {}
_STATIONS: dict[str, str] = {}
_BOSSES: dict[str, str] = {}
_MOBS: dict[str, str] = {}
_MEM_CACHE: dict[str, bytes] = {}
_URL_CACHE: dict[str, str] = {}
_RECIPE_CACHE: dict[str, list[dict]] = {}
_HAS_RECIPE_CACHE: dict[str, bool] = {}

_ITEM_SUFFIX_RE = re.compile(r"#.*$")


def _norm(text: str) -> str:
    """Lowercases and strips Spanish accents for tolerant search."""
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _load_index() -> None:
    global _ITEMS, _NAME_TO_ID, _ES_TO_ID, _NPCS, _STATIONS, _BOSSES, _MOBS
    if _ITEMS:
        return
    try:
        with open(_INDEX_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        _ITEMS = data.get("items", {})
        _NPCS = data.get("npcs", {})
        _STATIONS = data.get("stations", {})
        _BOSSES = data.get("bosses", {})
        _MOBS = data.get("mobs", {})
        _NAME_TO_ID = {}
        _ES_TO_ID = {}
        for iid_str, info in _ITEMS.items():
            if iid_str.isdigit():
                iid = int(iid_str)
                name_low = (info.get("n") or "").strip().lower()
                if name_low and name_low not in _NAME_TO_ID:
                    _NAME_TO_ID[name_low] = iid
                es_norm = _norm(info.get("es") or "")
                if es_norm and es_norm not in _ES_TO_ID:
                    _ES_TO_ID[es_norm] = iid
        log.info(
            "Índice wiki cargado: %d ítems, %d NPCs, %d estaciones, %d jefes.",
            len(_ITEMS),
            len(_NPCS),
            len(_STATIONS),
            len(_BOSSES),
        )
    except Exception as exc:
        log.warning("No se pudo cargar wiki_index.json: %s", exc)


_load_index()


def wiki_file_url(filename: str) -> str:
    clean = filename.strip().replace(" ", "_")
    return f"https://terraria.wiki.gg/wiki/Special:FilePath/{quote(clean)}"


def wiki_page_url(title: str) -> str:
    clean = title.strip().replace(" ", "_")
    return f"https://terraria.wiki.gg/wiki/{quote(clean)}"


def wiki_page_url_es(title_en: str) -> str:
    """Returns a direct Spanish Terraria Wiki URL when available."""
    _load_index()
    clean = title_en.strip()
    low = clean.lower()
    iid = _NAME_TO_ID.get(low)
    if iid is not None:
        info = _ITEMS.get(str(iid)) or {}
        es_page = info.get("p") or info.get("es")
        if es_page:
            return f"https://terraria.wiki.gg/es/wiki/{quote(es_page.strip().replace(' ', '_'))}"
    if low in _NPCS and _NPCS[low].get("n"):
        return f"https://terraria.wiki.gg/es/wiki/{quote(_NPCS[low]['n'].strip().replace(' ', '_'))}"
    if low in _BOSSES:
        b = _BOSSES[low].split(" (")[0].strip()
        return f"https://terraria.wiki.gg/es/wiki/{quote(b.replace(' ', '_'))}"
    return f"https://terraria.wiki.gg/es/wiki/{quote(clean.replace(' ', '_'))}"


def get_item_info(item_id: int) -> Optional[dict[str, str]]:
    _load_index()
    return _ITEMS.get(str(item_id))


def get_item_id_by_name(name_en: str) -> Optional[int]:
    _load_index()
    return _NAME_TO_ID.get(name_en.strip().lower())


def get_item_sprite_filename(item_id: int) -> Optional[str]:
    info = get_item_info(item_id)
    if not info or not info.get("i"):
        return None
    return info["i"].strip()


def get_item_sprite_url(item_id: int) -> Optional[str]:
    fname = get_item_sprite_filename(item_id)
    if not fname:
        return None
    return _URL_CACHE.get(fname) or wiki_file_url(fname)


def get_item_display_name(item_id: int, spanish_map: dict[int, str]) -> str:
    """Prefers official in-game Spanish from wiki_index.json, then fallback map, then English."""
    info = get_item_info(item_id)
    if info and info.get("es"):
        return info["es"]
    if item_id in spanish_map:
        return spanish_map[item_id]
    if info and info.get("n"):
        return info["n"]
    return f"ID #{item_id}"


def translate_en_item_name(name_en: str, spanish_map: dict[int, str]) -> str:
    """Translates English item names (including 'Any ...' recipe groups) into Spanish."""
    _load_index()
    clean = name_en.strip()
    if not clean:
        return clean
    low = clean.lower()
    if low.startswith("any "):
        rest = clean[4:].strip()
        rest_tr = translate_en_item_name(rest, spanish_map)
        return f"Cualquier {rest_tr}"
    iid = _NAME_TO_ID.get(low)
    if iid is not None:
        return get_item_display_name(iid, spanish_map)
    if low in _STATIONS:
        return _STATIONS[low]
    return clean


def translate_station(station_en: str) -> str:
    """Translates Terraria crafting station strings (single or compound) into Spanish."""
    _load_index()
    clean = (station_en or "").strip()
    if not clean:
        return "A mano"
    low = clean.lower()
    if low in _STATIONS:
        return _STATIONS[low]
    # Try splitting compound station lists like "Iron Anvil and Chair" or "Furnace or Hellforge"
    parts = re.split(r"(\s+(?:and|or)\s+|,\s*)", clean, flags=re.I)
    if len(parts) > 1:
        out: list[str] = []
        for p in parts:
            pl = p.strip().lower()
            if pl == "and":
                out.append(" y ")
            elif pl == "or":
                out.append(" o ")
            elif p.strip() == ",":
                out.append(", ")
            elif pl:
                if pl in _STATIONS:
                    out.append(_STATIONS[pl])
                elif pl in _NAME_TO_ID:
                    out.append(get_item_display_name(_NAME_TO_ID[pl], {}))
                else:
                    out.append(p.strip())
        return "".join(out).strip()
    iid = _NAME_TO_ID.get(low)
    if iid is not None:
        return get_item_display_name(iid, {})
    return clean


def translate_boss_name(boss_en: str) -> str:
    _load_index()
    clean = (boss_en or "").strip()
    low = clean.lower()
    if low in _BOSSES:
        return _BOSSES[low]
    return {
        "retinazer": "Retinazer (Los Gemelos)",
        "spazmatism": "Espasmatismo (Los Gemelos)",
    }.get(low, clean)


def translate_mob_name(mob_en: str) -> str:
    _load_index()
    clean = (mob_en or "").strip()
    low = clean.lower()
    if low in _BOSSES:
        return _BOSSES[low]
    if low in _MOBS:
        return _MOBS[low]
    if low in _NPCS:
        return _NPCS[low]["n"]
    return clean


def search_item_ids(query: str, spanish_map: dict[int, str]) -> set[int]:
    """Matches item IDs by official Spanish name (accent-insensitive), fallback map, English, or numeric ID."""
    _load_index()
    raw = query.strip()
    if not raw:
        return set()
    if raw.isdigit():
        return {int(raw)}
    qn = _norm(raw)
    ql = raw.lower()
    matches: set[int] = set()
    for iid, es_name in spanish_map.items():
        if qn in _norm(es_name):
            matches.add(iid)
    for iid_str, info in _ITEMS.items():
        if not iid_str.isdigit():
            continue
        es_val = info.get("es") or ""
        en_val = info.get("n") or ""
        if (es_val and qn in _norm(es_val)) or ql in en_val.lower():
            matches.add(int(iid_str))
    return matches


def resolve_item_name_en(
    query: str,
    spanish_map: dict[int, str],
    aliases: dict[str, str],
) -> Optional[tuple[Optional[int], str]]:
    """Resolves a user query (ID, Spanish alias, official Spanish, fallback map, or English) to (item_id, english_name)."""
    _load_index()
    raw = query.strip()
    if not raw:
        return None
    low = raw.lower()
    qn = _norm(raw)

    if low.isdigit():
        info = _ITEMS.get(low)
        if info and info.get("n"):
            return int(low), info["n"]
        return None

    # 1. Explicit Spanish aliases (accent-insensitive)
    for k, en in aliases.items():
        if _norm(k) == qn:
            return _NAME_TO_ID.get(en.lower()), en

    # 2. Exact English wiki name
    if low in _NAME_TO_ID:
        iid = _NAME_TO_ID[low]
        return iid, _ITEMS[str(iid)]["n"]

    # 3. Exact official Spanish name in wiki_index.json
    if qn in _ES_TO_ID:
        iid = _ES_TO_ID[qn]
        return iid, _ITEMS[str(iid)]["n"]

    # 4. Exact Spanish ITEM_NAMES match
    for iid, es_name in spanish_map.items():
        if _norm(es_name) == qn and str(iid) in _ITEMS:
            return iid, _ITEMS[str(iid)]["n"]

    # 5. Partial Spanish alias
    for k, en in aliases.items():
        if qn in _norm(k):
            return _NAME_TO_ID.get(en.lower()), en

    # 6. Prefix / substring official Spanish match
    es_prefix: list[tuple[int, str]] = []
    es_sub: list[tuple[int, str]] = []
    for iid_str, info in _ITEMS.items():
        if not iid_str.isdigit():
            continue
        es_val = info.get("es") or ""
        if not es_val:
            continue
        en_norm = _norm(es_val)
        if en_norm.startswith(qn):
            es_prefix.append((int(iid_str), info["n"]))
        elif qn in en_norm:
            es_sub.append((int(iid_str), info["n"]))
    if es_prefix:
        es_prefix.sort(key=lambda x: len(_ITEMS[str(x[0])].get("es", x[1])))
        return es_prefix[0]
    if es_sub:
        es_sub.sort(key=lambda x: len(_ITEMS[str(x[0])].get("es", x[1])))
        return es_sub[0]

    # 7. Partial Spanish ITEM_NAMES match
    es_hits = [
        (iid, _ITEMS[str(iid)]["n"])
        for iid, es_name in spanish_map.items()
        if qn in _norm(es_name) and str(iid) in _ITEMS
    ]
    if es_hits:
        es_hits.sort(key=lambda x: len(x[1]))
        return es_hits[0]

    # 8. Prefix/substring English match
    en_prefix = [
        (int(k), v["n"])
        for k, v in _ITEMS.items()
        if k.isdigit() and v.get("n", "").lower().startswith(low)
    ]
    if en_prefix:
        en_prefix.sort(key=lambda x: len(x[1]))
        return en_prefix[0]

    en_sub = [
        (int(k), v["n"])
        for k, v in _ITEMS.items()
        if k.isdigit() and low in v.get("n", "").lower()
    ]
    if en_sub:
        en_sub.sort(key=lambda x: len(x[1]))
        return en_sub[0]

    return None


def get_craft_autocomplete(
    query: str,
    presets: list[tuple[str, str]],
    spanish_map: dict[int, str],
) -> list[tuple[str, str]]:
    """Returns up to 25 (Spanish display label, english_name) suggestions."""
    _load_index()
    raw = query.strip()
    qn = _norm(raw)
    ql = raw.lower()
    out: list[tuple[str, str]] = []
    seen_en: set[str] = set()

    for label, en in presets:
        if not qn or qn in _norm(label) or ql in en.lower():
            out.append((label[:100], en))
            seen_en.add(en.lower())
        if len(out) >= 25:
            return out

    if not qn:
        return out

    # Search official Spanish names first (accent-insensitive)
    es_matches: list[tuple[int, str, str]] = []
    for iid_str, info in _ITEMS.items():
        if not iid_str.isdigit():
            continue
        en = info.get("n") or ""
        if not en or en.lower() in seen_en:
            continue
        es_name = info.get("es") or spanish_map.get(int(iid_str)) or ""
        if es_name and qn in _norm(es_name):
            es_matches.append((0 if _norm(es_name).startswith(qn) else 1, es_name, en))
    es_matches.sort(key=lambda t: (t[0], len(t[1])))
    for _, es_name, en in es_matches:
        if en.lower() not in seen_en:
            out.append((es_name[:100], en))
            seen_en.add(en.lower())
        if len(out) >= 25:
            return out

    # Fallback: match English input but display official Spanish label
    en_hits: list[tuple[int, str, str]] = []
    for iid_str, info in _ITEMS.items():
        if not iid_str.isdigit():
            continue
        en = info.get("n") or ""
        if en and en.lower() not in seen_en and ql in en.lower():
            disp = info.get("es") or spanish_map.get(int(iid_str)) or en
            en_hits.append((0 if en.lower().startswith(ql) else 1, disp, en))
    en_hits.sort(key=lambda t: (t[0], len(t[1])))
    for _, disp, en in en_hits:
        out.append((disp[:100], en))
        if len(out) >= 25:
            break
    return out


def get_npc_display_and_file(npc_raw: str) -> tuple[str, Optional[str]]:
    """Parses Terraria NPC arrival strings like 'Andrew the Guide' or 'Traveling Merchant'."""
    _load_index()
    clean = npc_raw.strip()
    if " the " in clean:
        personal, role_en = clean.split(" the ", 1)
        role_key = role_en.strip().lower()
        entry = _NPCS.get(role_key)
        if entry:
            return f"{personal.strip()} ({entry['n']})", entry["i"]
        return clean, f"{role_en.strip()}.png"

    entry = _NPCS.get(clean.lower())
    if entry:
        return entry["n"], entry["i"]
    return clean, f"{clean}.png"


def get_npc_display_and_url(npc_name_en: str) -> tuple[str, Optional[str]]:
    """Backward-compatible wrapper returning (display_name, url)."""
    display, fname = get_npc_display_and_file(npc_name_en)
    if not fname:
        return display, None
    return display, _URL_CACHE.get(fname) or wiki_file_url(fname)


async def resolve_wiki_image_urls(
    session: Optional[aiohttp.ClientSession], filenames: list[str]
) -> dict[str, str]:
    """Resolves wiki filenames to direct static /images/... CDN URLs in batches of 50."""
    results: dict[str, str] = {}
    missing: list[str] = []
    seen: set[str] = set()
    for fn in filenames:
        if not fn:
            continue
        clean = fn.strip()
        if clean in _URL_CACHE:
            results[clean] = _URL_CACHE[clean]
        elif clean not in seen:
            seen.add(clean)
            missing.append(clean)

    if not missing or session is None:
        return results

    for i in range(0, len(missing), 50):
        chunk = missing[i : i + 50]
        title_map: dict[str, str] = {}
        titles_param: list[str] = []
        for fn in chunk:
            t = f"File:{fn}"
            titles_param.append(t)
            title_map[t.replace("_", " ").lower()] = fn

        params = {
            "action": "query",
            "titles": "|".join(titles_param),
            "prop": "imageinfo",
            "iiprop": "url",
            "format": "json",
        }
        try:
            async with session.get(
                _WIKI_API, params=params, headers=_UA, timeout=aiohttp.ClientTimeout(total=12)
            ) as resp:
                if resp.status != 200:
                    log.debug("imageinfo batch HTTP %s", resp.status)
                    continue
                data = await resp.json()
        except Exception as exc:
            log.debug("imageinfo batch falló: %s", exc)
            continue

        query_obj = data.get("query") or {}
        norm_rev: dict[str, str] = {}
        for n in query_obj.get("normalized") or []:
            src = (n.get("from") or "").replace("_", " ").lower()
            dst = (n.get("to") or "").replace("_", " ").lower()
            if src in title_map:
                norm_rev[dst] = title_map[src]

        for page in (query_obj.get("pages") or {}).values():
            ii = page.get("imageinfo")
            if not ii:
                continue
            cdn_url = ii[0].get("url")
            if not cdn_url:
                continue
            pkey = (page.get("title") or "").replace("_", " ").lower()
            orig_fn = title_map.get(pkey) or norm_rev.get(pkey)
            if orig_fn:
                _URL_CACHE[orig_fn] = cdn_url
                results[orig_fn] = cdn_url

    return results


def _cache_path(key: str) -> str:
    os.makedirs(_CACHE_DIR, exist_ok=True)
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
    return os.path.join(_CACHE_DIR, f"{digest}.png")


async def fetch_sprite_bytes(
    session: Optional[aiohttp.ClientSession], url: str, cache_key: Optional[str] = None
) -> Optional[bytes]:
    ck = cache_key or url
    if ck in _MEM_CACHE:
        return _MEM_CACHE[ck]
    cpath = _cache_path(ck)
    if os.path.exists(cpath):
        try:
            with open(cpath, "rb") as f:
                raw = f.read()
            if raw:
                _MEM_CACHE[ck] = raw
                return raw
        except Exception:
            pass
    if session is None:
        return None
    for attempt in range(2):
        try:
            async with session.get(
                url, headers=_UA, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200 and "image" in resp.headers.get("Content-Type", ""):
                    raw = await resp.read()
                    if raw:
                        _MEM_CACHE[ck] = raw
                        try:
                            with open(cpath, "wb") as f:
                                f.write(raw)
                        except Exception:
                            pass
                        return raw
                if resp.status == 429 and attempt == 0:
                    await asyncio.sleep(1.0)
                    continue
                break
        except Exception as exc:
            log.debug("Sprite fetch falló (%s): %s", url, exc)
            break
    return None


async def fetch_sprites_for_ids(
    session: Optional[aiohttp.ClientSession], item_ids: set[int]
) -> dict[int, bytes]:
    """Batch-resolves CDN URLs in 1-2 calls and downloads item sprites cleanly."""
    _load_index()
    results: dict[int, bytes] = {}
    need_download: list[tuple[int, str]] = []

    for iid in item_ids:
        fname = get_item_sprite_filename(iid)
        if not fname:
            continue
        ck = f"item:{fname}"
        if ck in _MEM_CACHE:
            results[iid] = _MEM_CACHE[ck]
            continue
        cpath = _cache_path(ck)
        if os.path.exists(cpath):
            try:
                with open(cpath, "rb") as f:
                    raw = f.read()
                if raw:
                    _MEM_CACHE[ck] = raw
                    results[iid] = raw
                    continue
            except Exception:
                pass
        need_download.append((iid, fname))

    if not need_download:
        return results

    resolved = await resolve_wiki_image_urls(session, [fn for _, fn in need_download])
    sem = asyncio.Semaphore(6)

    async def _one(iid: int, fname: str) -> None:
        url = resolved.get(fname) or wiki_file_url(fname)
        async with sem:
            raw = await fetch_sprite_bytes(session, url, cache_key=f"item:{fname}")
            if raw:
                results[iid] = raw

    await asyncio.gather(*(_one(iid, fn) for iid, fn in need_download))
    return results


async def fetch_sprites_for_chests(
    session: Optional[aiohttp.ClientSession], chests: list[dict]
) -> dict[int, bytes]:
    unique_ids: set[int] = set()
    for c in chests:
        for it in c.get("items") or []:
            unique_ids.add(int(it["id"]))
    return await fetch_sprites_for_ids(session, unique_ids)


# --- Live Terraria Wiki Recipes Cargo API ---
def _clean_wiki_item_name(raw: str) -> str:
    cleaned = html.unescape(raw).strip()
    cleaned = _ITEM_SUFFIX_RE.sub("", cleaned).strip()
    return cleaned


_UNCRAFT_SUFFIXES = (" wall", " platform", " fence", " shelf", " beam")


def _is_uncraft_recipe(ings: list[dict]) -> bool:
    if not ings or len(ings) != 1:
        return False
    nm = (ings[0].get("name") or "").strip().lower()
    return nm.endswith(_UNCRAFT_SUFFIXES)


async def fetch_wiki_recipes(
    session: Optional[aiohttp.ClientSession], item_name_en: str
) -> list[dict]:
    """Fetches crafting recipes for any item directly from terraria.wiki.gg Cargo API."""
    _load_index()
    key = item_name_en.strip().lower()
    if key in _RECIPE_CACHE:
        return _RECIPE_CACHE[key]
    if session is None:
        return []

    escaped = item_name_en.strip().replace('"', '\\"')
    params = {
        "action": "cargoquery",
        "tables": "Recipes",
        "fields": "result,resultid,amount,station,args",
        "where": f'result="{escaped}"',
        "limit": "25",
        "format": "json",
    }
    try:
        async with session.get(
            _WIKI_API, params=params, headers=_UA, timeout=aiohttp.ClientTimeout(total=12)
        ) as resp:
            if resp.status != 200:
                return []
            data = await resp.json()
    except Exception as exc:
        log.warning("Cargo Recipes query falló (%s): %s", item_name_en, exc)
        return []

    recipes: list[dict] = []
    seen_sigs: set[tuple] = set()
    for row in data.get("cargoquery") or []:
        t = row.get("title") or {}
        raw_args = html.unescape(str(t.get("args") or ""))
        station = html.unescape(str(t.get("station") or "Mano")).strip() or "Mano"
        if "#i:old" in raw_args.lower() or station.lower() == "shimmer":
            continue

        ings: list[dict] = []
        sig_parts: list[tuple[str, int]] = []
        for part in raw_args.split("^"):
            part = part.strip()
            if not part:
                continue
            pieces = part.split("¦")
            ing_name = _clean_wiki_item_name(pieces[0])
            if not ing_name:
                continue
            qty = 1
            if len(pieces) > 1:
                q_str = re.sub(r"[^\d]", "", pieces[1])
                if q_str.isdigit():
                    qty = max(1, int(q_str))
            iid = _NAME_TO_ID.get(ing_name.lower())
            ings.append({"name": ing_name, "id": iid, "qty": qty})
            sig_parts.append((ing_name.lower(), qty))

        if not ings:
            continue
        sig = tuple(sorted(sig_parts))
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)

        res_name = html.unescape(str(t.get("result") or item_name_en)).strip()
        rid_raw = str(t.get("resultid") or "").strip()
        res_id = int(rid_raw) if rid_raw.isdigit() else (_NAME_TO_ID.get(res_name.lower()) or 0)
        amt_raw = str(t.get("amount") or "1").strip()
        amt = int(amt_raw) if amt_raw.isdigit() else 1

        recipes.append(
            {
                "result": res_name,
                "result_id": res_id,
                "amount": amt,
                "station": station,
                "ingredients": ings,
            }
        )

    recipes.sort(key=lambda r: 1 if _is_uncraft_recipe(r.get("ingredients") or []) else 0)
    _RECIPE_CACHE[key] = recipes
    _HAS_RECIPE_CACHE[key] = bool(recipes)
    return recipes


async def check_which_have_recipes(
    session: Optional[aiohttp.ClientSession], names: list[str]
) -> set[str]:
    """Batch checks which ingredient names have their own crafting recipe on terraria.wiki.gg."""
    _load_index()
    craftable: set[str] = set()
    to_query: list[str] = []
    seen: set[str] = set()
    for nm in names:
        clean = nm.strip()
        low = clean.lower()
        if (
            not clean
            or low.startswith("any ")
            or low.endswith(" ore")
            or low in _STOP_LEAF_ITEMS
            or low in seen
        ):
            continue
        seen.add(low)
        if low in _HAS_RECIPE_CACHE:
            if _HAS_RECIPE_CACHE[low]:
                craftable.add(clean)
        else:
            to_query.append(clean)

    if to_query and session is not None:
        in_clause = ",".join('"' + n.replace('"', '\\"') + '"' for n in to_query[:30])
        params = {
            "action": "cargoquery",
            "tables": "Recipes",
            "fields": "result,station,args",
            "where": f"result IN ({in_clause})",
            "limit": "100",
            "format": "json",
        }
        found_low: set[str] = set()
        try:
            async with session.get(
                _WIKI_API, params=params, headers=_UA, timeout=aiohttp.ClientTimeout(total=12)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    for row in data.get("cargoquery") or []:
                        t = row.get("title") or {}
                        raw_args = html.unescape(str(t.get("args") or ""))
                        station = str(t.get("station") or "").strip().lower()
                        if "#i:old" in raw_args.lower() or station == "shimmer":
                            continue
                        ing_list: list[dict] = []
                        for part in raw_args.split("^"):
                            part = part.strip()
                            if not part:
                                continue
                            nm = _clean_wiki_item_name(part.split("¦")[0])
                            if nm:
                                ing_list.append({"name": nm})
                        if not ing_list or _is_uncraft_recipe(ing_list):
                            continue
                        rname = html.unescape(str(t.get("result") or "")).strip().lower()
                        if rname:
                            found_low.add(rname)
        except Exception as exc:
            log.debug("Batch check_which_have_recipes falló: %s", exc)

        for n in to_query[:30]:
            has = n.lower() in found_low
            _HAS_RECIPE_CACHE[n.lower()] = has
            if has:
                craftable.add(n)

    return craftable


# --- Fonts & Drawing Helpers ---
def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _load_font_regular(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return _load_font(size)


def _draw_text_outline(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int, int] = (255, 255, 255, 255),
    outline: tuple[int, int, int, int] = (15, 20, 38, 255),
) -> None:
    x, y = xy
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=outline)
    draw.text((x, y), text, font=font, fill=fill)


def _paste_sprite(
    img: Image.Image,
    raw: Optional[bytes],
    box_x: int,
    box_y: int,
    box_size: int,
    pad: int = 12,
    y_offset: int = 0,
) -> bool:
    if not raw:
        return False
    try:
        sp = Image.open(io.BytesIO(raw)).convert("RGBA")
        max_dim = box_size - pad
        sw, sh = sp.size
        if sw <= 0 or sh <= 0:
            return False
        scale = min(max_dim / sw, max_dim / sh)
        if scale >= 1.5:
            scale = min(scale, max(1.0, float(int(scale))))
        nw = max(1, int(round(sw * scale)))
        nh = max(1, int(round(sh * scale)))
        sp = sp.resize((nw, nh), Image.NEAREST)
        px = box_x + (box_size - nw) // 2
        py = box_y + (box_size - nh) // 2 + y_offset
        img.alpha_composite(sp, (px, py))
        return True
    except Exception:
        return False


def render_chest_grid_png(
    chest: dict,
    sprites: dict[int, bytes],
    title_override: Optional[str] = None,
) -> bytes:
    """Renders a crisp Terraria-style 10x4 chest inventory PNG."""
    cols, rows = 10, 4
    slot_size = 56
    gap = 6
    pad = 16
    header_h = 34

    width = pad * 2 + cols * slot_size + (cols - 1) * gap
    height = pad * 2 + header_h + rows * slot_size + (rows - 1) * gap

    img = Image.new("RGBA", (width, height), (24, 30, 62, 255))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        (2, 2, width - 3, height - 3),
        radius=12,
        fill=(28, 36, 74, 255),
        outline=(86, 108, 176, 255),
        width=2,
    )

    title_font = _load_font(16)
    count_font = _load_font(13)
    id_font = _load_font(10)

    items = chest.get("items") or []
    name = (chest.get("name") or "").strip() or "Cofre"
    x_c, y_c = chest.get("x", 0), chest.get("y", 0)
    title = title_override or f"{name} ({x_c}, {y_c}) — {len(items)}/40 slots"
    _draw_text_outline(draw, (pad, pad), title, title_font, fill=(255, 232, 130, 255))

    y0 = pad + header_h
    for idx in range(cols * rows):
        r, c = divmod(idx, cols)
        sx = pad + c * (slot_size + gap)
        sy = y0 + r * (slot_size + gap)
        draw.rounded_rectangle(
            (sx, sy, sx + slot_size, sy + slot_size),
            radius=8,
            fill=(49, 60, 120, 255),
            outline=(92, 110, 180, 255),
            width=2,
        )
        if idx >= len(items):
            continue
        it = items[idx]
        iid = int(it["id"])
        stack = int(it["stack"])
        ok = _paste_sprite(
            img,
            sprites.get(iid),
            sx,
            sy,
            slot_size,
            pad=14,
            y_offset=(-3 if stack > 1 else 0),
        )
        if not ok:
            _draw_text_outline(draw, (sx + 6, sy + 18), f"#{iid}", id_font)

        if stack > 1:
            txt = str(stack)
            bbox = draw.textbbox((0, 0), txt, font=count_font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            _draw_text_outline(
                draw,
                (sx + slot_size - tw - 5, sy + slot_size - th - 6),
                txt,
                count_font,
            )

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def render_craft_card_png(
    result_name: str,
    result_id: int,
    station: str,
    ingredients: list[dict],
    sprites: dict[int, bytes],
    user_owned: set[int],
    base_totals: dict[int, int],
    craftable_names: set[str],
    owner_label: str,
    spanish_map: dict[int, str],
) -> bytes:
    """Renders a visual Terraria crafting tracker card with real item sprites."""
    width = 700
    pad = 16
    header_h = 76
    col_gap = 12
    row_gap = 10
    card_w = (width - pad * 2 - col_gap) // 2
    card_h = 58
    cols = 2
    n_ing = max(1, len(ingredients))
    rows = (n_ing + cols - 1) // cols
    footer_h = 26
    height = pad + header_h + 10 + rows * card_h + (rows - 1) * row_gap + footer_h + pad

    img = Image.new("RGBA", (width, height), (20, 26, 54, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        (2, 2, width - 3, height - 3),
        radius=14,
        fill=(26, 33, 68, 255),
        outline=(86, 108, 176, 255),
        width=2,
    )

    title_font = _load_font(19)
    sub_font = _load_font_regular(12)
    name_font = _load_font(13)
    badge_font = _load_font(13)
    id_font = _load_font(10)

    # Header sprite box
    hx, hy, hs = pad, pad + 8, 56
    draw.rounded_rectangle(
        (hx, hy, hx + hs, hy + hs),
        radius=10,
        fill=(46, 58, 114, 255),
        outline=(255, 215, 100, 255),
        width=2,
    )
    if not _paste_sprite(img, sprites.get(result_id), hx, hy, hs, pad=10):
        _draw_text_outline(draw, (hx + 8, hy + 20), f"#{result_id}" if result_id else "?", id_font)

    display_title = (
        get_item_display_name(result_id, spanish_map)
        if result_id > 0
        else translate_en_item_name(result_name, spanish_map)
    )
    header_title = display_title
    if len(header_title) > 36:
        header_title = header_title[:35] + "…"
    _draw_text_outline(draw, (hx + hs + 12, hy), header_title, title_font, fill=(255, 232, 130, 255))
    station_es = translate_station(station)
    draw.text(
        (hx + hs + 12, hy + 25),
        f"Se fabrica en: {station_es}"[:58],
        font=sub_font,
        fill=(195, 208, 240, 255),
    )
    draw.text(
        (hx + hs + 12, hy + 42),
        f"Progreso de: {owner_label[:32]}",
        font=sub_font,
        fill=(165, 200, 245, 255),
    )

    # Count ready ingredients
    ready_count = 0
    for ing in ingredients:
        iid = ing.get("id")
        qty_req = int(ing.get("qty", 1))
        owned = iid is not None and iid in user_owned
        in_base = iid is not None and base_totals.get(iid, 0) >= qty_req
        if owned or in_base:
            ready_count += 1
    done_all = ready_count == len(ingredients) and len(ingredients) > 0

    badge_txt = f"{ready_count}/{len(ingredients)} listas"
    bb = draw.textbbox((0, 0), badge_txt, font=badge_font)
    bw = (bb[2] - bb[0]) + 22
    bx = width - pad - bw
    by = hy + 14
    draw.rounded_rectangle(
        (bx, by, bx + bw, by + 28),
        radius=12,
        fill=(38, 138, 78, 255) if done_all else (66, 78, 128, 255),
        outline=(87, 242, 135, 255) if done_all else (120, 140, 205, 255),
        width=2,
    )
    draw.text((bx + 11, by + 6), badge_txt, font=badge_font, fill=(255, 255, 255, 255))

    # Divider
    div_y = pad + header_h
    draw.line((pad, div_y, width - pad, div_y), fill=(72, 90, 150, 255), width=1)

    craft_low = {n.lower() for n in craftable_names}
    y_start = div_y + 10
    for idx, ing in enumerate(ingredients):
        r, c = divmod(idx, cols)
        cx = pad + c * (card_w + col_gap)
        cy = y_start + r * (card_h + row_gap)

        iid = ing.get("id")
        ing_en = ing["name"]
        qty_req = int(ing.get("qty", 1))
        base_qty = base_totals.get(iid, 0) if iid is not None else 0
        owned = iid is not None and iid in user_owned
        in_base = base_qty >= qty_req
        has_sub = ing_en.lower() in craft_low

        if owned or in_base:
            fill_c = (28, 66, 56, 255)
            out_c = (87, 242, 135, 255)
            slot_fill = (35, 86, 68, 255)
        else:
            fill_c = (36, 44, 86, 255)
            out_c = (78, 92, 148, 255)
            slot_fill = (48, 58, 112, 255)

        draw.rounded_rectangle((cx, cy, cx + card_w, cy + card_h), radius=10, fill=fill_c, outline=out_c, width=2)
        slot_s = 44
        sx, sy = cx + 7, cy + (card_h - slot_s) // 2
        draw.rounded_rectangle((sx, sy, sx + slot_s, sy + slot_s), radius=7, fill=slot_fill, outline=out_c, width=1)

        if iid is not None:
            if not _paste_sprite(img, sprites.get(iid), sx, sy, slot_s, pad=8):
                _draw_text_outline(draw, (sx + 4, sy + 15), f"#{iid}", id_font)
        else:
            _draw_text_outline(draw, (sx + 10, sy + 15), "Var.", id_font)

        ing_disp = (
            get_item_display_name(iid, spanish_map)
            if iid is not None
            else translate_en_item_name(ing_en, spanish_map)
        )
        if qty_req > 1:
            ing_disp = f"{ing_disp} ×{qty_req}"
        if len(ing_disp) > 28:
            ing_disp = ing_disp[:27] + "…"

        tx = sx + slot_s + 10
        draw.text((tx, cy + 9), ing_disp, font=name_font, fill=(245, 248, 255, 255))

        if owned and in_base:
            status_txt = f"OK (Tu inv + Base: {base_qty}x)"
            st_color = (120, 250, 165, 255)
        elif owned:
            status_txt = "OK (Tu inventario)"
            st_color = (120, 250, 165, 255)
        elif in_base:
            status_txt = f"OK (En base: {base_qty}x)"
            st_color = (120, 250, 165, 255)
        elif base_qty > 0:
            status_txt = f"Falta ({base_qty}/{qty_req} en base)"
            st_color = (255, 210, 110, 255)
        else:
            status_txt = "Falta · tiene sub-receta" if has_sub else "Falta · ver dónde conseguir"
            st_color = (176, 190, 224, 255)
        draw.text((tx, cy + 31), status_txt[:34], font=sub_font, fill=st_color)

    draw.text(
        (pad, height - pad - 14),
        "Usa los menús de abajo para marcar piezas, abrir sub-recetas o ver dónde conseguirlas.",
        font=sub_font,
        fill=(152, 168, 210, 255),
    )

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


# --- v8 Additions: Live Wiki Drops, Recursive Base Materials & Timelapse GIF ---
import math

_DROPS_CACHE: dict[str, list[dict]] = {}

_STOP_LEAF_ITEMS: set[str] = {
    "wood",
    "glass",
    "bottle",
    "bottled water",
    "water",
    "lava",
    "honey",
    "gel",
    "torch",
    "cobweb",
    "silk",
    "chain",
    "stone block",
    "dirt block",
    "mud block",
    "sand block",
    "clay block",
    "obsidian",
    "mushroom",
    "glowing mushroom",
    "copper coin",
    "silver coin",
    "gold coin",
    "platinum coin",
    "fall star",
    "fallen star",
    "lens",
    "bone",
    "stinger",
    "jungle spores",
    "vine",
    "feather",
    "coral",
    "shark fin",
    "amber",
    "ruby",
    "diamond",
    "emerald",
    "sapphire",
    "topaz",
    "amethyst",
    "hellstone",
    "meteorite",
    "demonite ore",
    "crimtane ore",
    "soul of light",
    "soul of night",
    "soul of flight",
    "soul of fright",
    "soul of might",
    "soul of sight",
    "cursed flame",
    "ichor",
    "pixie dust",
    "crystal shard",
    "ectoplasm",
    "luminite",
    "chlorophyte ore",
}

_CRIMSON_MARKERS = ("blood butcherer", "crimtane", "tissue sample", "vertebra", "ichor", "bloody spine")
_CORRUPT_MARKERS = ("light's bane", "demonite", "shadow scale", "rotten chunk", "cursed flame", "worm food")


def _extract_span_by_class(raw: str, cls_name: str) -> Optional[str]:
    """Extracts the inner HTML of the first <span class='...cls_name...'> handling nested spans."""
    pat = re.compile(rf'<span\b[^>]*class="[^"]*\b{re.escape(cls_name)}\b[^"]*"[^>]*>', re.I)
    m = pat.search(raw)
    if not m:
        return None
    start = m.end()
    depth = 1
    tag_re = re.compile(r"<(/?)span\b[^>]*>", re.I)
    pos = start
    for tm in tag_re.finditer(raw, pos):
        if tm.group(1) == "/":
            depth -= 1
            if depth == 0:
                return raw[start : tm.start()]
        else:
            depth += 1
    return raw[start:]


def _strip_eico_spans(raw: str) -> str:
    """Removes nested <span class='eico ...'>...</span> platform icons."""
    out = raw
    pat = re.compile(r'<span\b[^>]*class="[^"]*\beico\b[^"]*"[^>]*>', re.I)
    tag_re = re.compile(r"<(/?)span\b[^>]*>", re.I)
    while True:
        m = pat.search(out)
        if not m:
            break
        depth = 1
        end_idx = len(out)
        for tm in tag_re.finditer(out, m.end()):
            if tm.group(1) == "/":
                depth -= 1
                if depth == 0:
                    end_idx = tm.end()
                    break
            else:
                depth += 1
        out = out[: m.start()] + " " + out[end_idx:]
    return out


def _clean_drop_rate(raw_rate: str) -> str:
    """Extracts Master Mode drop rate (when available) and strips HTML/wikitext cleanly."""
    text = html.unescape(str(raw_rate or ""))
    text = _strip_eico_spans(text)

    master_inner = _extract_span_by_class(text, "m-master")
    if master_inner is None:
        master_inner = _extract_span_by_class(text, "m-expert-master")
    if master_inner is not None:
        text = master_inner

    text = re.sub(r"<br\s*/?>", " · ", text, flags=re.I)
    text = re.sub(r"\[\[[^\]|]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s*·\s*", " · ", text)
    text = re.sub(r"\s+", " ", text).strip(" ·")
    return text or "—"


def _clean_drop_qty(raw_qty: str) -> str:
    text = _clean_drop_rate(raw_qty)
    return text.replace("–", "-")


def _translate_drop_source(nameraw: str) -> str:
    clean = html.unescape(str(nameraw or "")).strip()
    if not clean:
        return "Desconocido"
    m_bag = re.match(r"^Treasure Bag \((.+)\)$", clean, flags=re.I)
    if m_bag:
        inner = m_bag.group(1).strip()
        boss_es = translate_boss_name(inner).split(" (")[0].strip()
        return f"Bolsa del tesoro ({boss_es})"
    mob_es = translate_mob_name(clean)
    if mob_es.lower() != clean.lower():
        return mob_es
    item_es = translate_en_item_name(clean, {})
    return item_es


async def fetch_wiki_drops(
    session: Optional[aiohttp.ClientSession], item_name_en: str
) -> list[dict]:
    """Queries terraria.wiki.gg Cargo Drops table and returns clean Spanish Master-mode entries."""
    _load_index()
    key = item_name_en.strip().lower()
    if key in _DROPS_CACHE:
        return _DROPS_CACHE[key]
    if session is None:
        return []

    escaped = item_name_en.strip().replace('"', '\\"')
    params = {
        "action": "cargoquery",
        "tables": "Drops",
        "fields": "nameraw,item,quantity,rate,isfromnpc,normal,expert,master",
        "where": f'item="{escaped}"',
        "limit": "30",
        "format": "json",
    }
    try:
        async with session.get(
            _WIKI_API, params=params, headers=_UA, timeout=aiohttp.ClientTimeout(total=12)
        ) as resp:
            if resp.status != 200:
                return []
            data = await resp.json()
    except Exception as exc:
        log.warning("Cargo Drops query falló (%s): %s", item_name_en, exc)
        return []

    raw_rows: list[dict] = []
    for row in data.get("cargoquery") or []:
        t = row.get("title") or {}
        nameraw = html.unescape(str(t.get("nameraw") or "")).strip()
        if not nameraw:
            continue
        is_master = str(t.get("master") or "0") == "1"
        is_normal = str(t.get("normal") or "0") == "1"
        is_expert = str(t.get("expert") or "0") == "1"
        is_npc = str(t.get("isfromnpc") or "0") == "1"
        qty = _clean_drop_qty(str(t.get("quantity") or "1"))
        rate = _clean_drop_rate(str(t.get("rate") or ""))
        source_es = _translate_drop_source(nameraw)
        raw_rows.append(
            {
                "source_en": nameraw,
                "source_es": source_es,
                "quantity": qty,
                "rate": rate,
                "is_npc": is_npc,
                "normal": is_normal,
                "expert": is_expert,
                "master": is_master,
            }
        )

    has_master = any(r["master"] for r in raw_rows)
    filtered = [r for r in raw_rows if r["master"]] if has_master else raw_rows

    results: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for r in filtered:
        sig = (r["source_es"].lower(), r["rate"])
        if sig in seen:
            continue
        seen.add(sig)
        r["master_only"] = bool(has_master)
        results.append(r)

    _DROPS_CACHE[key] = results
    return results


def _pick_best_recipe(
    recipes: list[dict], path: frozenset[str], is_crimson: bool, reject_uncraft: bool = False
) -> Optional[dict]:
    """Selects an acyclic recipe, favoring Crimson or Corruption variants matching the world."""
    candidates: list[tuple[int, dict]] = []
    for rec in recipes:
        ings = rec.get("ingredients") or []
        if not ings:
            continue
        if any(i["name"].strip().lower() in path for i in ings):
            continue
        if reject_uncraft and _is_uncraft_recipe(ings):
            continue
        score = 0
        ing_lows = " | ".join(i["name"].lower() for i in ings)
        has_crim = any(m in ing_lows for m in _CRIMSON_MARKERS)
        has_corr = any(m in ing_lows for m in _CORRUPT_MARKERS)
        if is_crimson and has_crim:
            score += 10
        elif is_crimson and has_corr:
            score -= 10
        elif (not is_crimson) and has_corr:
            score += 10
        elif (not is_crimson) and has_crim:
            score -= 10
        # Strongly penalize reverse wall/platform uncrafting recipes
        if _is_uncraft_recipe(ings):
            score -= 50
        # Slight penalty for generic 'Any ' groups if an exact version exists
        if any(i["name"].lower().startswith("any ") for i in ings):
            score -= 1
        candidates.append((score, rec))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


async def compute_total_base_materials(
    session: Optional[aiohttp.ClientSession],
    item_name_en: str,
    is_crimson: bool = False,
    max_depth: int = 6,
) -> dict:
    """Recursively expands Cargo Recipes (including bars) into consolidated base materials and bottom-up station steps."""
    _load_index()
    clean_target = item_name_en.strip()
    target_id = _NAME_TO_ID.get(clean_target.lower())
    totals: dict[str, dict] = {}
    steps: list[str] = []
    seen_steps: set[str] = set()
    step_map: dict[str, dict] = {}
    step_order: list[str] = []
    budget = [60]
    truncated = [False]

    def _add_leaf(name_en: str, iid: Optional[int], qty: int) -> None:
        key = name_en.strip().lower()
        if key not in totals:
            totals[key] = {"name_en": name_en.strip(), "id": iid, "qty": 0}
        totals[key]["qty"] += int(qty)

    def _is_leaf_stop(name_en: str) -> bool:
        low = name_en.strip().lower()
        if low.startswith("any "):
            return True
        if low.endswith(" ore"):
            return True
        if low in _STOP_LEAF_ITEMS:
            return True
        return False

    async def _expand(name_en: str, iid: Optional[int], needed_qty: int, depth: int, path: frozenset[str]) -> None:
        low = name_en.strip().lower()
        if depth > 0 and (depth >= max_depth or _is_leaf_stop(name_en) or low in path):
            _add_leaf(name_en, iid, needed_qty)
            return

        if low in _RECIPE_CACHE:
            recs = _RECIPE_CACHE[low]
        else:
            if budget[0] <= 0:
                truncated[0] = True
                _add_leaf(name_en, iid, needed_qty)
                return
            budget[0] -= 1
            recs = await fetch_wiki_recipes(session, name_en)

        if not recs:
            _add_leaf(name_en, iid, needed_qty)
            return

        rec = _pick_best_recipe(recs, path, is_crimson, reject_uncraft=(depth > 0))
        if rec is None:
            _add_leaf(name_en, iid, needed_qty)
            return

        amt = max(1, int(rec.get("amount") or 1))
        batches = math.ceil(max(1, needed_qty) / amt)
        res_name = rec.get("result") or name_en
        res_low = res_name.strip().lower()
        res_id = rec.get("result_id") or iid
        station_en = rec.get("station") or "By Hand"

        if res_low not in seen_steps and depth > 0:
            seen_steps.add(res_low)
            steps.append(res_name)

        next_path = path | {low, res_low}
        scaled_ings: list[tuple[str, Optional[int], int]] = []
        for ing in rec.get("ingredients") or []:
            ing_name = ing["name"]
            ing_id = ing.get("id")
            if ing_id is None:
                ing_id = _NAME_TO_ID.get(ing_name.lower())
            ing_qty = max(1, int(ing.get("qty") or 1)) * batches
            scaled_ings.append((ing_name, ing_id, ing_qty))
            await _expand(ing_name, ing_id, ing_qty, depth + 1, next_path)

        # Post-order (bottom-up) merge into plan steps
        produced_qty = amt * batches
        if res_low not in step_map:
            step_map[res_low] = {
                "result_en": res_name,
                "result_id": res_id,
                "qty": produced_qty,
                "station_en": station_en,
                "station_es": translate_station(station_en),
                "ingredients": {},
            }
            step_order.append(res_low)
        else:
            step_map[res_low]["qty"] += produced_qty
        ing_bucket = step_map[res_low]["ingredients"]
        for ing_name, ing_id, ing_qty in scaled_ings:
            ing_low = ing_name.strip().lower()
            if ing_low not in ing_bucket:
                ing_bucket[ing_low] = {"name_en": ing_name, "id": ing_id, "qty": 0}
            ing_bucket[ing_low]["qty"] += ing_qty

    await _expand(clean_target, target_id, 1, 0, frozenset())

    materials = sorted(
        totals.values(),
        key=lambda m: (-int(m["qty"]), m["name_en"].lower()),
    )
    plan_steps: list[dict] = []
    stations_es: list[str] = []
    seen_stations: set[str] = set()
    for sk in step_order:
        st_raw = step_map[sk]
        st_ings = list(st_raw["ingredients"].values())
        st_label = st_raw["station_es"]
        if st_label and st_label.lower() not in seen_stations:
            seen_stations.add(st_label.lower())
            stations_es.append(st_label)
        plan_steps.append(
            {
                "result_en": st_raw["result_en"],
                "result_id": st_raw["result_id"],
                "qty": int(st_raw["qty"]),
                "station_en": st_raw["station_en"],
                "station_es": st_label,
                "ingredients": st_ings,
            }
        )

    return {
        "target_en": clean_target,
        "target_id": target_id,
        "materials": materials,
        "steps": steps,
        "plan_steps": plan_steps,
        "stations_es": stations_es,
        "truncated": truncated[0],
    }


def build_timelapse_gif(
    frames: list[tuple[str, bytes]], duration_ms: int = 900
) -> Optional[bytes]:
    """Builds an animated GIF from [(label, png_bytes), ...] with bottom-left labels."""
    if not frames:
        return None
    pil_frames: list[Image.Image] = []
    base_size: Optional[tuple[int, int]] = None
    font = _load_font(15)

    for label, raw in frames:
        try:
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
        except Exception:
            continue
        if base_size is None:
            base_size = im.size
        elif im.size != base_size:
            im = im.resize(base_size, Image.Resampling.NEAREST)

        # Stamp a subtle bottom-left label pill
        overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        w, h = im.size
        text = str(label)[:48]
        pad_x, pad_y = 8, 5
        try:
            bbox = odraw.textbbox((0, 0), text, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        except Exception:
            tw, th = len(text) * 8, 16
        rx0, ry0 = 10, max(0, h - th - pad_y * 2 - 10)
        rx1, ry1 = min(w - 6, rx0 + tw + pad_x * 2), min(h - 6, ry0 + th + pad_y * 2)
        odraw.rounded_rectangle((rx0, ry0, rx1, ry1), radius=6, fill=(15, 20, 35, 195))
        odraw.text((rx0 + pad_x, ry0 + pad_y - 1), text, font=font, fill=(245, 248, 255, 255))
        merged = Image.alpha_composite(im, overlay).convert("RGB")
        pil_frames.append(merged.quantize(colors=128, method=Image.Quantize.MEDIANCUT))

    if not pil_frames:
        return None

    out = io.BytesIO()
    if len(pil_frames) == 1:
        pil_frames[0].save(out, format="GIF", optimize=True)
    else:
        pil_frames[0].save(
            out,
            format="GIF",
            save_all=True,
            append_images=pil_frames[1:],
            duration=duration_ms,
            loop=0,
            optimize=True,
        )
    return out.getvalue()


# --- v9 Additions: Live Wiki Item Stats (/comparar) & Campaign Poster (/poster) ---
_ITEM_STATS_CACHE: dict[str, dict] = {}

_DAMAGE_TYPE_ES: dict[str, str] = {
    "melee": "Cuerpo a cuerpo",
    "ranged": "A distancia",
    "magic": "Mágico",
    "summon": "Invocación",
    "throwing": "Arrojadizo",
}

_RARE_ES: dict[str, str] = {
    "-1": "Gris (Común)",
    "0": "Blanco",
    "1": "Azul",
    "2": "Verde",
    "3": "Naranja",
    "4": "Rojo claro",
    "5": "Rosa",
    "6": "Púrpura claro",
    "7": "Lima",
    "8": "Amarillo",
    "9": "Cian",
    "10": "Rojo",
    "11": "Púrpura",
    "12": "Arcoíris (Experto)",
    "13": "Ámbar (Maestro)",
    "-12": "Arcoíris (Experto)",
    "-13": "Ámbar (Maestro)",
}


def _clean_sell_text(raw_sell: str) -> tuple[str, int]:
    raw = html.unescape(str(raw_sell or ""))
    if not raw.strip():
        return "—", 0
    m_val = re.search(r'data-sort-value="(\d+)"', raw)
    sort_val = int(m_val.group(1)) if m_val else 0
    m_title = re.search(r'title="([^"]+)"', raw)
    txt = html.unescape(m_title.group(1)) if m_title else re.sub(r"<[^>]+>", " ", raw)
    txt = html.unescape(txt).replace("\xa0", " ")
    txt = re.sub(r"\s+", " ", txt).strip()
    replacements = [
        (r"\bPlatinum\s+Coins?\b", "Platino"),
        (r"\bGold\s+Coins?\b", "Oro"),
        (r"\bSilver\s+Coins?\b", "Plata"),
        (r"\bCopper\s+Coins?\b", "Cobre"),
        (r"\bPlatinum\b", "Platino"),
        (r"\bGold\b", "Oro"),
        (r"\bSilver\b", "Plata"),
        (r"\bCopper\b", "Cobre"),
    ]
    for pat, rep in replacements:
        txt = re.sub(pat, rep, txt, flags=re.I)
    return (txt or "—"), sort_val


def _clean_tooltip_text(raw_tip: str) -> str:
    txt = html.unescape(str(raw_tip or ""))
    txt = re.sub(r"<br\s*/?>", " · ", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt).replace("\xa0", " ")
    txt = re.sub(r"\s*·\s*", " · ", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" ·")
    return txt


def _parse_first_num(val: object) -> float:
    m = re.search(r"-?\d+(?:\.\d+)?", str(val or ""))
    return float(m.group(0)) if m else 0.0


async def fetch_wiki_item_stats(
    session: Optional[aiohttp.ClientSession], item_names_en: list[str]
) -> dict[str, dict]:
    """Queries terraria.wiki.gg Cargo Items table for side-by-side comparison."""
    out: dict[str, dict] = {}
    missing: list[str] = []
    seen: set[str] = set()
    for nm in item_names_en:
        clean = nm.strip()
        low = clean.lower()
        if not clean or low in seen:
            continue
        seen.add(low)
        if low in _ITEM_STATS_CACHE:
            out[low] = _ITEM_STATS_CACHE[low]
        else:
            missing.append(clean)

    if not missing or session is None:
        return out

    in_clause = ",".join('"' + n.replace('"', '\\"') + '"' for n in missing[:10])
    params = {
        "action": "cargoquery",
        "tables": "Items",
        "fields": "name,itemid,type,damagetype,damage,knockback,critical,usetime,defense,rare,sell,mana,pick,axe,hammer,autoswing,velocity,tooltip",
        "where": f"name IN ({in_clause})",
        "limit": "20",
        "format": "json",
    }
    try:
        async with session.get(
            _WIKI_API, params=params, headers=_UA, timeout=aiohttp.ClientTimeout(total=12)
        ) as resp:
            if resp.status != 200:
                return out
            data = await resp.json()
    except Exception as exc:
        log.warning("Cargo Items query falló (%s): %s", missing, exc)
        return out

    for row in data.get("cargoquery") or []:
        t = row.get("title") or {}
        name_en = html.unescape(str(t.get("name") or "")).strip()
        if not name_en:
            continue
        low = name_en.lower()
        dt_raw = str(t.get("damagetype") or "").strip().lower()
        dt_es = _DAMAGE_TYPE_ES.get(dt_raw, dt_raw.capitalize() if dt_raw else "—")
        rare_raw = str(t.get("rare") or "").strip()
        rare_es = _RARE_ES.get(rare_raw, f"Nivel {rare_raw}" if rare_raw else "—")
        sell_txt, sell_val = _clean_sell_text(str(t.get("sell") or ""))
        item_id_raw = str(t.get("itemid") or "").strip()
        entry = {
            "name_en": name_en,
            "itemid": int(item_id_raw) if item_id_raw.isdigit() else (_NAME_TO_ID.get(low) or 0),
            "type": str(t.get("type") or "").replace("^", ", ").strip(),
            "damagetype_es": dt_es,
            "damage": _parse_first_num(t.get("damage")),
            "knockback": _parse_first_num(t.get("knockback")),
            "critical": _parse_first_num(t.get("critical")),
            "usetime": _parse_first_num(t.get("usetime")),
            "defense": _parse_first_num(t.get("defense")),
            "mana": _parse_first_num(t.get("mana")),
            "velocity": _parse_first_num(t.get("velocity")),
            "pick": _parse_first_num(t.get("pick")),
            "axe": _parse_first_num(t.get("axe")),
            "hammer": _parse_first_num(t.get("hammer")),
            "autoswing": str(t.get("autoswing") or "").strip().lower() in ("1", "true", "yes"),
            "rare_num": int(rare_raw) if re.match(r"^-?\d+$", rare_raw) else 0,
            "rare_es": rare_es,
            "sell_es": sell_txt,
            "sell_value": sell_val,
            "tooltip": _clean_tooltip_text(str(t.get("tooltip") or "")),
        }
        _ITEM_STATS_CACHE[low] = entry
        out[low] = entry
    return out


def render_campaign_poster_png(
    world_title: str,
    world_file: str,
    difficulty_label: str,
    size_label: str,
    hardmode: bool,
    evil_label: str,
    seed: str,
    ores: list[str],
    boss_entries: list[tuple[str, str, bool]],
    boss_sprites: dict[str, bytes],
    total_deaths: int,
    total_hours_txt: str,
    npcs_rescued: int,
    top_deaths_txt: str,
    top_hours_txt: str,
    best_streak_txt: str,
) -> bytes:
    """Renders an 860x580 campaign progress poster PNG with boss sprites and stats."""
    width, height = 860, 580
    img = Image.new("RGBA", (width, height), (14, 19, 40, 255))
    draw = ImageDraw.Draw(img)

    # Outer frame & subtle gradient bands
    for y in range(height):
        t = y / height
        r = int(16 + t * 14)
        g = int(22 + t * 14)
        b = int(48 + t * 22)
        draw.line((0, y, width, y), fill=(r, g, b, 255))
    draw.rounded_rectangle(
        (6, 6, width - 7, height - 7),
        radius=18,
        outline=(92, 120, 200, 255),
        width=3,
    )

    f_title = _load_font(26)
    f_sub = _load_font_regular(13)
    f_badge = _load_font(12)
    f_sec = _load_font(14)
    f_boss = _load_font(10)
    f_stat_lbl = _load_font_regular(11)
    f_stat_val = _load_font(15)

    # Header
    pad = 24
    _draw_text_outline(draw, (pad, 20), world_title[:32], f_title, fill=(255, 224, 118, 255))
    draw.text(
        (pad, 54),
        f"{world_file}  ·  {size_label}  ·  {evil_label}  ·  Semilla: {seed or '—'}"[:74],
        font=f_sub,
        fill=(190, 206, 240, 255),
    )
    ores_txt = ", ".join(ores) if ores else "—"
    draw.text(
        (pad, 74),
        f"Minerales: {ores_txt}"[:76],
        font=f_sub,
        fill=(152, 180, 228, 255),
    )

    # Badges on top-right
    diff_txt = f"MODO {difficulty_label.upper()}"
    hm_txt = "HARDMODE" if hardmode else "PRE-HARDMODE"
    for idx_b, (btxt, bfill, bout) in enumerate([
        (diff_txt, (128, 34, 42, 255), (255, 110, 110, 255)),
        (hm_txt, (32, 108, 72, 255) if hardmode else (48, 62, 112, 255), (87, 242, 135, 255) if hardmode else (130, 156, 225, 255)),
    ]):
        bb = draw.textbbox((0, 0), btxt, font=f_badge)
        bw = (bb[2] - bb[0]) + 24
        bx = width - pad - bw
        by = 22 + idx_b * 34
        draw.rounded_rectangle((bx, by, bx + bw, by + 26), radius=10, fill=bfill, outline=bout, width=2)
        draw.text((bx + 12, by + 6), btxt, font=f_badge, fill=(255, 255, 255, 255))

    # Progress bar toward Moon Lord
    total_b = max(1, len(boss_entries))
    done_b = sum(1 for _, _, ok in boss_entries if ok)
    pct = int(round(done_b * 100 / total_b))
    bar_x0, bar_y0 = pad, 108
    bar_w, bar_h = width - pad * 2, 24
    draw.rounded_rectangle(
        (bar_x0, bar_y0, bar_x0 + bar_w, bar_y0 + bar_h),
        radius=12,
        fill=(32, 40, 74, 255),
        outline=(88, 110, 178, 255),
        width=2,
    )
    if done_b > 0:
        fill_w = max(22, int(bar_w * (done_b / total_b)))
        draw.rounded_rectangle(
            (bar_x0 + 2, bar_y0 + 2, bar_x0 + fill_w - 2, bar_y0 + bar_h - 2),
            radius=10,
            fill=(52, 198, 112, 255),
        )
    prog_txt = f"PROGRESO HACIA MOON LORD:  {done_b}/{total_b} JEFES  ({pct}%)"
    pb = draw.textbbox((0, 0), prog_txt, font=f_badge)
    ptw = pb[2] - pb[0]
    _draw_text_outline(draw, (bar_x0 + (bar_w - ptw) // 2, bar_y0 + 5), prog_txt, f_badge)

    # Boss Grid (6 columns x 3 rows)
    draw.text((pad, 146), "JEFES DEL MUNDO", font=f_sec, fill=(255, 224, 130, 255))
    cols = 6
    gap_x, gap_y = 10, 10
    tile_w = (width - pad * 2 - gap_x * (cols - 1)) // cols
    tile_h = 84
    grid_y = 170

    for idx, (bkey, blabel, ok) in enumerate(boss_entries[:18]):
        r, c = divmod(idx, cols)
        tx = pad + c * (tile_w + gap_x)
        ty = grid_y + r * (tile_h + gap_y)
        if ok:
            fill_c = (28, 72, 54, 255)
            out_c = (87, 242, 135, 255)
            name_c = (210, 255, 222, 255)
        else:
            fill_c = (30, 36, 64, 255)
            out_c = (68, 82, 128, 255)
            name_c = (150, 162, 196, 255)

        draw.rounded_rectangle((tx, ty, tx + tile_w, ty + tile_h), radius=10, fill=fill_c, outline=out_c, width=2)
        raw_sp = boss_sprites.get(bkey)
        if raw_sp:
            try:
                sp = Image.open(io.BytesIO(raw_sp)).convert("RGBA")
                if not ok:
                    # Dim & subtly desaturate pending bosses
                    gray = sp.convert("LA").convert("RGBA")
                    alpha = sp.split()[3].point(lambda a: int(a * 0.45))
                    gray.putalpha(alpha)
                    sp = gray
                max_s = 46
                sw, sh = sp.size
                scale = min(max_s / max(1, sw), max_s / max(1, sh))
                nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
                sp = sp.resize((nw, nh), Image.Resampling.NEAREST)
                img.alpha_composite(sp, (tx + (tile_w - nw) // 2, ty + 8 + (max_s - nh) // 2))
            except Exception:
                pass
        if ok:
            # Green check pill in corner
            draw.ellipse((tx + tile_w - 22, ty + 6, tx + tile_w - 6, ty + 22), fill=(52, 200, 112, 255))
            draw.text((tx + tile_w - 18, ty + 7), "✓", font=f_boss, fill=(255, 255, 255, 255))

        short = blabel.replace(" (Hardmode)", "").replace("Devoramundos / Cerebro", "Maldad")
        if len(short) > 17:
            short = short[:16] + "…"
        nb = draw.textbbox((0, 0), short, font=f_boss)
        ntw = nb[2] - nb[0]
        draw.text((tx + (tile_w - ntw) // 2, ty + tile_h - 20), short, font=f_boss, fill=name_c)

    # Bottom Stats Panel (2 rows x 3 cards)
    stats_y = grid_y + 3 * tile_h + 2 * gap_y + 18
    draw.text((pad, stats_y - 20), "ESTADÍSTICAS DEL GRUPO", font=f_sec, fill=(255, 224, 130, 255))
    cards = [
        ("💀 MUERTES TOTALES", str(total_deaths), (235, 92, 92, 255)),
        ("⏱️ HORAS JUGADAS", total_hours_txt, (110, 185, 255, 255)),
        ("🏠 NPCS RESCATADOS", f"{npcs_rescued}/7", (105, 240, 165, 255)),
        ("🪦 LÍDER DE MUERTES", top_deaths_txt[:22], (255, 160, 120, 255)),
        ("⏳ MÁS HORAS", top_hours_txt[:22], (140, 215, 255, 255)),
        ("🔥 MEJOR RACHA", best_streak_txt[:22], (255, 220, 110, 255)),
    ]
    sw_cols = 3
    sc_gap = 12
    sc_w = (width - pad * 2 - sc_gap * (sw_cols - 1)) // sw_cols
    sc_h = 46
    for i, (clbl, cval, ccol) in enumerate(cards):
        rr, cc = divmod(i, sw_cols)
        cx = pad + cc * (sc_w + sc_gap)
        cy = stats_y + 4 + rr * (sc_h + 8)
        draw.rounded_rectangle((cx, cy, cx + sc_w, cy + sc_h), radius=9, fill=(28, 35, 68, 255), outline=(76, 96, 156, 255), width=2)
        draw.text((cx + 12, cy + 7), clbl, font=f_stat_lbl, fill=(172, 188, 224, 255))
        draw.text((cx + 12, cy + 23), cval, font=f_stat_val, fill=ccol)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


