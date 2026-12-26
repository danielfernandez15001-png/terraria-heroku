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
from typing import Optional
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("terraria-sprites")

_INDEX_PATH = os.path.join(os.path.dirname(__file__), "wiki_index.json")
_CACHE_DIR = "/tmp/terraria_sprites"
_WIKI_API = "https://terraria.wiki.gg/api.php"
_UA = {"User-Agent": "TerrariaDiscordBot/1.1 (student-project)"}

_ITEMS: dict[str, dict[str, str]] = {}
_NAME_TO_ID: dict[str, int] = {}
_NPCS: dict[str, dict[str, str]] = {}
_MEM_CACHE: dict[str, bytes] = {}
_URL_CACHE: dict[str, str] = {}
_RECIPE_CACHE: dict[str, list[dict]] = {}
_HAS_RECIPE_CACHE: dict[str, bool] = {}

_ITEM_SUFFIX_RE = re.compile(r"#.*$")


def _load_index() -> None:
    global _ITEMS, _NAME_TO_ID, _NPCS
    if _ITEMS:
        return
    try:
        with open(_INDEX_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        _ITEMS = data.get("items", {})
        _NPCS = data.get("npcs", {})
        _NAME_TO_ID = {}
        for iid_str, info in _ITEMS.items():
            if iid_str.isdigit():
                name_low = (info.get("n") or "").strip().lower()
                if name_low and name_low not in _NAME_TO_ID:
                    _NAME_TO_ID[name_low] = int(iid_str)
        log.info("Índice wiki cargado: %d ítems, %d NPCs.", len(_ITEMS), len(_NPCS))
    except Exception as exc:
        log.warning("No se pudo cargar wiki_index.json: %s", exc)


_load_index()


def wiki_file_url(filename: str) -> str:
    clean = filename.strip().replace(" ", "_")
    return f"https://terraria.wiki.gg/wiki/Special:FilePath/{quote(clean)}"


def wiki_page_url(title: str) -> str:
    clean = title.strip().replace(" ", "_")
    return f"https://terraria.wiki.gg/wiki/{quote(clean)}"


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
    if item_id in spanish_map:
        return spanish_map[item_id]
    info = get_item_info(item_id)
    if info and info.get("n"):
        return info["n"]
    return f"ID #{item_id}"


def search_item_ids(query: str, spanish_map: dict[int, str]) -> set[int]:
    """Matches item IDs by Spanish name OR English wiki name OR numeric ID."""
    _load_index()
    q = query.strip().lower()
    if not q:
        return set()
    if q.isdigit():
        return {int(q)}
    matches: set[int] = set()
    for iid, es_name in spanish_map.items():
        if q in es_name.lower():
            matches.add(iid)
    for iid_str, info in _ITEMS.items():
        if iid_str.isdigit() and q in info.get("n", "").lower():
            matches.add(int(iid_str))
    return matches


def resolve_item_name_en(
    query: str,
    spanish_map: dict[int, str],
    aliases: dict[str, str],
) -> Optional[tuple[Optional[int], str]]:
    """Resolves a user query (ID, Spanish alias, Spanish name, or English name) to (item_id, english_name)."""
    _load_index()
    raw = query.strip()
    if not raw:
        return None
    low = raw.lower()

    if low.isdigit():
        info = _ITEMS.get(low)
        if info and info.get("n"):
            return int(low), info["n"]
        return None

    # 1. Explicit Spanish aliases
    if low in aliases:
        en = aliases[low]
        return _NAME_TO_ID.get(en.lower()), en

    # 2. Exact English wiki name
    if low in _NAME_TO_ID:
        iid = _NAME_TO_ID[low]
        return iid, _ITEMS[str(iid)]["n"]

    # 3. Exact Spanish ITEM_NAMES match
    for iid, es_name in spanish_map.items():
        if es_name.lower() == low:
            info = _ITEMS.get(str(iid))
            if info and info.get("n"):
                return iid, info["n"]

    # 4. Partial Spanish alias
    for k, en in aliases.items():
        if low in k:
            return _NAME_TO_ID.get(en.lower()), en

    # 5. Partial Spanish ITEM_NAMES match
    es_hits = [
        (iid, _ITEMS[str(iid)]["n"])
        for iid, es_name in spanish_map.items()
        if low in es_name.lower() and str(iid) in _ITEMS
    ]
    if es_hits:
        es_hits.sort(key=lambda x: len(x[1]))
        return es_hits[0]

    # 6. Prefix/substring English match (prefer starts-with, then shortest name)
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
    """Returns up to 25 (display_label, english_name) suggestions."""
    _load_index()
    q = query.strip().lower()
    out: list[tuple[str, str]] = []
    seen_en: set[str] = set()

    for label, en in presets:
        if not q or q in label.lower() or q in en.lower():
            out.append((label[:100], en))
            seen_en.add(en.lower())
        if len(out) >= 25:
            return out

    if not q:
        return out

    for iid, es_name in spanish_map.items():
        if q in es_name.lower() and str(iid) in _ITEMS:
            en = _ITEMS[str(iid)]["n"]
            if en.lower() not in seen_en:
                out.append((f"{es_name} ({en})"[:100], en))
                seen_en.add(en.lower())
                if len(out) >= 25:
                    return out

    en_hits = [
        v["n"]
        for k, v in _ITEMS.items()
        if k.isdigit() and q in v.get("n", "").lower() and v["n"].lower() not in seen_en
    ]
    en_hits.sort(key=lambda n: (0 if n.lower().startswith(q) else 1, len(n)))
    for en in en_hits:
        out.append((en[:100], en))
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

    _RECIPE_CACHE[key] = recipes
    _HAS_RECIPE_CACHE[key] = bool(recipes)
    return recipes


async def check_which_have_recipes(
    session: Optional[aiohttp.ClientSession], names: list[str]
) -> set[str]:
    """Batch checks which ingredient names have their own crafting recipe on terraria.wiki.gg."""
    craftable: set[str] = set()
    to_query: list[str] = []
    seen: set[str] = set()
    for nm in names:
        clean = nm.strip()
        low = clean.lower()
        if not clean or low.startswith("any ") or low in seen:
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
                        raw_args = str(t.get("args") or "").lower()
                        station = str(t.get("station") or "").strip().lower()
                        if "#i:old" in raw_args or station == "shimmer":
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
    width = 660
    pad = 16
    header_h = 68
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

    title_font = _load_font(18)
    sub_font = _load_font_regular(12)
    name_font = _load_font(12)
    badge_font = _load_font(13)
    id_font = _load_font(10)

    # Header sprite box
    hx, hy, hs = pad, pad + 6, 52
    draw.rounded_rectangle(
        (hx, hy, hx + hs, hy + hs),
        radius=10,
        fill=(46, 58, 114, 255),
        outline=(255, 215, 100, 255),
        width=2,
    )
    if not _paste_sprite(img, sprites.get(result_id), hx, hy, hs, pad=10):
        _draw_text_outline(draw, (hx + 8, hy + 18), f"#{result_id}" if result_id else "?", id_font)

    display_title = spanish_map.get(result_id, result_name)
    if display_title != result_name and len(f"{display_title} ({result_name})") <= 34:
        header_title = f"{display_title} ({result_name})"
    else:
        header_title = display_title
    if len(header_title) > 36:
        header_title = header_title[:35] + "…"
    _draw_text_outline(draw, (hx + hs + 12, hy + 2), header_title, title_font, fill=(255, 232, 130, 255))
    draw.text(
        (hx + hs + 12, hy + 28),
        f"Estación: {station}  ·  Progreso de: {owner_label[:22]}",
        font=sub_font,
        fill=(195, 208, 240, 255),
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
    by = hy + 12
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
            _draw_text_outline(draw, (sx + 13, sy + 14), "Any", id_font)

        ing_disp = spanish_map.get(iid, ing_en) if iid is not None else ing_en
        if qty_req > 1:
            ing_disp = f"{ing_disp} ×{qty_req}"
        if len(ing_disp) > 29:
            ing_disp = ing_disp[:28] + "…"

        tx = sx + slot_s + 10
        draw.text((tx, cy + 10), ing_disp, font=name_font, fill=(245, 248, 255, 255))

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
            status_txt = "Falta" + (" · tiene sub-receta" if has_sub else "")
            st_color = (176, 190, 224, 255)
        draw.text((tx, cy + 31), status_txt[:34], font=sub_font, fill=st_color)

    draw.text(
        (pad, height - pad - 14),
        "Usa los menús de abajo para marcar tus piezas o abrir sub-recetas de la Wiki.",
        font=sub_font,
        fill=(152, 168, 210, 255),
    )

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
