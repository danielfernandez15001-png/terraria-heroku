"""Terraria wiki sprite lookup, caching, and 10x4 chest grid PNG renderer."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
from typing import Optional
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("terraria-sprites")

_INDEX_PATH = os.path.join(os.path.dirname(__file__), "wiki_index.json")
_CACHE_DIR = "/tmp/terraria_sprites"
_UA = {"User-Agent": "TerrariaDiscordBot/1.0 (student-project)"}

_ITEMS: dict[str, dict[str, str]] = {}
_NPCS: dict[str, dict[str, str]] = {}
_MEM_CACHE: dict[str, bytes] = {}


def _load_index() -> None:
    global _ITEMS, _NPCS
    if _ITEMS:
        return
    try:
        with open(_INDEX_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        _ITEMS = data.get("items", {})
        _NPCS = data.get("npcs", {})
        log.info("Índice wiki cargado: %d ítems, %d NPCs.", len(_ITEMS), len(_NPCS))
    except Exception as exc:
        log.warning("No se pudo cargar wiki_index.json: %s", exc)


_load_index()


def wiki_file_url(filename: str) -> str:
    clean = filename.strip().replace(" ", "_")
    return f"https://terraria.wiki.gg/wiki/Special:FilePath/{quote(clean)}"


def get_item_info(item_id: int) -> Optional[dict[str, str]]:
    _load_index()
    return _ITEMS.get(str(item_id))


def get_item_sprite_url(item_id: int) -> Optional[str]:
    info = get_item_info(item_id)
    if not info or not info.get("i"):
        return None
    return wiki_file_url(info["i"])


def get_item_display_name(item_id: int, spanish_map: dict[int, str]) -> str:
    if item_id in spanish_map:
        return spanish_map[item_id]
    info = get_item_info(item_id)
    if info and info.get("n"):
        return info["n"]
    return f"ID #{item_id}"


def search_item_ids(query: str, spanish_map: dict[int, str]) -> set[int]:
    """Matches item IDs by Spanish name OR exact English wiki name."""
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


def get_npc_display_and_url(npc_name_en: str) -> tuple[str, Optional[str]]:
    _load_index()
    key = npc_name_en.strip().lower()
    entry = _NPCS.get(key)
    if entry:
        return entry["n"], wiki_file_url(entry["i"])
    # Fallback: try wiki filename directly from English name
    return npc_name_en.strip(), wiki_file_url(f"{npc_name_en.strip()}.png")


def _cache_path(url: str) -> str:
    os.makedirs(_CACHE_DIR, exist_ok=True)
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return os.path.join(_CACHE_DIR, f"{digest}.png")


async def fetch_sprite_bytes(
    session: Optional[aiohttp.ClientSession], url: str
) -> Optional[bytes]:
    if url in _MEM_CACHE:
        return _MEM_CACHE[url]
    cpath = _cache_path(url)
    if os.path.exists(cpath):
        try:
            with open(cpath, "rb") as f:
                raw = f.read()
            if raw:
                _MEM_CACHE[url] = raw
                return raw
        except Exception:
            pass
    if session is None:
        return None
    for attempt in range(2):
        try:
            async with session.get(url, headers=_UA, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                if resp.status == 200 and "image" in resp.headers.get("Content-Type", ""):
                    raw = await resp.read()
                    if raw:
                        _MEM_CACHE[url] = raw
                        try:
                            with open(cpath, "wb") as f:
                                f.write(raw)
                        except Exception:
                            pass
                        return raw
                if resp.status == 429 and attempt == 0:
                    await asyncio.sleep(1.2)
                    continue
                break
        except Exception as exc:
            log.debug("Sprite fetch falló (%s): %s", url, exc)
            break
    return None


async def fetch_sprites_for_chests(
    session: Optional[aiohttp.ClientSession], chests: list[dict]
) -> dict[int, bytes]:
    """Downloads unique item sprites for the given chests with gentle rate limiting."""
    unique_ids: set[int] = set()
    for c in chests:
        for it in c.get("items") or []:
            unique_ids.add(int(it["id"]))

    sem = asyncio.Semaphore(3)
    results: dict[int, bytes] = {}

    async def _one(iid: int) -> None:
        url = get_item_sprite_url(iid)
        if not url:
            return
        already_cached = url in _MEM_CACHE or os.path.exists(_cache_path(url))
        async with sem:
            if not already_cached:
                await asyncio.sleep(0.18)
            raw = await fetch_sprite_bytes(session, url)
            if raw:
                results[iid] = raw

    await asyncio.gather(*(_one(iid) for iid in unique_ids))
    return results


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

    # Outer border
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
        raw = sprites.get(iid)
        if raw:
            try:
                sp = Image.open(io.BytesIO(raw)).convert("RGBA")
                max_dim = slot_size - 14
                sw, sh = sp.size
                if sw > 0 and sh > 0:
                    scale = min(max_dim / sw, max_dim / sh)
                    # Prefer clean integer upscale for small pixel art when possible
                    if scale >= 1.5:
                        scale = min(scale, max(1.0, float(int(scale))))
                    nw = max(1, int(round(sw * scale)))
                    nh = max(1, int(round(sh * scale)))
                    sp = sp.resize((nw, nh), Image.NEAREST)
                    px = sx + (slot_size - nw) // 2
                    py = sy + (slot_size - nh) // 2 - (3 if stack > 1 else 0)
                    img.alpha_composite(sp, (px, py))
            except Exception:
                _draw_text_outline(draw, (sx + 6, sy + 18), f"#{iid}", id_font)
        else:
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
