"""Pure-Python Terraria .wld binary header parser and lightweight PNG map renderer."""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass, field
from typing import Optional

from PIL import Image


class BinaryReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.length = len(data)

    def remaining(self) -> int:
        return self.length - self.pos

    def read_bytes(self, n: int) -> bytes:
        if self.pos + n > self.length:
            raise ValueError(f"Unexpected EOF at {self.pos} (need {n} bytes)")
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def read_bool(self) -> bool:
        return self.read_bytes(1)[0] != 0

    def read_byte(self) -> int:
        return self.read_bytes(1)[0]

    def read_int16(self) -> int:
        return struct.unpack("<h", self.read_bytes(2))[0]

    def read_uint16(self) -> int:
        return struct.unpack("<H", self.read_bytes(2))[0]

    def read_int32(self) -> int:
        return struct.unpack("<i", self.read_bytes(4))[0]

    def read_uint32(self) -> int:
        return struct.unpack("<I", self.read_bytes(4))[0]

    def read_int64(self) -> int:
        return struct.unpack("<q", self.read_bytes(8))[0]

    def read_uint64(self) -> int:
        return struct.unpack("<Q", self.read_bytes(8))[0]

    def read_float(self) -> float:
        return struct.unpack("<f", self.read_bytes(4))[0]

    def read_double(self) -> float:
        return struct.unpack("<d", self.read_bytes(8))[0]

    def read_7bit_encoded_int(self) -> int:
        result = 0
        shift = 0
        while True:
            b = self.read_byte()
            result |= (b & 0x7F) << shift
            if (b & 0x80) == 0:
                break
            shift += 7
            if shift > 35:
                raise ValueError("Invalid 7-bit encoded int")
        return result

    def read_string(self) -> str:
        length = self.read_7bit_encoded_int()
        return self.read_bytes(length).decode("utf-8", errors="replace")

    def seek(self, pos: int) -> None:
        if pos < 0 or pos > self.length:
            raise ValueError(f"Seek out of bounds: {pos}")
        self.pos = pos


# Ordered progression checklist (Spanish display names)
BOSS_ORDER: list[tuple[str, str, str]] = [
    ("king_slime", "Rey Slime", "pre"),
    ("eye_of_cthulhu", "Ojo de Cthulhu", "pre"),
    ("evil_boss", "Devoramundos / Cerebro", "pre"),
    ("queen_bee", "Abeja Reina", "pre"),
    ("skeletron", "Skeletron", "pre"),
    ("deerclops", "Deerclops", "pre"),
    ("wall_of_flesh", "Muro de Carne (Hardmode)", "pre"),
    ("queen_slime", "Reina Slime", "hm"),
    ("twins", "Los Gemelos", "hm"),
    ("destroyer", "El Destructor", "hm"),
    ("skeletron_prime", "Skeletron Prime", "hm"),
    ("plantera", "Plantera", "hm"),
    ("golem", "Golem", "hm"),
    ("duke_fishron", "Duque Fishron", "hm"),
    ("empress_of_light", "Emperatriz de la Luz", "hm"),
    ("lunatic_cultist", "Sectario Lunático", "hm"),
    ("moon_lord", "Moon Lord", "hm"),
]

# Simple color palette for common tile IDs in rendered PNG map
TILE_COLORS: dict[int, tuple[int, int, int]] = {
    0: (151, 107, 75),     # Dirt
    1: (128, 128, 128),    # Stone
    2: (28, 216, 94),      # Grass
    23: (141, 137, 223),   # Corrupt grass
    25: (109, 90, 128),    # Ebonstone
    40: (150, 150, 150),   # Clay
    53: (186, 168, 84),    # Sand
    57: (142, 66, 66),     # Ash
    58: (102, 34, 34),     # Hellstone
    59: (92, 68, 73),      # Mud
    60: (143, 215, 29),    # Jungle grass
    70: (93, 127, 255),    # Mushroom grass
    109: (78, 193, 227),   # Hallowed grass
    112: (238, 225, 218),  # Ebonsand
    116: (238, 225, 218),  # Pearlsand
    117: (181, 172, 190),  # Pearlstone
    147: (211, 236, 241),  # Snow
    161: (144, 195, 232),  # Ice
    163: (174, 145, 214),  # Pink ice
    164: (218, 121, 121),  # Red ice
    199: (208, 80, 80),    # Crimson grass
    200: (174, 145, 214),  # Purple ice
    203: (132, 61, 61),    # Crimstone
    226: (141, 56, 0),     # Lihzahrd brick
    234: (180, 120, 100),  # Crimsand
}


def validate_wld_bytes(data: bytes) -> tuple[bool, str]:
    """Anti-corruption check for Terraria .wld binary files."""
    if not data or len(data) < 4096:
        return False, "El archivo está vacío o es demasiado pequeño para ser un mundo válido."
    try:
        r = BinaryReader(data)
        version = r.read_int32()
        if version < 88 or version > 500:
            return False, f"Versión de `.wld` no válida ({version})."
        magic = r.read_bytes(7)
        if magic != b"relogic":
            return False, "Cabecera mágica inválida (no es un archivo `.wld` de Terraria)."
        file_type = r.read_byte()
        if file_type != 2:
            return False, f"Tipo de archivo inválido ({file_type}; esperado 2 = World)."
        return True, f"Válido (versión interna {version}, {len(data)/(1024*1024):.2f} MB)"
    except Exception as exc:
        return False, f"Error leyendo archivo `.wld`: {exc}"


@dataclass
class WorldInfo:
    version: int
    world_name: str
    seed: str = ""
    width: int = 0
    height: int = 0
    difficulty: int = 0
    is_crimson: bool = False
    hardmode: bool = False
    spawn_meteor: bool = False
    shadow_orb_count: int = 0
    altar_count: int = 0
    bosses: dict[str, bool] = field(default_factory=dict)
    events: dict[str, bool] = field(default_factory=dict)
    npcs: dict[str, bool] = field(default_factory=dict)
    ores: list[str] = field(default_factory=list)
    tiles_offset: int = 0
    surface_layer: int = 0
    rock_layer: int = 0
    spawn_x: int = 0
    spawn_y: int = 0
    tile_frame_important: list[bool] = field(default_factory=list)

    @property
    def size_label(self) -> str:
        if self.width <= 4500:
            return "Pequeño"
        if self.width <= 6600:
            return "Mediano"
        return "Grande"

    @property
    def difficulty_label(self) -> str:
        return {0: "Clásico", 1: "Experto", 2: "Maestro", 3: "Viaje"}.get(
            self.difficulty, str(self.difficulty)
        )

    @property
    def evil_label(self) -> str:
        return "Carmesí" if self.is_crimson else "Corrupción"

    def defeated_count(self) -> int:
        return sum(1 for key, _, _ in BOSS_ORDER if self.bosses.get(key))

    def next_boss(self) -> Optional[str]:
        for key, label, _ in BOSS_ORDER:
            if not self.bosses.get(key):
                return label
        return None


def parse_wld_header(data: bytes) -> WorldInfo:
    ok, reason = validate_wld_bytes(data)
    if not ok:
        raise ValueError(reason)

    r = BinaryReader(data)
    version = r.read_int32()
    r.read_bytes(7)  # "relogic"
    r.read_byte()    # file type (2)
    r.read_uint32()  # revision
    r.read_uint64()  # flags / favorite

    num_sections = r.read_int16()
    section_offsets = [r.read_int32() for _ in range(num_sections)]

    num_tiles = r.read_int16()
    tile_frame_important: list[bool] = []
    mask = 0x80
    cur_byte = 0
    for _ in range(num_tiles):
        if mask == 0x80:
            cur_byte = r.read_byte()
            mask = 0x01
        else:
            mask <<= 1
        tile_frame_important.append((cur_byte & mask) != 0)

    # Move strictly to section 0 (Header)
    r.seek(section_offsets[0])

    world_name = r.read_string()
    seed = r.read_string() if version >= 179 else ""
    if version >= 179:
        r.read_uint64()  # worldGeneratorVersion
    if version >= 181:
        r.read_bytes(16)  # UUID
    r.read_int32()  # worldID

    r.read_int32()  # leftWorld
    r.read_int32()  # rightWorld
    r.read_int32()  # topWorld
    r.read_int32()  # bottomWorld

    height = r.read_int32()
    width = r.read_int32()

    difficulty = 0
    if version >= 209:
        difficulty = r.read_int32()  # 0=Classic,1=Expert,2=Master,3=Journey
        r.read_bool()  # drunkWorld
        if version >= 222:
            r.read_bool()  # getGoodWorld (for the worthy)
        if version >= 227:
            r.read_bool()  # tenthAnniversaryWorld
        if version >= 238:
            r.read_bool()  # dontStarveWorld
        if version >= 239:
            r.read_bool()  # notTheBeesWorld
        if version >= 241:
            r.read_bool()  # remixWorld
        if version >= 249:
            r.read_bool()  # noTrapsWorld
        if version >= 266:
            r.read_bool()  # zenithWorld
        if version >= 302:
            r.read_bool()  # skyblockWorld (1.4.5+)
    elif version >= 112:
        difficulty = 1 if r.read_bool() else 0

    r.read_int64()  # creationTime
    if version >= 284:
        r.read_int64()  # lastPlayed
    r.read_byte()   # moonType
    r.read_int32(); r.read_int32(); r.read_int32()  # treeX
    r.read_int32(); r.read_int32(); r.read_int32(); r.read_int32()  # treeStyle
    r.read_int32(); r.read_int32(); r.read_int32()  # caveBackX
    r.read_int32(); r.read_int32(); r.read_int32(); r.read_int32()  # caveBackStyle
    r.read_int32()  # iceBackStyle
    r.read_int32()  # jungleBackStyle
    r.read_int32()  # hellBackStyle

    spawn_x = r.read_int32()  # spawnTileX
    spawn_y = r.read_int32()  # spawnTileY
    surface_layer = int(r.read_double())
    rock_layer = int(r.read_double())
    r.read_double()  # tempTime
    r.read_bool()    # tempDayTime
    r.read_int32()   # tempMoonPhase
    r.read_bool()    # tempBloodMoon
    r.read_bool()    # tempEclipse

    r.read_int32()   # dungeonX
    r.read_int32()   # dungeonY
    is_crimson = r.read_bool()

    downed_boss_1 = r.read_bool()      # Eye of Cthulhu
    downed_boss_2 = r.read_bool()      # EoW / BoC
    downed_boss_3 = r.read_bool()      # Skeletron
    downed_queen_bee = r.read_bool()   # Queen Bee
    downed_destroyer = r.read_bool()   # MechBoss1 (Destroyer)
    downed_twins = r.read_bool()       # MechBoss2 (Twins)
    downed_prime = r.read_bool()       # MechBoss3 (Skeletron Prime)
    r.read_bool()                      # downedMechBossAny
    downed_plantera = r.read_bool()    # Plantera
    downed_golem = r.read_bool()       # Golem
    downed_king_slime = r.read_bool()  # King Slime
    saved_goblin = r.read_bool()
    saved_wizard = r.read_bool()
    saved_mech = r.read_bool()
    downed_goblins = r.read_bool()
    downed_clown = r.read_bool()
    downed_frost = r.read_bool()
    downed_pirates = r.read_bool()
    r.read_bool()  # shadowOrbSmashed
    spawn_meteor = r.read_bool()
    shadow_orb_count = r.read_byte()
    altar_count = r.read_int32()
    hardmode = r.read_bool()
    after_party_of_doom = r.read_bool() if version >= 257 else False
    r.read_int32()  # invasionDelay
    r.read_int32()  # invasionSize
    r.read_int32()  # invasionType
    r.read_double() # invasionX
    if version >= 118:
        r.read_double()  # slimeRainTime
    if version >= 113:
        r.read_byte()    # sundialCooldown
    r.read_bool()   # raining
    r.read_int32()  # rainTime
    r.read_float()  # maxRain
    ore_1 = r.read_int32()
    ore_2 = r.read_int32()
    ore_3 = r.read_int32()
    # Styles (8 bytes)
    r.read_bytes(8)
    r.read_int32()  # cloudBGActive
    r.read_int16()  # numClouds
    r.read_float()  # windSpeedSet
    num_anglers = r.read_int32()
    for _ in range(num_anglers):
        r.read_string()
    saved_angler = r.read_bool()
    r.read_int32()  # anglerQuest
    saved_stylist = r.read_bool()
    saved_tax_collector = r.read_bool()
    if version >= 201:
        r.read_bool()  # savedGolfer
    r.read_int32()  # invasionSizeStart
    r.read_int32()  # cultistDelay
    num_banners = r.read_int16()
    r.read_bytes(num_banners * 4)
    if version >= 289:
        num_claimable = r.read_int16()
        r.read_bytes(num_claimable * 2)
    r.read_bool()  # fastForwardTime
    downed_fishron = r.read_bool()
    downed_martians = r.read_bool()
    downed_ancient_cultist = r.read_bool()
    downed_moonlord = r.read_bool()
    downed_halloween_king = r.read_bool()
    downed_halloween_tree = r.read_bool()
    downed_christmas_ice_queen = r.read_bool()
    downed_christmas_santank = r.read_bool()
    downed_christmas_tree = r.read_bool()
    downed_tower_solar = r.read_bool()
    downed_tower_vortex = r.read_bool()
    downed_tower_nebula = r.read_bool()
    downed_tower_stardust = r.read_bool()
    r.read_bool()  # TowerActiveSolar
    r.read_bool()  # TowerActiveVortex
    r.read_bool()  # TowerActiveNebula
    r.read_bool()  # TowerActiveStardust
    r.read_bool()  # LunarApocalypseIsUp
    r.read_bool()  # partyManual
    r.read_bool()  # partyGenuine
    r.read_int32() # partyCooldown
    num_partying = r.read_int32()
    r.read_bytes(num_partying * 4)
    r.read_bool()  # sandstormHappening
    r.read_int32() # sandstormTimeLeft
    r.read_float() # sandstormSeverity
    r.read_float() # sandstormIntendedSeverity
    saved_bartender = r.read_bool()
    downed_dd2_t1 = r.read_bool()
    downed_dd2_t2 = r.read_bool()
    downed_dd2_t3 = r.read_bool()

    # Exact Terraria 1.4.x header layout (verified against TEdit World.FileV2.cs and v329)
    if version > 194:
        r.read_byte()  # MushroomBg
    if version >= 215:
        r.read_byte()  # UnderworldBg
    if version >= 195:
        r.read_bytes(3)  # BgTree2, BgTree3, BgTree4
    if version >= 204:
        r.read_bool()  # CombatBookUsed
    if version >= 207:
        r.read_int32()  # LanternNightCooldown
        r.read_bool()   # LanternNightGenuine
        r.read_bool()   # LanternNightManual
        r.read_bool()   # LanternNightNextNightIsGenuine
    if version >= 211:
        num_tree_tops = r.read_int32()
        r.read_bytes(num_tree_tops * 4)
    if version >= 212:
        r.read_bool()  # ForceHalloweenForToday
        r.read_bool()  # ForceXMasForToday
    pre_ores: tuple[int, ...] = ()
    if version >= 216:
        pre_ores = (r.read_int32(), r.read_int32(), r.read_int32(), r.read_int32())
    if version >= 217:
        r.read_bytes(3)  # BoughtCat, BoughtDog, BoughtBunny
    downed_empress = False
    downed_queen_slime = False
    if version >= 223:
        downed_empress = r.read_bool()
        downed_queen_slime = r.read_bool()
    downed_deerclops = False
    if version >= 240:
        downed_deerclops = r.read_bool()

    ore_map = {
        7: "Cobre", 166: "Estaño",
        6: "Hierro", 167: "Plomo",
        9: "Plata", 168: "Tungsteno",
        8: "Oro", 169: "Platino",
        107: "Cobalto", 221: "Paladio",
        108: "Mitrilo", 222: "Oricalco",
        111: "Adamantita", 223: "Titanio",
    }
    ores: list[str] = []
    for o in pre_ores + (ore_1, ore_2, ore_3):
        label = ore_map.get(o)
        if label and label not in ores:
            ores.append(label)

    bosses = {
        "king_slime": downed_king_slime,
        "eye_of_cthulhu": downed_boss_1,
        "evil_boss": downed_boss_2,
        "queen_bee": downed_queen_bee,
        "skeletron": downed_boss_3,
        "deerclops": downed_deerclops,
        "wall_of_flesh": hardmode,
        "queen_slime": downed_queen_slime,
        "twins": downed_twins,
        "destroyer": downed_destroyer,
        "skeletron_prime": downed_prime,
        "plantera": downed_plantera,
        "golem": downed_golem,
        "duke_fishron": downed_fishron,
        "empress_of_light": downed_empress,
        "lunatic_cultist": downed_ancient_cultist,
        "moon_lord": downed_moonlord,
    }
    events = {
        "goblin_army": downed_goblins,
        "frost_legion": downed_frost,
        "pirates": downed_pirates,
        "martians": downed_martians,
        "pumpkin_moon": downed_halloween_king or downed_halloween_tree,
        "frost_moon": downed_christmas_ice_queen or downed_christmas_santank or downed_christmas_tree,
        "old_ones_army": downed_dd2_t1 or downed_dd2_t2 or downed_dd2_t3,
        "pillars": downed_tower_solar and downed_tower_vortex and downed_tower_nebula and downed_tower_stardust,
        "clown": downed_clown,
        "after_party_of_doom": after_party_of_doom,
    }
    npcs = {
        "Duende Chapucero": saved_goblin,
        "Mecánica": saved_mech,
        "Mago": saved_wizard,
        "Pescador": saved_angler,
        "Estilista": saved_stylist,
        "Recaudador": saved_tax_collector,
        "Tabernero": saved_bartender,
    }

    tiles_offset = section_offsets[1] if len(section_offsets) > 1 else 0

    return WorldInfo(
        version=version,
        world_name=world_name,
        seed=seed,
        width=width,
        height=height,
        difficulty=difficulty,
        is_crimson=is_crimson,
        hardmode=hardmode,
        spawn_meteor=spawn_meteor,
        shadow_orb_count=shadow_orb_count,
        altar_count=altar_count,
        bosses=bosses,
        events=events,
        npcs=npcs,
        ores=ores,
        tiles_offset=tiles_offset,
        surface_layer=surface_layer,
        rock_layer=rock_layer,
        spawn_x=spawn_x,
        spawn_y=spawn_y,
        tile_frame_important=tile_frame_important,
    )


def render_world_map_png(data: bytes, max_width: int = 840) -> Optional[bytes]:
    """Renders a downscaled PNG map image of a Terraria .wld file."""
    try:
        info = parse_wld_header(data)
        if not info.tiles_offset or info.width <= 0 or info.height <= 0:
            return None

        r = BinaryReader(data)
        r.seek(info.tiles_offset)

        step = max(1, info.width // max_width)
        out_w = (info.width + step - 1) // step
        out_h = (info.height + step - 1) // step
        img = Image.new("RGB", (out_w, out_h), (132, 170, 248))
        px = img.load()
        assert px is not None

        sky_color = (132, 170, 248)
        cave_color = (74, 67, 60)
        hell_color = (30, 14, 14)
        water_color = (38, 108, 224)
        lava_color = (253, 82, 0)
        honey_color = (254, 194, 20)
        default_tile = (135, 130, 125)
        frame_important = info.tile_frame_important
        n_fi = len(frame_important)

        for x in range(info.width):
            y = 0
            ox = x // step
            draw_col = (x % step == 0) and (ox < out_w)
            while y < info.height:
                flags1 = r.read_byte()
                flags2 = 0
                flags3 = 0
                if flags1 & 0x01:
                    flags2 = r.read_byte()
                    if flags2 & 0x01:
                        flags3 = r.read_byte()
                        if flags3 & 0x01:
                            r.read_byte()  # flags4 (1.4.4+)

                has_tile = (flags1 & 0x02) != 0
                tile_type = -1
                if has_tile:
                    if flags1 & 0x20:
                        tile_type = r.read_uint16()
                    else:
                        tile_type = r.read_byte()
                    if tile_type < n_fi and frame_important[tile_type]:
                        r.read_bytes(4)  # frameX, frameY
                    if flags3 & 0x08:
                        r.read_byte()  # tile color

                has_wall = (flags1 & 0x04) != 0
                if has_wall:
                    r.read_byte()  # wall id low
                    if flags3 & 0x10:
                        r.read_byte()  # wall color

                liquid_type = (flags1 & 0x18) >> 3
                if liquid_type != 0:
                    r.read_byte()  # liquid volume

                if flags3 & 0x40:
                    r.read_byte()  # wall id high

                rle_type = (flags1 & 0xC0) >> 6
                if rle_type == 0:
                    rle = 0
                elif rle_type == 1:
                    rle = r.read_byte()
                else:
                    rle = r.read_int16()

                if draw_col:
                    if has_tile:
                        color = TILE_COLORS.get(tile_type, default_tile)
                    elif liquid_type == 1:
                        color = water_color
                    elif liquid_type == 2:
                        color = lava_color
                    elif liquid_type == 3:
                        color = honey_color
                    elif has_wall:
                        color = hell_color if y > info.height - 200 else cave_color
                    else:
                        if y < info.surface_layer:
                            color = sky_color
                        elif y > info.height - 200:
                            color = hell_color
                        else:
                            color = cave_color

                    y_end = min(info.height, y + rle + 1)
                    # Draw sampled pixels
                    oy_start = y // step
                    oy_end = min(out_h, (y_end - 1) // step + 1)
                    for oy in range(oy_start, oy_end):
                        px[ox, oy] = color

                y += rle + 1

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    except Exception:
        return None


def parse_wld_chests(data: bytes) -> list[dict]:
    """Reads all chests (position, custom name, and stacked items) from a .wld file."""
    ok, _ = validate_wld_bytes(data)
    if not ok:
        return []
    try:
        r = BinaryReader(data)
        version = r.read_int32()
        r.read_bytes(7)  # relogic
        r.read_byte()    # file type
        r.read_uint32()  # revision
        r.read_uint64()  # flags
        num_sections = r.read_int16()
        section_offsets = [r.read_int32() for _ in range(num_sections)]
        if len(section_offsets) < 3:
            return []

        r.seek(section_offsets[2])
        num_chests = r.read_int16()
        global_max_items = r.read_int16() if version < 294 else 0
        chests: list[dict] = []

        for _ in range(num_chests):
            x = r.read_int32()
            y = r.read_int32()
            name = r.read_string()
            max_items = r.read_int32() if version >= 294 else global_max_items
            items: list[dict] = []
            for _ in range(max_items):
                stack = r.read_int16()
                if stack > 0:
                    item_id = r.read_int32()
                    prefix = r.read_byte()
                    items.append({"id": item_id, "stack": stack, "prefix": prefix})
            chests.append({"x": x, "y": y, "name": name.strip(), "items": items})

        return chests
    except Exception:
        return []


def filter_base_chests(
    chests: list[dict],
    center_x: int,
    center_y: int,
    radius_x: int = 100,
    radius_y: int = 60,
    mode: str = "ambos",
) -> list[dict]:
    """Filters chests to only the players' base (near spawn/base center and/or renamed)."""
    filtered: list[dict] = []
    for c in chests:
        is_named = bool((c.get("name") or "").strip())
        in_radius = (
            abs(int(c.get("x", 0)) - center_x) <= radius_x
            and abs(int(c.get("y", 0)) - center_y) <= radius_y
        )
        if mode == "nombrados":
            keep = is_named
        elif mode == "radio":
            keep = in_radius
        else:  # "ambos": near base OR explicitly renamed by players
            keep = in_radius or is_named
        if keep:
            filtered.append(c)
    return filtered

