#!/usr/bin/env python3
"""Passive loopback TCP sniffer for vanilla Terraria 1.4.6.2 server broadcasts.

Listens read-only on Linux `lo` (AF_PACKET) for outbound server packets from
`127.0.0.1:<port>` (or `[::1]:<port>`) and parses Packet 82 (`NetTextModule`,
module ID 1, author_id == 255) to report NPC arrivals/departures, world events,
bosses, and player deaths in real time to the Discord bot HTTP bridge.

Zero game latency, zero server modifications, and strictly ignores player chat
(`author_id != 255`). Uses only the Python 3 standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Callable, Optional

# --- Minimal built-in fallback dictionaries (used if exe extraction fails) ---
_FALLBACK_EN: dict[str, str] = {
    "Announcement.HasArrived": "{0} has arrived!",
    "Announcement.HasAwoken": "{0} has awoken!",
    "Announcement.HasBeenDefeated_Single": "{0} has been defeated!",
    "Announcement.HasBeenDefeated_Plural": "{0} have been defeated!",
    "Game.NPCTitle": "{0} the {1}",
    "NPCName.TravellingMerchant": "Traveling Merchant",
    "NPCName.Merchant": "Merchant",
    "NPCName.Guide": "Guide",
    "NPCName.Nurse": "Nurse",
    "NPCName.Demolitionist": "Demolitionist",
    "NPCName.DyeTrader": "Dye Trader",
    "NPCName.Angler": "Angler",
    "NPCName.BestiaryGirl": "Zoologist",
    "NPCName.Dryad": "Dryad",
    "NPCName.Painter": "Painter",
    "NPCName.Golfer": "Golfer",
    "NPCName.ArmsDealer": "Arms Dealer",
    "NPCName.DD2Bartender": "Tavernkeep",
    "NPCName.Stylist": "Stylist",
    "NPCName.GoblinTinkerer": "Goblin Tinkerer",
    "NPCName.WitchDoctor": "Witch Doctor",
    "NPCName.Clothier": "Clothier",
    "NPCName.Mechanic": "Mechanic",
    "NPCName.PartyGirl": "Party Girl",
    "NPCName.Wizard": "Wizard",
    "NPCName.TaxCollector": "Tax Collector",
    "NPCName.Truffle": "Truffle",
    "NPCName.Pirate": "Pirate",
    "NPCName.Steampunker": "Steampunker",
    "NPCName.Cyborg": "Cyborg",
    "NPCName.SantaClaus": "Santa Claus",
    "NPCName.Princess": "Princess",
    "NPCName.SkeletonMerchant": "Skeleton Merchant",
    "NPCName.EyeofCthulhu": "Eye of Cthulhu",
    "NPCName.KingSlime": "King Slime",
    "NPCName.EaterofWorldsHead": "Eater of Worlds",
    "NPCName.BrainofCthulhu": "Brain of Cthulhu",
    "NPCName.QueenBee": "Queen Bee",
    "NPCName.SkeletronHead": "Skeletron",
    "NPCName.Deerclops": "Deerclops",
    "NPCName.WallofFlesh": "Wall of Flesh",
    "NPCName.QueenSlimeBoss": "Queen Slime",
    "NPCName.TheDestroyer": "The Destroyer",
    "NPCName.SkeletronPrime": "Skeletron Prime",
    "NPCName.Plantera": "Plantera",
    "NPCName.Golem": "Golem",
    "NPCName.DukeFishron": "Duke Fishron",
    "NPCName.HallowBoss": "Empress of Light",
    "NPCName.CultistBoss": "Lunatic Cultist",
    "NPCName.MoonLordCore": "Moon Lord",
    "NPCName.Zombie": "Zombie",
    "Enemies.TheTwins": "The Twins",
    "Enemies.MoonLord": "Moon Lord",
    "LegacyMisc.0": "A goblin army has been defeated!",
    "LegacyMisc.1": "A goblin army is approaching from the west!",
    "LegacyMisc.2": "A goblin army is approaching from the east!",
    "LegacyMisc.3": "A goblin army has arrived!",
    "LegacyMisc.4": "The Frost Legion has been defeated!",
    "LegacyMisc.5": "The Frost Legion is approaching from the west!",
    "LegacyMisc.6": "The Frost Legion is approaching from the east!",
    "LegacyMisc.7": "The Frost Legion has arrived!",
    "LegacyMisc.8": "The Blood Moon is rising...",
    "LegacyMisc.9": "You feel an evil presence watching you...",
    "LegacyMisc.15": "The ancient spirits of light and dark have been released.",
    "LegacyMisc.20": "A solar eclipse is happening!",
    "LegacyMisc.24": "The pirates have been defeated!",
    "LegacyMisc.25": "Pirates are approaching from the west!",
    "LegacyMisc.26": "Pirates are approaching from the east!",
    "LegacyMisc.27": "The pirates have arrived!",
    "LegacyMisc.28": "You feel vibrations from deep below...",
    "LegacyMisc.29": "This is going to be a terrible night...",
    "LegacyMisc.30": "The air is getting colder around you...",
    "LegacyMisc.31": "The Pumpkin Moon is rising...",
    "LegacyMisc.32": "The jungle grows restless...",
    "LegacyMisc.33": "Screams are echoing from the dungeon...",
    "LegacyMisc.34": "The Frost Moon is rising...",
    "LegacyMisc.35": "{0} has departed!",
    "LegacyMisc.41": "Martians are invading!",
    "LegacyMisc.42": "The martians have been defeated!",
    "LegacyMisc.43": "Celestial creatures are invading!",
    "LegacyMisc.47": "The Moon Lord has awoken!",
    "LegacyMisc.48": "The Twins have awoken!",
    "LegacyMisc.52": "Impending doom approaches...",
    "LegacyMisc.99": "Party time's over!",
    "LegacyMisc.106": "The horrors have arrived!",
    "LegacyMisc.108": "What a horrible night to have a curse.",
    "LegacyWorldGen.59": "A meteorite has landed!",
    "LegacyWorldGen.74": "Slime is falling from the sky!",
    "LegacyWorldGen.75": "Slime has stopped falling from the sky.",
}

_FALLBACK_ES: dict[str, str] = {
    "Announcement.HasArrived": "{0} ha llegado.",
    "Announcement.HasAwoken": "{0} ha despertado.",
    "Announcement.HasBeenDefeated_Single": "{0} ha sufrido una derrota.",
    "Announcement.HasBeenDefeated_Plural": "{0} han sufrido una derrota.",
    "Game.NPCTitle": "{0} el/la {1}",
    "NPCName.TravellingMerchant": "Mercader ambulante",
    "NPCName.EyeofCthulhu": "Ojo de Cthulhu",
    "NPCName.KingSlime": "Rey Slime",
    "NPCName.Zombie": "Zombi",
    "Enemies.TheTwins": "Los Gemelos",
    "Enemies.MoonLord": "Señor de la Luna",
    "LegacyMisc.35": "{0} ha partido.",
}

# Exact LocalizationKey -> (emoji, label_es, clear_event)
WORLD_EVENT_KEYS: dict[str, tuple[str, str, bool]] = {
    "LegacyMisc.8": ("🩸", "¡Está saliendo una Luna de Sangre!", False),
    "LegacyMisc.20": ("☀️", "¡Está ocurriendo un Eclipse Solar!", False),
    "LegacyWorldGen.59": ("☄️", "¡Un meteorito ha caído!", True),
    "LegacyWorldGen.74": ("🟢", "¡Lluvia de Slimes!", False),
    "LegacyWorldGen.75": ("🟢", "Ha dejado de llover slimes.", True),
    "LegacyMisc.15": (
        "🔥",
        "¡Los espíritus de la luz y la oscuridad han sido liberados! (HARDMODE ACTIVADO)",
        True,
    ),
    "LegacyMisc.9": ("👁️", "Aviso nocturno: Sientes una presencia maligna... (Ojo de Cthulhu)", False),
    "LegacyMisc.28": ("🐛", "Aviso nocturno: Vibraciones desde lo profundo... (El Destructor)", False),
    "LegacyMisc.29": ("👀", "Aviso nocturno: Esta va a ser una noche terrible... (Los Gemelos)", False),
    "LegacyMisc.30": ("💀", "Aviso nocturno: El aire se vuelve más frío... (Skeletron Prime)", False),
    "LegacyMisc.31": ("🎃", "¡Está saliendo la Luna Calabaza!", False),
    "LegacyMisc.32": ("🌿", "¡La jungla se agita! (Plantera disponible)", True),
    "LegacyMisc.33": ("👻", "Se escuchan gritos en la mazmorra...", True),
    "LegacyMisc.34": ("🎄", "¡Está saliendo la Luna Helada!", False),
    "LegacyMisc.1": ("⚔️", "¡Un Ejército de Duendes se aproxima!", False),
    "LegacyMisc.2": ("⚔️", "¡Un Ejército de Duendes se aproxima!", False),
    "LegacyMisc.3": ("⚔️", "¡Un Ejército de Duendes se aproxima!", False),
    "LegacyMisc.0": ("⚔️", "¡El Ejército de Duendes ha sido derrotado!", True),
    "LegacyMisc.5": ("❄️", "¡La Legión de Escarcha se aproxima!", False),
    "LegacyMisc.6": ("❄️", "¡La Legión de Escarcha se aproxima!", False),
    "LegacyMisc.7": ("❄️", "¡La Legión de Escarcha se aproxima!", False),
    "LegacyMisc.4": ("❄️", "¡La Legión de Escarcha ha sido derrotada!", True),
    "LegacyMisc.25": ("🏴‍☠️", "¡Los Piratas están atacando!", False),
    "LegacyMisc.26": ("🏴‍☠️", "¡Los Piratas están atacando!", False),
    "LegacyMisc.27": ("🏴‍☠️", "¡Los Piratas están atacando!", False),
    "LegacyMisc.24": ("🏴‍☠️", "¡Los Piratas han sido derrotados!", True),
    "LegacyMisc.41": ("🛸", "¡Los Marcianos están invadiendo!", False),
    "LegacyMisc.42": ("🛸", "¡Los Marcianos han sido derrotados!", True),
    "LegacyMisc.43": ("🌌", "¡Criaturas celestiales están invadiendo! (Pilares Lunares)", False),
    "LegacyMisc.52": ("🌕", "¡La destrucción inminente se acerca! (Señor de la Luna en 1 min)", False),
    "LegacyMisc.99": ("🎈", "¡Se acabó la fiesta en la base!", True),
    "LegacyMisc.106": ("👁️", "¡Han llegado los horrores!", False),
    "LegacyMisc.108": ("🩸", "Qué noche tan horrible para tener una maldición.", False),
    "DungeonDefenders2.InvasionStart": ("🛡️", "¡El Ejército del Antiguo se acerca!", False),
    "DungeonDefenders2.InvasionWin": ("🛡️", "¡El Ejército del Antiguo ha sido derrotado!", True),
    "DungeonDefenders2.InvasionLoss": ("🛡️", "El Cristal de Eternia fue destruido.", True),
}

_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")
_PLACEHOLDER_RE = re.compile(r"\{(\d+)\}")


def load_localization_from_exe(exe_path: str) -> tuple[dict[str, str], dict[str, str]]:
    """Extracts embedded en-US and es-ES JSON localization resources from TerrariaServer.exe."""
    en_map = dict(_FALLBACK_EN)
    es_map = dict(_FALLBACK_ES)
    if not exe_path or not os.path.isfile(exe_path):
        print(f"[sniffer] Ejecutable no encontrado ({exe_path}); usando diccionarios fallback.", file=sys.stderr)
        return en_map, es_map

    try:
        with open(exe_path, "rb") as f:
            data = f.read()

        pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
        opt_sz = struct.unpack_from("<H", data, pe_off + 20)[0]
        magic = struct.unpack_from("<H", data, pe_off + 24)[0]
        dd_off = pe_off + 24 + (112 if magic == 0x20B else 96)
        clr_rva, _ = struct.unpack_from("<II", data, dd_off + 14 * 8)

        sec_off = pe_off + 24 + opt_sz
        sections: list[tuple[int, int, int]] = []
        for i in range(num_sec):
            s = sec_off + i * 40
            vsize, vrva, rsize, rptr = struct.unpack_from("<IIII", data, s + 8)
            sections.append((vrva, max(vsize, rsize), rptr))

        def rva_to_off(rva: int) -> int:
            for vrva, sz, rptr in sections:
                if vrva <= rva < vrva + sz:
                    return rptr + (rva - vrva)
            raise ValueError(f"RVA {hex(rva)} not found")

        clr_off = rva_to_off(clr_rva)
        meta_rva, _ = struct.unpack_from("<II", data, clr_off + 8)
        res_rva, _ = struct.unpack_from("<II", data, clr_off + 24)
        meta_off = rva_to_off(meta_rva)
        res_off = rva_to_off(res_rva)

        ver_len = struct.unpack_from("<I", data, meta_off + 12)[0]
        streams_off = meta_off + 16 + ver_len
        num_streams = struct.unpack_from("<H", data, streams_off + 2)[0]
        p = streams_off + 4
        streams: dict[str, tuple[int, int]] = {}
        for _ in range(num_streams):
            soff, ssz = struct.unpack_from("<II", data, p)
            p += 8
            z = data.index(b"\x00", p)
            name = data[p:z].decode("ascii")
            p = (z + 4) & ~3
            streams[name] = (meta_off + soff, ssz)

        str_off, str_sz = streams["#Strings"]

        def get_str(idx: int) -> str:
            if idx >= str_sz:
                return ""
            z = data.index(b"\x00", str_off + idx)
            return data[str_off + idx : z].decode("utf-8", errors="replace")

        t_off, _ = streams["#~"]
        heap_sizes = data[t_off + 6]
        valid_mask = struct.unpack_from("<Q", data, t_off + 8)[0]
        str_idx_sz = 4 if (heap_sizes & 1) else 2
        guid_idx_sz = 4 if (heap_sizes & 2) else 2
        blob_idx_sz = 4 if (heap_sizes & 4) else 2

        counts: dict[int, int] = {}
        pos = t_off + 24
        for tid in range(64):
            if valid_mask & (1 << tid):
                counts[tid] = struct.unpack_from("<I", data, pos)[0]
                pos += 4
        if heap_sizes & 0x40:
            pos += 4

        def t_idx(tid: int) -> int:
            return 4 if counts.get(tid, 0) >= 65536 else 2

        def c_idx(tids: list[int], bits: int) -> int:
            m = max((counts.get(t, 0) for t in tids), default=0)
            return 4 if m >= (1 << (16 - bits)) else 2

        # ECMA-335 II.22 table row sizes (note: FieldMarshal 0x0D uses 1 bit!)
        row_sz: dict[int, int] = {
            0x00: 2 + str_idx_sz + 3 * guid_idx_sz,
            0x01: c_idx([0x00, 0x1A, 0x23, 0x01], 2) + 2 * str_idx_sz,
            0x02: 4 + 2 * str_idx_sz + c_idx([0x02, 0x01, 0x1B], 2) + t_idx(0x04) + t_idx(0x06),
            0x04: 2 + str_idx_sz + blob_idx_sz,
            0x06: 4 + 2 + 2 + str_idx_sz + blob_idx_sz + t_idx(0x08),
            0x08: 2 + 2 + str_idx_sz,
            0x09: t_idx(0x02) + c_idx([0x02, 0x01, 0x1B], 2),
            0x0A: c_idx([0x02, 0x01, 0x1A, 0x06, 0x1B], 3) + str_idx_sz + blob_idx_sz,
            0x0B: 2 + c_idx([0x04, 0x08, 0x17], 2) + blob_idx_sz,
            0x0C: c_idx(
                [
                    0x06, 0x04, 0x01, 0x02, 0x08, 0x09, 0x0A, 0x00,
                    0x0E, 0x17, 0x14, 0x11, 0x1A, 0x1B, 0x20, 0x23,
                    0x26, 0x27, 0x28, 0x2A, 0x2C, 0x2B,
                ],
                5,
            )
            + c_idx([0x06, 0x0A], 3)
            + blob_idx_sz,
            0x0D: c_idx([0x04, 0x08], 1) + blob_idx_sz,
            0x0E: 2 + c_idx([0x02, 0x06, 0x20], 2) + blob_idx_sz,
            0x0F: 2 + 4 + t_idx(0x02),
            0x10: 4 + t_idx(0x04),
            0x11: blob_idx_sz,
            0x12: t_idx(0x02) + t_idx(0x14),
            0x14: 2 + str_idx_sz + c_idx([0x02, 0x01, 0x1B], 2),
            0x15: t_idx(0x02) + t_idx(0x17),
            0x17: 2 + str_idx_sz + blob_idx_sz,
            0x18: 2 + t_idx(0x06) + c_idx([0x14, 0x17], 1),
            0x19: t_idx(0x02) + 2 * c_idx([0x06, 0x0A], 1),
            0x1A: str_idx_sz,
            0x1B: blob_idx_sz,
            0x1C: 2 + c_idx([0x04, 0x06], 1) + str_idx_sz + t_idx(0x1A),
            0x1D: 4 + t_idx(0x04),
            0x20: 4 + 8 + 4 + blob_idx_sz + 2 * str_idx_sz,
            0x23: 8 + 4 + blob_idx_sz + 2 * str_idx_sz + blob_idx_sz,
            0x26: 4 + str_idx_sz + blob_idx_sz,
            0x27: 4 + 4 + 2 * str_idx_sz + c_idx([0x26, 0x23, 0x27], 2),
            0x28: 4 + 4 + str_idx_sz + c_idx([0x26, 0x23, 0x27], 2),
            0x29: 2 * t_idx(0x02),
            0x2A: 2 + 2 + c_idx([0x02, 0x06], 1) + str_idx_sz,
            0x2B: c_idx([0x06, 0x0A], 1) + blob_idx_sz,
            0x2C: t_idx(0x2A) + c_idx([0x02, 0x01, 0x1B], 2),
        }

        table_offsets: dict[int, int] = {}
        cur = pos
        for tid in range(64):
            if tid in counts:
                table_offsets[tid] = cur
                cur += counts[tid] * row_sz[tid]

        str_fmt = "<I" if str_idx_sz == 4 else "<H"
        mr_off = table_offsets[0x28]
        mr_rsz = row_sz[0x28]
        extracted_en = 0
        extracted_es = 0
        for i in range(counts[0x28]):
            ro = mr_off + i * mr_rsz
            offset_in_res, _flags = struct.unpack_from("<II", data, ro)
            nidx = struct.unpack_from(str_fmt, data, ro + 8)[0]
            rname = get_str(nidx)
            if not rname.endswith(".json"):
                continue
            is_es = ".es-ES." in rname or "es-ES" in rname
            is_en = ".en-US." in rname or "en-US" in rname
            if not (is_es or is_en):
                continue
            blob_pos = res_off + offset_in_res
            blen = struct.unpack_from("<I", data, blob_pos)[0]
            raw_txt = data[blob_pos + 4 : blob_pos + 4 + blen].decode("utf-8-sig")
            raw_txt = _TRAILING_COMMA_RE.sub(r"\1", raw_txt)
            parsed = json.loads(raw_txt)
            target = es_map if is_es else en_map
            for sec, obj in parsed.items():
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if isinstance(v, str):
                            target[f"{sec}.{k}"] = v
                            if is_es:
                                extracted_es += 1
                            else:
                                extracted_en += 1
        print(
            f"[sniffer] Localización extraída de {os.path.basename(exe_path)}: "
            f"en-US={extracted_en} claves, es-ES={extracted_es} claves.",
            file=sys.stderr,
        )
    except Exception as exc:
        print(f"[sniffer] Aviso extrayendo localización ({exc}); usando fallback.", file=sys.stderr)

    return en_map, es_map


# --- NetworkText Binary Deserialization & Rendering ---
def read_7bit_int(data: bytes, pos: int) -> tuple[int, int]:
    """Reads a .NET BinaryReader 7-bit encoded non-negative integer."""
    count = 0
    shift = 0
    while shift < 35:
        if pos >= len(data):
            raise ValueError("Truncated 7-bit int")
        b = data[pos]
        pos += 1
        count |= (b & 0x7F) << shift
        shift += 7
        if (b & 0x80) == 0:
            return count, pos
    raise ValueError("Invalid 7-bit int")


def read_dotnet_string(data: bytes, pos: int) -> tuple[str, int]:
    """Reads a .NET BinaryReader length-prefixed UTF-8 string."""
    length, pos = read_7bit_int(data, pos)
    end = pos + length
    if end > len(data):
        raise ValueError("Truncated string")
    return data[pos:end].decode("utf-8", errors="replace"), end


def deserialize_network_text(data: bytes, pos: int, depth: int = 0) -> tuple[dict, int]:
    """Deserializes Terraria.Localization.NetworkText."""
    if depth > 12:
        raise ValueError("NetworkText nesting too deep")
    if pos >= len(data):
        raise ValueError("Truncated NetworkText mode")
    mode = data[pos]
    pos += 1
    if mode not in (0, 1, 2):
        raise ValueError(f"Invalid NetworkText mode: {mode}")
    text, pos = read_dotnet_string(data, pos)
    subs: list[dict] = []
    if mode != 0:
        if pos >= len(data):
            raise ValueError("Truncated NetworkText sub count")
        sub_count = data[pos]
        pos += 1
        for _ in range(sub_count):
            child, pos = deserialize_network_text(data, pos, depth + 1)
            subs.append(child)
    return {"mode": mode, "text": text, "subs": subs}, pos


def render_network_text(nt: dict, loc_map: dict[str, str]) -> str:
    """Renders a deserialized NetworkText dict safely without using str.format()."""
    mode = nt.get("mode", 0)
    text = str(nt.get("text", ""))
    if mode == 0:
        return text
    subs = [render_network_text(s, loc_map) for s in nt.get("subs", [])]
    tmpl = text if mode == 1 else loc_map.get(text, text)
    return _PLACEHOLDER_RE.sub(
        lambda m: subs[int(m.group(1))] if int(m.group(1)) < len(subs) else m.group(0),
        tmpl,
    )


# --- Event Classifier ---
def classify_net_text(
    nt: dict, en_map: dict[str, str], es_map: dict[str, str]
) -> Optional[tuple[str, dict]]:
    """Maps a server-authored NetworkText broadcast to a Discord bot event payload."""
    mode = nt.get("mode", 0)
    text = str(nt.get("text", ""))
    subs = nt.get("subs") or []

    # Strictly ignore join/leave (handled by console) and CLI server messages
    if text in ("LegacyMultiplayer.19", "LegacyMultiplayer.20", "CLI.ServerMessage"):
        return None

    # NPC arrived
    if mode == 2 and text == "Announcement.HasArrived" and subs:
        npc_en = render_network_text(subs[0], en_map).strip()
        if npc_en:
            return (f"npc_arrived:{npc_en}", {"event": "npc_arrived", "npc": npc_en})

    # NPC / Traveling Merchant departed
    if mode == 2 and text == "LegacyMisc.35" and subs:
        npc_en = render_network_text(subs[0], en_map).strip()
        npc_es = render_network_text(subs[0], es_map).strip() or npc_en
        if "traveling merchant" in npc_en.lower():
            label = "El Mercader Ambulante se ha ido."
        else:
            label = f"{npc_es} se ha ido."
        return (
            f"npc_dep:{npc_en}",
            {"event": "world_event", "emoji": "👋", "label": label, "clear_event": True},
        )

    # Boss awoken
    if mode == 2 and text == "Announcement.HasAwoken" and subs:
        boss_en = render_network_text(subs[0], en_map).strip()
        if boss_en:
            return (f"boss_awoken:{boss_en}", {"event": "boss_awoken", "boss": boss_en})
    if mode == 2 and text == "LegacyMisc.47":
        return ("boss_awoken:Moon Lord", {"event": "boss_awoken", "boss": "Moon Lord"})
    if mode == 2 and text == "LegacyMisc.48":
        return ("boss_awoken:The Twins", {"event": "boss_awoken", "boss": "The Twins"})

    # Boss defeated
    if mode == 2 and text in ("Announcement.HasBeenDefeated_Single", "Announcement.HasBeenDefeated_Plural") and subs:
        boss_en = render_network_text(subs[0], en_map).strip()
        if boss_en:
            return (f"boss_defeated:{boss_en}", {"event": "boss_defeated", "boss": boss_en})

    # Player deaths
    if mode == 2 and (
        text.startswith("DeathSource.")
        or text.startswith("DeathText.")
        or text.startswith("DeathTextGeneric.")
    ):
        if (text.startswith("DeathSource.") or text == "DeathText.Default") and subs and subs[0].get("subs"):
            player = render_network_text(subs[0]["subs"][0], en_map).strip() or "Jugador"
        elif subs:
            player = render_network_text(subs[0], en_map).strip() or "Jugador"
        else:
            player = "Jugador"
        en_msg = render_network_text(nt, en_map).strip()
        es_msg = render_network_text(nt, es_map).strip()
        return (
            f"death:{player}:{en_msg}",
            {
                "event": "player_death",
                "player": player,
                "message": en_msg,
                "message_es": es_msg,
            },
        )

    # Exact world events map
    if mode == 2 and text in WORLD_EVENT_KEYS:
        emoji, label_es, clear_ev = WORLD_EVENT_KEYS[text]
        payload: dict = {"event": "world_event", "emoji": emoji, "label": label_es}
        if clear_ev:
            payload["clear_event"] = True
        return (f"world_event:{text}", payload)

    # Dynamic Party & Lantern Night detection
    if mode in (1, 2):
        en_text = render_network_text(nt, en_map).strip()
        es_text = render_network_text(nt, es_map).strip()
        en_low = en_text.lower()
        if "throwing a party" in en_low:
            return (
                f"party:{en_text}",
                {"event": "world_event", "emoji": "🎉", "label": f"¡{es_text}!"},
            )
        if "lantern night" in en_low or text.endswith("LanternNightStart"):
            return (
                f"lantern:{text}",
                {
                    "event": "world_event",
                    "emoji": "🏮",
                    "label": "¡Ha comenzado una Noche de Linternas! (+Suerte)",
                },
            )

    return None


# --- TCP Stream Reassembler & Terraria Packet Tracker ---
def _seq_diff(a: int, b: int) -> int:
    """Signed 32-bit modular sequence delta (a - b)."""
    return ((a - b + 0x80000000) & 0xFFFFFFFF) - 0x80000000


class TcpStreamState:
    __slots__ = ("next_seq", "buf", "ooo", "last_seen")

    def __init__(self, next_seq: Optional[int] = None) -> None:
        self.next_seq = next_seq
        self.buf = bytearray()
        self.ooo: dict[int, bytes] = {}
        self.last_seen = time.monotonic()


class TerrariaStreamTracker:
    """Tracks outbound TCP streams from TerrariaServer and emits classified events."""

    MAX_BUF = 2_000_000
    MAX_OOO = 64
    DEDUP_TTL = 4.0
    DEDUP_PRUNE = 30.0

    def __init__(
        self,
        en_map: dict[str, str],
        es_map: dict[str, str],
        on_event: Callable[[dict], None],
    ) -> None:
        self.en_map = en_map
        self.es_map = es_map
        self.on_event = on_event
        self.streams: dict[tuple[bytes, int], TcpStreamState] = {}
        self._dedup: dict[str, float] = {}
        self._lock = threading.Lock()

    def _emit_if_new(self, dedup_key: str, payload: dict) -> None:
        now = time.monotonic()
        if len(self._dedup) > 128:
            cutoff = now - self.DEDUP_PRUNE
            for k in [k for k, ts in self._dedup.items() if ts < cutoff]:
                self._dedup.pop(k, None)
        last = self._dedup.get(dedup_key)
        if last is not None and (now - last) < self.DEDUP_TTL:
            return
        self._dedup[dedup_key] = now
        self.on_event(payload)

    def parse_terraria_packet(self, ptype: int, payload: bytes) -> None:
        if ptype != 82 or len(payload) < 4:
            return
        module_id = struct.unpack_from("<H", payload, 0)[0]
        if module_id != 1:  # NetTextModule == 1 in Terraria 1.4.6.2
            return
        author_id = payload[2]
        if author_id != 255:  # Strictly ignore player chat
            return
        try:
            nt, _ = deserialize_network_text(payload, 3)
        except Exception:
            return
        res = classify_net_text(nt, self.en_map, self.es_map)
        if res is not None:
            dedup_key, event_payload = res
            self._emit_if_new(dedup_key, event_payload)

    def _drain_packets(self, st: TcpStreamState) -> None:
        buf = st.buf
        while len(buf) >= 3:
            plen = struct.unpack_from("<H", buf, 0)[0]
            if plen < 3:
                buf.clear()
                return
            if len(buf) < plen:
                return
            ptype = buf[2]
            payload = bytes(buf[3:plen])
            del buf[:plen]
            self.parse_terraria_packet(ptype, payload)

    def _append_segment(self, st: TcpStreamState, seq: int, data: bytes) -> None:
        if not data:
            return
        if st.next_seq is None:
            st.next_seq = seq
        diff = _seq_diff(seq, st.next_seq)
        if diff < 0:
            # Retransmit / overlap: trim already-consumed prefix
            trim = -diff
            if trim >= len(data):
                return
            data = data[trim:]
            seq = st.next_seq
            diff = 0
        if diff == 0:
            st.buf.extend(data)
            st.next_seq = (seq + len(data)) & 0xFFFFFFFF
            if len(st.buf) > self.MAX_BUF:
                st.buf.clear()
                st.ooo.clear()
                return
            # Flush contiguous out-of-order segments
            while st.ooo:
                merged = False
                for o_seq in sorted(st.ooo.keys(), key=lambda s: _seq_diff(s, st.next_seq or 0)):
                    o_diff = _seq_diff(o_seq, st.next_seq)
                    if o_diff <= 0:
                        o_data = st.ooo.pop(o_seq)
                        trim = -o_diff
                        if trim < len(o_data):
                            chunk = o_data[trim:]
                            st.buf.extend(chunk)
                            st.next_seq = (st.next_seq + len(chunk)) & 0xFFFFFFFF
                        merged = True
                        break
                if not merged:
                    break
            if len(st.buf) > self.MAX_BUF:
                st.buf.clear()
                st.ooo.clear()
                return
            self._drain_packets(st)
        else:
            if len(st.ooo) >= self.MAX_OOO:
                oldest = min(st.ooo.keys(), key=lambda s: _seq_diff(s, st.next_seq or 0))
                st.ooo.pop(oldest, None)
            prev = st.ooo.get(seq)
            if prev is None or len(data) > len(prev):
                st.ooo[seq] = data

    def feed_tcp(self, dst_ip: bytes, dst_port: int, seq: int, flags: int, payload: bytes) -> None:
        key = (dst_ip, dst_port)
        now = time.monotonic()
        with self._lock:
            if len(self.streams) > 32:
                stale = [k for k, s in self.streams.items() if now - s.last_seen > 600.0]
                for k in stale:
                    self.streams.pop(k, None)
            if flags & 0x02:  # SYN
                self.streams[key] = TcpStreamState(next_seq=(seq + 1) & 0xFFFFFFFF)
                if payload:
                    self._append_segment(self.streams[key], (seq + 1) & 0xFFFFFFFF, payload)
                return
            if flags & 0x05:  # FIN (0x01) or RST (0x04)
                st = self.streams.get(key)
                if st is not None and payload:
                    st.last_seen = now
                    self._append_segment(st, seq, payload)
                self.streams.pop(key, None)
                return
            if not payload:
                return
            st = self.streams.get(key)
            if st is None:
                st = TcpStreamState(next_seq=seq)
                self.streams[key] = st
            st.last_seen = now
            self._append_segment(st, seq, payload)


# --- Async Event Sender ---
class EventSender(threading.Thread):
    def __init__(self, bot_url: str, auth_secret: str) -> None:
        super().__init__(daemon=True)
        self.endpoint = f"{bot_url.rstrip('/')}/event" if bot_url else ""
        self.auth_secret = auth_secret
        self.q: queue.Queue[Optional[dict]] = queue.Queue(maxsize=256)

    def enqueue(self, payload: dict) -> None:
        ev = payload.get("event", "?")
        print(f"[sniffer] Evento detectado: {ev}", file=sys.stderr, flush=True)
        if not self.endpoint:
            return
        try:
            self.q.put_nowait(payload)
        except queue.Full:
            pass

    def stop(self) -> None:
        try:
            self.q.put_nowait(None)
        except queue.Full:
            pass

    def run(self) -> None:
        while True:
            item = self.q.get()
            if item is None:
                return
            try:
                body = json.dumps(item).encode("utf-8")
                headers = {"Content-Type": "application/json"}
                if self.auth_secret:
                    headers["Authorization"] = f"Bearer {self.auth_secret}"
                req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    resp.read()
            except Exception as exc:
                print(f"[sniffer] Error enviando evento ({item.get('event', '?')}): {exc}", file=sys.stderr, flush=True)


# --- Linux Loopback AF_PACKET Sniffer ---
def sniff_loop(port: int, tracker: TerrariaStreamTracker, stop_event: threading.Event) -> None:
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
    sock.bind(("lo", 0))
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
    sock.settimeout(1.0)
    print(f"[sniffer] Escuchando pasivamente loopback puerto {port}...", file=sys.stderr, flush=True)
    try:
        while not stop_event.is_set():
            try:
                pkt, addr = sock.recvfrom(131072)
            except socket.timeout:
                continue
            except OSError:
                if stop_event.is_set():
                    break
                continue
            # Skip duplicate outgoing loopback packet on Linux
            if len(addr) >= 3 and addr[2] == socket.PACKET_OUTGOING:
                continue
            if len(pkt) < 14:
                continue
            ethertype = struct.unpack_from("!H", pkt, 12)[0]
            if ethertype == 0x0800:  # IPv4
                if len(pkt) < 34:
                    continue
                ihl = (pkt[14] & 0x0F) * 4
                if ihl < 20 or pkt[23] != 6:  # TCP
                    continue
                ip_total_len = struct.unpack_from("!H", pkt, 16)[0]
                ip_end = min(len(pkt), 14 + ip_total_len) if ip_total_len >= ihl else len(pkt)
                tcp_off = 14 + ihl
                dst_ip = pkt[30:34]
            elif ethertype == 0x86DD:  # IPv6
                if len(pkt) < 54 or pkt[20] != 6:  # TCP
                    continue
                payload_len = struct.unpack_from("!H", pkt, 18)[0]
                ip_end = min(len(pkt), 54 + payload_len)
                tcp_off = 54
                dst_ip = pkt[38:54]
            else:
                continue

            if tcp_off + 20 > ip_end:
                continue
            src_port, dst_port, seq = struct.unpack_from("!HHI", pkt, tcp_off)
            if src_port != port:
                continue
            data_off = ((pkt[tcp_off + 12] >> 4) & 0x0F) * 4
            flags = pkt[tcp_off + 13]
            pay_start = tcp_off + data_off
            if pay_start > ip_end:
                continue
            payload = pkt[pay_start:ip_end]
            tracker.feed_tcp(dst_ip, dst_port, seq, flags, payload)
    finally:
        sock.close()


def _read_proc_stat_cpu() -> tuple[int, int]:
    """Returns (idle_plus_iowait, total) CPU jiffies from /proc/stat."""
    with open("/proc/stat", "r", encoding="utf-8") as f:
        line = f.readline()
    parts = line.split()
    vals = [int(x) for x in parts[1:9]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return idle, sum(vals)


def collect_server_metrics(world_file: str = "") -> dict:
    """Collects host CPU, RAM, TerrariaServer RSS, disk, world size, and GPU info."""
    cpu_pct = 0.0
    cpu_cores = os.cpu_count() or 1
    try:
        idle1, tot1 = _read_proc_stat_cpu()
        time.sleep(0.35)
        idle2, tot2 = _read_proc_stat_cpu()
        dt = tot2 - tot1
        di = idle2 - idle1
        if dt > 0:
            cpu_pct = round(max(0.0, min(100.0, 100.0 * (1.0 - (di / dt)))), 1)
    except Exception:
        pass

    ram_total_mb = 0
    ram_used_mb = 0
    try:
        meminfo: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for ln in f:
                if ":" not in ln:
                    continue
                k, v = ln.split(":", 1)
                toks = v.strip().split()
                if toks and toks[0].isdigit():
                    meminfo[k.strip()] = int(toks[0])
        total_kb = meminfo.get("MemTotal", 0)
        avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        ram_total_mb = total_kb // 1024
        ram_used_mb = max(0, (total_kb - avail_kb) // 1024)
    except Exception:
        pass

    terraria_rss_kb = 0
    try:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            comm_path = f"/proc/{entry}/comm"
            try:
                with open(comm_path, "r", encoding="utf-8") as f:
                    comm = f.read().strip()
            except OSError:
                continue
            if comm.startswith("TerrariaServer"):
                status_path = f"/proc/{entry}/status"
                try:
                    with open(status_path, "r", encoding="utf-8") as f:
                        for ln in f:
                            if ln.startswith("VmRSS:"):
                                toks = ln.split()
                                if len(toks) >= 2 and toks[1].isdigit():
                                    terraria_rss_kb += int(toks[1])
                                break
                except OSError:
                    continue
    except Exception:
        pass
    terraria_ram_mb = terraria_rss_kb // 1024

    disk_total_gb = 0.0
    disk_used_gb = 0.0
    try:
        st = os.statvfs("/")
        disk_total_gb = round((st.f_blocks * st.f_frsize) / (1024 ** 3), 1)
        disk_used_gb = round(((st.f_blocks - st.f_bfree) * st.f_frsize) / (1024 ** 3), 1)
    except Exception:
        pass

    world_mb = 0.0
    try:
        if world_file and os.path.isfile(world_file):
            world_mb = round(os.path.getsize(world_file) / (1024 ** 2), 2)
    except Exception:
        pass

    gpu_label = "Sin GPU (VM CPU)"
    if shutil.which("nvidia-smi"):
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                if len(parts) >= 4:
                    gpu_label = f"{parts[0]} ({parts[1]}% · {parts[2]}/{parts[3]} MB)"
                else:
                    gpu_label = parts[0]
        except Exception:
            pass

    return {
        "event": "server_metrics",
        "cpu_pct": cpu_pct,
        "cpu_cores": cpu_cores,
        "ram_used_mb": ram_used_mb,
        "ram_total_mb": ram_total_mb,
        "terraria_ram_mb": terraria_ram_mb,
        "disk_used_gb": disk_used_gb,
        "disk_total_gb": disk_total_gb,
        "world_mb": world_mb,
        "gpu": gpu_label,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Passive Terraria 1.4.6.2 loopback sniffer")
    parser.add_argument("--exe", default="", help="Path to TerrariaServer.exe for localization extraction")
    parser.add_argument("--port", type=int, default=7777, help="Terraria server TCP port")
    parser.add_argument("--metrics", action="store_true", help="Print host/Terraria metrics JSON and exit")
    parser.add_argument("--world", default="", help="Path to active .wld file for world size metric")
    args = parser.parse_args()

    if args.metrics:
        print(json.dumps(collect_server_metrics(args.world)))
        return 0

    bot_url = os.environ.get("BOT_URL", "").strip()
    auth_secret = os.environ.get("BOT_AUTH_SECRET", "").strip()

    en_map, es_map = load_localization_from_exe(args.exe)
    sender = EventSender(bot_url, auth_secret)
    sender.start()
    tracker = TerrariaStreamTracker(en_map, es_map, sender.enqueue)

    stop_event = threading.Event()

    def _handle_sig(_signum: int, _frame: object) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    try:
        sniff_loop(args.port, tracker, stop_event)
    finally:
        sender.stop()
        sender.join(timeout=2.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
