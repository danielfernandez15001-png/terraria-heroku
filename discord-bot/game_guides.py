"""Pure-Python Spanish game guides, progression metadata, potion recipes, roles, alerts, and achievements."""

from __future__ import annotations

from typing import Callable, Optional


# --- Verified ingredient labels for potion craftability reporting ---
INGREDIENT_LABELS: dict[int, str] = {
    126: "Agua embotellada",
    313: "Resplandor diurno",
    315: "Raíz intermitente",
    314: "Luz de luna",
    317: "Hoja de agua",
    316: "Malahierba",
    2358: "Espinatemblor",
    318: "Resplandor de fuego",
    5: "Champiñón",
    183: "Champiñón brillante",
    11: "Mineral de hierro",
    700: "Mineral de plomo",
    276: "Cactus",
    150: "Telaraña",
    23: "Gel",
    75: "Estrella fugaz",
    38: "Lentes",
    173: "Obsidiana",
    275: "Coral",
    319: "Aleta de tiburón",
    320: "Pluma",
    154: "Hueso",
    14: "Mineral de plata",
    701: "Mineral de tungsteno",
    13: "Mineral de oro",
    702: "Mineral de platino",
    2303: "Pez de cueva blindado",
    2318: "Ebonkoi",
    2319: "Hemopiraña",
    2310: "Prismita",
    2305: "Pez tigre carmesí",
    2306: "Mendo congelado",
    2311: "Pez manteca multicolor",
    2313: "Bacalao doble",
    2309: "Pez espectacular",
    2312: "Koi aletafina",
    2315: "Pez de obsidiana",
    2321: "Pez apestoso",
    2314: "Aleta de miel",
    323: "Mandíbula de hormiga león",
    501: "Polvo de hada",
    502: "Fragmento de cristal",
}


# --- Boss preparation guides (all 17 keys of BOSS_ORDER) ---
BOSS_PREP_GUIDES: dict[str, dict] = {
    "king_slime": {
        "title": "👑 Rey Slime",
        "wiki_page": "King Slime",
        "summon_ids": [560],
        "summon_text": "Usa **Corona de slime** (20 gel + corona de oro/platino en altar) o espera una Lluvia de Slimes.",
        "arena": "Plataforma recta larga de madera (~120 bloques) con fogatas y una cuerda de ~30 bloques hacia arriba.",
        "master_tip": "Mantén distancia con botas/gancho; cuando se teletransporte, salta lateralmente. Suelta la **Montura de slime**.",
        "potion_ids": [292, 289, 290, 188],
    },
    "eye_of_cthulhu": {
        "title": "👁️ Ojo de Cthulhu",
        "wiki_page": "Eye of Cthulhu",
        "summon_ids": [43],
        "summon_text": "Usa **Ojo de aspecto sospechoso** de noche (6 lentes en altar demoníaco/carmesí) o aparece solo con 200+ vida.",
        "arena": "2–3 pisos largos de plataformas separados 12–15 bloques, fogatas y linternas de corazón.",
        "master_tip": "En fase 2 en Modo Maestro encadena embestidas veloces: corre en línea recta con **Botas de Hermes** y cambia de nivel con gancho.",
        "potion_ids": [292, 289, 290, 2346, 188],
    },
    "evil_boss": {
        "title": "🐛 Devoramundos / Cerebro de Cthulhu",
        "wiki_page": "Eater of Worlds",
        "summon_ids": [70, 1331],
        "summon_text": "Rompe 3 Orbes Sombríos / Corazones Carmesí o usa **Cebo de gusanos** / **Espina dorsal sangrienta** en la maldad.",
        "arena": "Arena ancha de 2–3 pisos en la Corrupción o cámara subterránea del Carmesí con fogatas.",
        "master_tip": "Usa armas perforantes (flechas de bufón, granadas, lanzas) para golpear varios segmentos/creepers a la vez.",
        "potion_ids": [292, 289, 290, 2346, 2349, 2347, 188],
    },
    "queen_bee": {
        "title": "🐝 Abeja Reina",
        "wiki_page": "Queen Bee",
        "summon_ids": [1133],
        "summon_text": "Rompe una larva en una colmena de la Jungla subterránea o usa **Abejaminación** dentro de la Jungla.",
        "arena": "2–3 pisos anchos dentro o en la superficie de la Jungla (no salgas del bioma para que no se enfurezca).",
        "master_tip": "Equipa **Bezoar** si ya lo tienes (anula el veneno) y usa escudo para cubrirte de las embestidas laterales.",
        "potion_ids": [292, 289, 290, 2346, 2349, 188],
    },
    "skeletron": {
        "title": "💀 Skeletron",
        "wiki_page": "Skeletron",
        "summon_ids": [],
        "summon_text": "Habla con el **Anciano** en la entrada de la Mazmorra de noche y elige *Maldición* (*Curse*).",
        "arena": "2–3 pisos amplios sobre el techo de la Mazmorra con fogatas, linternas de corazón y girasoles.",
        "master_tip": "Destruye **ambas manos primero** (bajan su defensa brutalmente). Cuando gire la cabeza, haz dash/vuela en círculo para esquivar calaveras.",
        "potion_ids": [292, 289, 290, 2346, 2349, 2347, 188],
    },
    "deerclops": {
        "title": "🦌 Deerclops",
        "wiki_page": "Deerclops",
        "summon_ids": [5120],
        "summon_text": "Usa **Trasto de ciervo** en la Tundra o aparece a medianoche durante una ventisca.",
        "arena": "Terreno plano en la nieve con plataformas a 10 bloques para evitar ondas de hielo.",
        "master_tip": "No desaparece al morir si queda otro jugador o vuelves rápido. Quédate cerca de sus piernas para evitar las manos sombrías.",
        "potion_ids": [292, 289, 290, 2346, 2349, 188],
    },
    "wall_of_flesh": {
        "title": "🔥 Muro de Carne (Hardmode)",
        "wiki_page": "Wall of Flesh",
        "summon_ids": [267],
        "summon_text": "Lanza un **Muñeco vudú del guía** a la lava en el Infierno (con el Guía vivo).",
        "arena": "Puente recto de 1,000–1,500 bloques en el Infierno despejando edificios y dejando rendijas para drenar lava de slimes.",
        "master_tip": "Al final acelera muchísimo en Maestro: reserva **Botas espectrales/relámpago**, **Abegranadas** o **Cañón de estrellas** y toma Piel obsidiana.",
        "potion_ids": [292, 289, 290, 288, 2346, 2349, 2347, 188],
    },
    "queen_slime": {
        "title": "💗 Reina Slime",
        "wiki_page": "Queen Slime",
        "summon_ids": [4988],
        "summon_text": "Usa **Cristal gelatinoso** en la Bendición (se recoge en paredes/suelo de la Bendición subterránea).",
        "arena": "Asfalto o 2–3 plataformas muy largas sobre la Bendición con alas y **Botas de terrachispa**.",
        "master_tip": "En fase 2 vuela y llueve slimes explosivos: muévete continuamente en diagonal y prioriza esquivar los cristales púrpuras.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "twins": {
        "title": "👀 Los Gemelos",
        "wiki_page": "The Twins",
        "summon_ids": [544],
        "summon_text": "Usa **Ojo mecánico** de noche en Hardmode (3 lentes + 5 lingotes hierro/plomo + 6 almas de luz).",
        "arena": "Puente aéreo largo de ~400–600 bloques (idealmente asfalto) con fogatas, linternas y estatuas de bastet.",
        "master_tip": "Enfoca **100% en Spazmatism** (el verde) primero; no actives fase 2 de ambos a la vez o el fuego maldito te barre.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "destroyer": {
        "title": "🐛 El Destructor",
        "wiki_page": "The Destroyer",
        "summon_ids": [556],
        "summon_text": "Usa **Gusano mecánico** de noche en Hardmode (6 trozos podridos/vértebras + 5 hierro/plomo + 6 almas de noche).",
        "arena": "Caja o plataforma elevada (~150 bloques sobre el suelo) con suelo sólido bajo ti para cubrirte de los láseres.",
        "master_tip": "El cabezazo en Maestro mata casi de un toque: vigila el minimapa y limpia las **Sondas** rápido (sueltan corazones).",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "skeletron_prime": {
        "title": "🤖 Skeletron Prime",
        "wiki_page": "Skeletron Prime",
        "summon_ids": [557],
        "summon_text": "Usa **Cráneo mecánico** de noche en Hardmode (30 huesos + 5 hierro/plomo + 3 almas de luz + 3 de noche).",
        "arena": "2–3 pisos amplios o puente de asfalto con buen espacio vertical para volar en círculo.",
        "master_tip": "Prioriza destruir el **Láser** y la **Sierra** primero. En Maestro las bombas destruyen bloques: evita pelear dentro de la base.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "plantera": {
        "title": "🌿 Plantera",
        "wiki_page": "Plantera",
        "summon_ids": [],
        "summon_text": "Rompe un **Bulbo de Plantera** rosado brillante en la Jungla subterránea (tras derrotar a los 3 jefes mecánicos).",
        "arena": "Caverna excavada de ~100×80 bloques con 3–4 filas de plataformas, miel, fogatas y linternas de corazón (sin salirse de la Jungla).",
        "master_tip": "En fase 1 gira lento alrededor de ella para evitar espinas. En fase 2 haz círculos amplios (o usa un pasillo de teletransportadores).",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "golem": {
        "title": "🗿 Golem",
        "wiki_page": "Golem",
        "summon_ids": [1293],
        "summon_text": "Usa una **Célula de poder de lihzahrd** en el altar dentro del Templo de la Jungla (tras Plantera).",
        "arena": "Plataforma larga arriba dentro de la sala del templo, quita todas las trampas con cizalla/pico y pon fogatas.",
        "master_tip": "Rompe ambos puños primero para frenar sus golpes. En fase 2 la cabeza dispara láseres rápidos: vuela sobre ella de lado a lado.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "duke_fishron": {
        "title": "🦈 Duque Fishron",
        "wiki_page": "Duke Fishron",
        "summon_ids": [2673],
        "summon_text": "Pesca en el **Océano** usando un **Gusano de trufa** como cebo (se atrapa en champiñón subterráneo).",
        "arena": "2–3 plataformas muy largas sobre el Océano (no te salgas del bioma o se enfurece) con teletransportadores o asfalto.",
        "master_tip": "En fase 3 (niebla azul) alterna teletransporte y embestidas: **1 → 2 → 3**. Salta/haz dash perpendicular justo tras verlo aparecer.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "empress_of_light": {
        "title": "🦋 Emperatriz de la Luz",
        "wiki_page": "Empress of Light",
        "summon_ids": [4961],
        "summon_text": "Mata una **Crisopa prismática** en la superficie de la Bendición de noche (¡de día mata de 1 golpe, pero suelta la Terraprisma!).",
        "arena": "Pista larga de asfalto o plataformas sobre la Bendición con la mejor movilidad aérea posible (ej. Tabla de insignias/alas).",
        "master_tip": "Sus ataques siguen un **orden exacto** y brillan antes de salir: memoriza el ritmo, evita volar en línea recta durante los rayos etéreos.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "lunatic_cultist": {
        "title": "🧙 Sectario Lunático",
        "wiki_page": "Lunatic Cultist",
        "summon_ids": [],
        "summon_text": "Derrota a los 4 cultistas rezando frente a la entrada de la Mazmorra tras vencer al Golem.",
        "arena": "Misma arena amplia encima de la Mazmorra; agrega fogatas y linternas.",
        "master_tip": "Cuando cree clones y haga el círculo ritual, dispara **solo al verdadero** (tiene ojos/banda cuadrada y no emite brillo blanco) para evitar al dragón.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 499],
    },
    "moon_lord": {
        "title": "🌙 Moon Lord",
        "wiki_page": "Moon Lord",
        "summon_ids": [3601],
        "summon_text": "Destruye las **4 Torres Celestiales** o usa un **Sello celestial** (20 de cada fragmento celestial).",
        "arena": "Pista aérea muy larga de asfalto (1,000+ bloques) con casa de la Enfermera accesible (o bloques encima para bloquear el rayo láser).",
        "master_tip": "Baja los **2 ojos de las manos y la frente casi a la vez** antes de romperlos. Guarda **Vara de la discordia** para saltar el Rayo mortal.",
        "potion_ids": [292, 289, 290, 2346, 2345, 2349, 2347, 2323, 3544],
    },
}


def get_boss_guide(boss_key: str, is_crimson: bool = False) -> dict:
    """Returns a copy of a boss prep guide, adapting evil_boss to Crimson vs Corruption."""
    base = dict(BOSS_PREP_GUIDES.get(boss_key, BOSS_PREP_GUIDES["king_slime"]))
    if boss_key == "evil_boss":
        if is_crimson:
            base["title"] = "🧠 Cerebro de Cthulhu"
            base["wiki_page"] = "Brain of Cthulhu"
            base["summon_ids"] = [1331]
            base["summon_text"] = (
                "Rompe **3 Corazones Carmesí** en las cuevas del Carmesí o usa una **Espina dorsal sangrienta**."
            )
            base["master_tip"] = (
                "Fase 1: limpia los **Creepers** con armas de área/perforantes. "
                "Fase 2: el Cerebro verdadero no es translúcido y el knockback sí lo frena."
            )
        else:
            base["title"] = "🐛 Devoramundos"
            base["wiki_page"] = "Eater of Worlds"
            base["summon_ids"] = [70]
            base["summon_text"] = (
                "Rompe **3 Orbes Sombríos** en la Corrupción o usa un **Cebo de gusanos**."
            )
            base["master_tip"] = (
                "En Maestro dispara saliva verde en la superficie: quédate atento a los segmentos "
                "y destrúyelos con flechas de bufón, granadas o armas perforantes."
            )
    return base


_BOSS_EN_TO_GUIDE_KEY: dict[str, str] = {
    "king slime": "king_slime",
    "eye of cthulhu": "eye_of_cthulhu",
    "eater of worlds": "evil_boss",
    "brain of cthulhu": "evil_boss",
    "queen bee": "queen_bee",
    "skeletron": "skeletron",
    "deerclops": "deerclops",
    "wall of flesh": "wall_of_flesh",
    "queen slime": "queen_slime",
    "the twins": "twins",
    "twins": "twins",
    "retinazer": "twins",
    "spazmatism": "twins",
    "the destroyer": "destroyer",
    "destroyer": "destroyer",
    "skeletron prime": "skeletron_prime",
    "plantera": "plantera",
    "golem": "golem",
    "duke fishron": "duke_fishron",
    "empress of light": "empress_of_light",
    "lunatic cultist": "lunatic_cultist",
    "moon lord": "moon_lord",
}


def get_boss_combat_tip(boss_name_en: str) -> Optional[str]:
    """Returns a short Spanish Master Mode survival tip for a live boss_awoken event."""
    low = (boss_name_en or "").strip().lower()
    key = _BOSS_EN_TO_GUIDE_KEY.get(low)
    if not key:
        return None
    if key == "evil_boss":
        return get_boss_guide("evil_boss", is_crimson=("brain" in low))["master_tip"]
    return BOSS_PREP_GUIDES[key]["master_tip"]


# --- Classes & Progression Gear ---
CLASS_META: dict[str, dict] = {
    "melee": {
        "key": "melee",
        "role_key": "class_melee",
        "name": "Guerrero",
        "label": "⚔️ Guerrero",
        "emoji": "⚔️",
        "color": 0xE74C3C,
        "summary": "Tanque del grupo con la mayor defensa; ideal para atraer jefes con espadas, yoyos y lanzas.",
    },
    "ranger": {
        "key": "ranger",
        "role_key": "class_ranger",
        "name": "Tirador",
        "label": "🏹 Tirador",
        "emoji": "🏹",
        "color": 0x2ECC71,
        "summary": "Daño constante y seguro a larga distancia con arcos, pistolas, municiones especiales y escopetas.",
    },
    "mage": {
        "key": "mage",
        "role_key": "class_mage",
        "name": "Mago",
        "label": "🔮 Mago",
        "emoji": "🔮",
        "color": 0x9B59B6,
        "summary": "Alto daño en área y efectos mágicos únicos a cambio de menor defensa y gestión de maná.",
    },
    "summoner": {
        "key": "summoner",
        "role_key": "class_summoner",
        "name": "Invocador",
        "label": "👻 Invocador",
        "emoji": "👻",
        "color": 0x3498DB,
        "summary": "Súbditos + látigos para daño brutal continuo; poca defensa pero te enfocas 100% en esquivar.",
    },
}


def get_world_stage(progress: dict) -> tuple[str, str]:
    """Detects the current progression stage from state.progress."""
    bosses = progress.get("bosses") or {}
    if bosses.get("moon_lord"):
        return "endgame", "Endgame · Post-Moon Lord"
    if bosses.get("golem"):
        return "post_golem", "Post-Golem · Pre-Moon Lord"
    if bosses.get("plantera"):
        return "post_plantera", "Post-Plantera · Pre-Golem"
    if bosses.get("twins") and bosses.get("destroyer") and bosses.get("skeletron_prime"):
        return "post_mechs", "Post-Mecánicos · Pre-Plantera"
    if progress.get("hardmode") or bosses.get("wall_of_flesh"):
        return "early_hm", "Inicio Hardmode · Pre-Mecánicos"
    if bosses.get("skeletron"):
        return "pre_wof", "Pre-Muro de Carne"
    if bosses.get("eye_of_cthulhu") or bosses.get("evil_boss"):
        return "pre_skeletron", "Post-Ojo / Maldad · Pre-Skeletron"
    return "pre_boss", "Pre-Jefes / Inicio"


CLASS_STAGE_GEAR: dict[str, dict[str, dict[str, str]]] = {
    "pre_boss": {
        "melee": {
            "armor": "Oro / Platino (o Plata / Tungsteno)",
            "weapons": "Cuchilla de hielo, Bumerán encantado, Yoyo de amazonia",
            "accessories": "Botas de Hermes, Nube en botella, Collar de pánico / Bandas de regeneración",
        },
        "ranger": {
            "armor": "Oro / Platino (o Ninja del Rey Slime)",
            "weapons": "Arco de oro/platino + Flechas flameantes/bufón, Búho/Boomstick, Minishark",
            "accessories": "Botas de Hermes, Nube en botella, Garra / Anillo de regeneración",
        },
        "mage": {
            "armor": "Túnica de diamante + Sombrero de mago (o Jungla)",
            "weapons": "Báculo de diamante/rubí, Chispas heladas, Cetro de agua",
            "accessories": "Banda de poder estelar, Botas de Hermes, Nube en botella",
        },
        "summoner": {
            "armor": "Abrigo de copito de nieve + Sombrero",
            "weapons": "Báculo de copito/pajaro, Látigo de cuero",
            "accessories": "Botas de Hermes, Garra bestial (al explorar jungla), Nube en botella",
        },
    },
    "pre_skeletron": {
        "melee": {
            "armor": "Sombría (Corrupción) o Carmesí",
            "weapons": "Espada de hierba, Amazonia, Azote/Carnicera",
            "accessories": "Botas espectro, Escudo de Cthulhu, Bufanda de gusano / Cerebro de confusión",
        },
        "ranger": {
            "armor": "Fósil (o Sombría/Carmesí)",
            "weapons": "Minishark, Boomstick, Arco de demonita/tendón + Flechas de bufón",
            "accessories": "Botas espectro, Escudo de Cthulhu, Bufanda/Cerebro",
        },
        "mage": {
            "armor": "Jungla (o Meteorito con Pistola espacial)",
            "weapons": "Pistola espacial, Rama vil / Vara carmesí, Esfera demoníaca",
            "accessories": "Esposas mágicas / Flor de maná, Botas espectro, Escudo de Cthulhu",
        },
        "summoner": {
            "armor": "Abeja (tras Abeja Reina) o Copito",
            "weapons": "Báculo de avispa / diablillo, Látigo espina-púrpura (Snapthorn)",
            "accessories": "Garra bestial, Botas espectro, Escudo de Cthulhu, Bufanda/Cerebro",
        },
    },
    "pre_wof": {
        "melee": {
            "armor": "Fundida (Piedra infernal)",
            "weapons": "Filo de la noche, Cascada, Sol y Luna / Furia solar",
            "accessories": "Botas de relámpago/terrachispa, Escudo de obsidiana, Garra bestial",
        },
        "ranger": {
            "armor": "Necro (Huesos + Telaraña)",
            "weapons": "Arco de abejas, Cañón de estrellas, Pistola Fénix, Abegranadas",
            "accessories": "Botas de terrachispa, Escudo de obsidiana, Escudo de Cthulhu",
        },
        "mage": {
            "armor": "Jungla (o Meteorito)",
            "weapons": "Guadaña demoníaca, Bala de agua, Flor de fuego, Abejagun",
            "accessories": "Flor de maná, Esposas celestiales, Botas de terrachispa, Escudo de obsidiana",
        },
        "summoner": {
            "armor": "Obsidiana (látigos) o Abeja (súbditos)",
            "weapons": "Columna vertebral (Spinal Tap), Báculo de diablillo, Balista",
            "accessories": "Garra bestial, Collar pigmeo, Botas de terrachispa, Escudo de Cthulhu",
        },
    },
    "early_hm": {
        "melee": {
            "armor": "Adamantita / Titanio (o Frost)",
            "weapons": "Daga voladora sombría, Amarok, Cadenas de guillotina / Fetid Baghnakhs",
            "accessories": "Alas, Botas de terrachispa, Escudo de cruz ansata/obsidiana, Guante de poder",
        },
        "ranger": {
            "armor": "Titanio / Adamantita / Frost",
            "weapons": "Arco tormenta de Dédalo (+ Flechas sagradas), Pistola de dardos, Ónix",
            "accessories": "Alas, Aljaba mágica, Botas de terrachispa, Emblema de tirador",
        },
        "mage": {
            "armor": "Titanio / Adamantita (o Prohibida)",
            "weapons": "Ducha dorada (Icor) / Cursed Flames, Espíritu del cielo, Meteorito báculo",
            "accessories": "Alas, Capa de maná, Esposas celestiales, Emblema de hechicero",
        },
        "summoner": {
            "armor": "Araña",
            "weapons": "Báculo de araña / espada sangrienta (Sanguine Staff), Petardo / Cool Whip",
            "accessories": "Alas, Guantelete berserker, Emblema de invocador, Collar pigmeo",
        },
    },
    "post_mechs": {
        "melee": {
            "armor": "Sagrada o Clorofita / Tortuga",
            "weapons": "Filo de la noche verdadero, Excalibur verdadera, Partisana de clorofita, Yelets",
            "accessories": "Alas de mariposa/mothron, Escudo de ankh, Guante mecánico, Botas terrachispa",
        },
        "ranger": {
            "armor": "Sagrada o Clorofita",
            "weapons": "Megatiburón (+ Balas de cristal/icor), Lanzallamas, Arco de clorofita",
            "accessories": "Alas, Aljaba acechadora, Mira de francotirador (o emblema), Escudo de ankh",
        },
        "mage": {
            "armor": "Sagrada o Clorofita",
            "weapons": "Arpa mágica, Vara arcoíris, Ducha dorada, Tomo de cráneos",
            "accessories": "Alas, Capa de maná, Esposas celestiales, Emblema de destructor",
        },
        "summoner": {
            "armor": "Sagrada (o Araña)",
            "weapons": "Báculo óptico / Sanguine / Espada Blade Staff, Durendal",
            "accessories": "Alas, Guantelete berserker, Emblema de invocador, Botas terrachispa",
        },
    },
    "post_plantera": {
        "melee": {
            "armor": "Tortuga (o Escarabajo tras Golem)",
            "weapons": "Espada Terra, Cuchillos vampiro (Carmesí) / Azote del corruptor, Semillera",
            "accessories": "Alas de Duke/Mothron, Guante de fuego, Escudo de ankh, Caparazón celestial",
        },
        "ranger": {
            "armor": "Shroomita (champiñón brillante + clorofita)",
            "weapons": "Rifle de francotirador, Eventide, Tsunami (Duke), Lanzacohetes",
            "accessories": "Alas, Mira de francotirador, Aljaba acechadora, Equipo de maestro ninja",
        },
        "mage": {
            "armor": "Espectral (capucha para curar o máscara para daño)",
            "weapons": "Tifón de cuchillas (Duke), Pistola de burbujas, Vara de imán, Pino navideño",
            "accessories": "Alas, Capa de maná, Emblema celestial, Equipo de maestro ninja",
        },
        "summoner": {
            "armor": "Tiki o Espeluznante (Luna Calabaza)",
            "weapons": "Terraprisma (Emperatriz día) / Esfera Xeno / Cuervo, Estrella de la mañana / Cosechadora oscura",
            "accessories": "Alas, Pergamino de papiro, Escarabajo de Hércules, Guantelete berserker",
        },
    },
    "post_golem": {
        "melee": {
            "armor": "Escarabajo (coraza para daño / cota para tanque)",
            "weapons": "Erupción solar, Daybreak, Espada Terra, Onda de flujo",
            "accessories": "Tabla de insignias (Soaring Insignia), Caparazón celestial, Guante de fuego, Equipo ninja",
        },
        "ranger": {
            "armor": "Shroomita",
            "weapons": "Vortex Beater (+ Balas de clorofita), Phantasm, Tsunami",
            "accessories": "Tabla de insignias, Mira de francotirador, Escudo congelado / Ankh, Caparazón celestial",
        },
        "mage": {
            "armor": "Espectral",
            "weapons": "Blaze nebulosa, Arcano nebuloso, Tifón de cuchillas",
            "accessories": "Tabla de insignias, Flor arcana / Capa de maná, Caparazón celestial, Equipo ninja",
        },
        "summoner": {
            "armor": "Espeluznante / Tiki",
            "weapons": "Dragón de polvo estelar, Terraprisma, Kaleidoscope",
            "accessories": "Tabla de insignias, Pergamino de papiro, Escarabajo de Hércules, Guantelete berserker",
        },
    },
    "endgame": {
        "melee": {
            "armor": "Llamarada solar",
            "weapons": "Cénit (Zenith), Meowmere, Furia estelar",
            "accessories": "Caparazón celestial, Guante de fuego, Escudo de ankh, Tabla de insignias, Botas terrachispa",
        },
        "ranger": {
            "armor": "Vórtice",
            "weapons": "S.D.M.G. (+ Balas de luminita), Phantasm, Celebración Mk2",
            "accessories": "Mira de francotirador, Aljaba de reconocimiento, Caparazón celestial, Tabla de insignias",
        },
        "mage": {
            "armor": "Nebulosa",
            "weapons": "Último prisma (Last Prism), Destello lunar",
            "accessories": "Capa de maná, Flor arcana, Emblema celestial, Caparazón celestial, Tabla de insignias",
        },
        "summoner": {
            "armor": "Polvo estelar",
            "weapons": "Terraprisma + Dragón de polvo estelar + Kaleidoscope",
            "accessories": "Pergamino de papiro, Escarabajo de Hércules, Emblema de invocador, Guantelete berserker",
        },
    },
}


# --- Pylons & NPC Happiness ---
PYLON_RULES_TEXT = (
    "**Reglas universales para que vendan y funcionen los Pilones:**\n"
    "• Mínimo **2 NPCs** felices viviendo a ≤25 bloques uno del otro.\n"
    "• Máximo **3 NPCs** por pueblo (más vecinos = se quejan y suben precios).\n"
    "• Separar cada pueblo por al menos **120 bloques** de los demás.\n"
    "• Sin Corrupción ni Carmesí cerca (ni siquiera en el subsuelo inmediato)."
)

PYLON_GUIDES: dict[str, dict] = {
    "bosque": {
        "title": "🌲 Pilón del bosque",
        "biome_es": "Bosque (superficie)",
        "best_combo": "**Mercader + Guía + Zoóloga** *(o Golfista)*",
        "alt_combo": "Guía + Zoóloga (superficie tranquila)",
        "discounts": "Mercader y Zoóloga venden el pilón casi siempre en esta combinación.",
        "rescuable_npcs": [],
        "tips": "Ideal para tu base principal en el spawn.",
    },
    "nieve": {
        "title": "❄️ Pilón de la nieve",
        "biome_es": "Tundra / Nieve",
        "best_combo": "**Mecánica + Duende Chapucero** *(si prefieres reforjas baratas en nieve)* o **Cyborg + Steampunker**",
        "alt_combo": "Mecánica + Papá Noel / Recaudador",
        "discounts": "¡La **Mecánica** ama la nieve y ama al **Duende Chapucero** = precios bajísimos!",
        "rescuable_npcs": ["Mecánica", "Duende Chapucero", "Recaudador"],
        "tips": "Si pones al Duende en Cavernas y a la Mecánica arriba en Nieve (o juntos en Cavernas), el Duende consigue aún mejores precios.",
    },
    "desierto": {
        "title": "🏜️ Pilón del desierto",
        "biome_es": "Desierto",
        "best_combo": "**Mercader de armas + Enfermera** *(+ Steampunker en Hardmode)*",
        "alt_combo": "Tintes + Pintor (o Steampunker + Cyborg)",
        "discounts": "La Enfermera y el Mercader de armas se quieren y te dan curaciones y balas baratísimas.",
        "rescuable_npcs": [],
        "tips": "Cuidado con las tormentas de arena y gusanos; eleva un poco las casas.",
    },
    "jungla": {
        "title": "🌴 Pilón de la jungla",
        "biome_es": "Jungla",
        "best_combo": "**Dríada + Médico brujo** *(+ Pintor)*",
        "alt_combo": "Pintor + Dríada",
        "discounts": "El **Pintor** ama la Jungla y a la Dríada; perfecto para comprar semillas y tintes.",
        "rescuable_npcs": [],
        "tips": "Muy útil en Hardmode para volver rápido a farmear Clorofita y Plantera.",
    },
    "oceano": {
        "title": "🌊 Pilón del océano",
        "biome_es": "Océano / Playa",
        "best_combo": "**Estilista + Pescador** *(o Pirata + Pescador)*",
        "alt_combo": "Mercader + Pescador (si el Pirata no ha llegado)",
        "discounts": "La **Estilista** ama el Océano y es feliz con el Pescador.",
        "rescuable_npcs": ["Estilista", "Pescador"],
        "tips": "Imprescindible para ir en 1 clic al Océano por las misiones del Pescador y Duque Fishron.",
    },
    "cavernas": {
        "title": "⛏️ Pilón de las cavernas",
        "biome_es": "Subsuelo / Cavernas",
        "best_combo": "**Duende Chapucero + Mecánica** *(+ Demoledor o Tabernero)*",
        "alt_combo": "Demoledor + Tabernero (Pre-Mecánica)",
        "discounts": "¡El combo **Duende + Mecánica en Cavernas** da las **reforjas más baratas del juego**!",
        "rescuable_npcs": ["Duende Chapucero", "Mecánica", "Tabernero"],
        "tips": "Pon a los dos juntos (sin más de 1 vecino extra) para ahorrar platino al reforjar.",
    },
    "bendicion": {
        "title": "🦄 Pilón de la bendición",
        "biome_es": "Bendición (Hardmode)",
        "best_combo": "**Mago + Chica fiestera** *(+ Enfermera)*",
        "alt_combo": "Mago + Zoóloga / Pintor",
        "discounts": "El **Mago** ama la Bendición y tolera muy bien a la Chica fiestera.",
        "rescuable_npcs": ["Mago"],
        "tips": "Solo disponible en Hardmode; úsalo para llegar rápido a la Reina Slime y Emperatriz de la Luz.",
    },
    "champinon": {
        "title": "🍄 Pilón de champiñones",
        "biome_es": "Bioma de champiñones brillantes",
        "best_combo": "**Trufa + Guía** *(o Trufa + Dríada)*",
        "alt_combo": "Trufa + Médico brujo",
        "discounts": "El Trufa solo vive en champiñón de superficie; el Guía lo hace feliz para vender el pilón.",
        "rescuable_npcs": [],
        "tips": "Arma una isla elevada con bloques de lodo + semillas de champiñón brillante en Hardmode.",
    },
}


# --- Potion guides (ONLY verified IDs from wiki_index.json) ---
# Ingredient format: (id_or_list_of_alt_ids, qty)
POTION_GUIDES: dict[str, list[dict]] = {
    "combate": [
        {"id": 292, "name": "Poción de piel de hierro", "effect": "+8 defensa (8m)", "ings": [(126, 1), (313, 1), ([11, 700], 1)]},
        {"id": 289, "name": "Poción de regeneración", "effect": "+2 vida/s (8m)", "ings": [(126, 1), (313, 1), (5, 1)]},
        {"id": 290, "name": "Poción de rapidez", "effect": "+25% velocidad (8m)", "ings": [(126, 1), (315, 1), (276, 1)]},
        {"id": 2346, "name": "Poción de resistencia", "effect": "-10% daño recibido (4m)", "ings": [(126, 1), (2303, 1), (315, 1)]},
        {"id": 2349, "name": "Poción de ira", "effect": "+10% daño (4m)", "ings": [(126, 1), (2318, 1), (316, 1)]},
        {"id": 2347, "name": "Poción de furia", "effect": "+10% crítico (4m)", "ings": [(126, 1), (2319, 1), (316, 1)]},
        {"id": 2345, "name": "Poción de fuerza vital", "effect": "+20% vida máx (8m)", "ings": [(126, 1), (2310, 1), (314, 1), (2358, 1), (317, 1)]},
        {"id": 2323, "name": "Poción alcanzacorazón", "effect": "Atrae corazones (8m)", "ings": [(126, 1), (2305, 1), (313, 1)]},
        {"id": 301, "name": "Poción de espinas", "effect": "Devuelve daño cuerpo a cuerpo (8m)", "ings": [(126, 1), (316, 1), (276, 1)]},
        {"id": 2328, "name": "Poción de invocación", "effect": "+1 súbdito (8m)", "ings": [(126, 1), (2311, 1), (314, 1)]},
        {"id": 294, "name": "Poción de poder mágico", "effect": "+20% daño mágico (4m)", "ings": [(126, 1), (314, 1), (316, 1), (75, 1)]},
        {"id": 293, "name": "Poción de regeneración de maná", "effect": "Recupera maná rápido (8m)", "ings": [(126, 1), (314, 1), (313, 1), (75, 1)]},
        {"id": 303, "name": "Poción de arquero", "effect": "+10% daño y +20% vel. flechas (8m)", "ings": [(126, 1), (313, 1), (38, 1)]},
        {"id": 2344, "name": "Poción de reserva de munición", "effect": "20% no gastar munición (7m)", "ings": [(126, 1), (2313, 1), (314, 1)]},
        {"id": 2348, "name": "Poción del infierno", "effect": "Anillo de fuego (4m)", "ings": [(126, 1), (2312, 1), (2315, 2), (318, 1)]},
    ],
    "exploracion": [
        {"id": 288, "name": "Poción de piel obsidiana", "effect": "Inmune a lava/fuego (6m)", "ings": [(126, 1), (318, 1), (317, 1), (173, 1)]},
        {"id": 296, "name": "Poción de espeleólogo", "effect": "Resalta minerales y tesoros (5m)", "ings": [(126, 1), (315, 1), (314, 1), ([13, 702], 1)]},
        {"id": 2329, "name": "Poción de sentido del peligro", "effect": "Revela trampas y cables (10m)", "ings": [(126, 1), (2358, 1), (150, 10)]},
        {"id": 304, "name": "Poción de cazador", "effect": "Resalta enemigos y NPCs (8m)", "ings": [(126, 1), (313, 1), (315, 1), (319, 1)]},
        {"id": 299, "name": "Poción de noctámbulo", "effect": "Visión nocturna (10m)", "ings": [(126, 1), (313, 1), (315, 1)]},
        {"id": 291, "name": "Poción de agallas", "effect": "Respirar bajo el agua (4m)", "ings": [(126, 1), (317, 1), (275, 1)]},
        {"id": 2322, "name": "Poción de minería", "effect": "+25% velocidad de pico (10m)", "ings": [(126, 1), (323, 1), (315, 1)]},
        {"id": 295, "name": "Poción de caída de pluma", "effect": "Caída lenta controlada (10m)", "ings": [(126, 1), (313, 1), (315, 1), (320, 1)]},
        {"id": 2350, "name": "Poción de recuperación", "effect": "Vuelve instantáneo al spawn", "ings": [(126, 1), (2309, 1), (313, 1)]},
    ],
}


def compute_potion_craftability(
    potion_entry: dict,
    base_totals: dict[int, int],
    name_fn: Optional[Callable[[int], str]] = None,
) -> tuple[int, int, list[str]]:
    """Returns (in_base_count, craftable_now_count, missing_labels)."""
    in_base = int(base_totals.get(int(potion_entry["id"]), 0))
    craftable: Optional[int] = None
    missing: list[str] = []

    def _lbl(iid: int) -> str:
        if name_fn is not None:
            return name_fn(iid)
        return INGREDIENT_LABELS.get(iid, f"#{iid}")

    for req_id, qty in potion_entry.get("ings", []):
        qty_i = max(1, int(qty))
        if isinstance(req_id, (list, tuple)):
            have = sum(int(base_totals.get(int(alt), 0)) for alt in req_id)
            lbl = " o ".join(_lbl(int(alt)) for alt in req_id)
        else:
            have = int(base_totals.get(int(req_id), 0))
            lbl = _lbl(int(req_id))
        possible = have // qty_i
        craftable = possible if craftable is None else min(craftable, possible)
        if have < qty_i:
            missing.append(f"{lbl} ({have}/{qty_i})")

    return in_base, int(craftable or 0), missing


# --- 17 Auto & Interactive Discord Roles ---
AUTO_ROLES_CATALOG: list[dict] = [
    # 8 Competitive Crowns (single winner, auto-transferred with announcement)
    {
        "key": "most_deaths",
        "name": "💀 Imán de Tumbas",
        "color": 0x992D22,
        "category": "crown",
        "hoist": False,
        "desc": "Jugador con más muertes totales en el mundo.",
    },
    {
        "key": "least_deaths",
        "name": "🛡️ Intocable",
        "color": 0x2ECC71,
        "category": "crown",
        "hoist": False,
        "desc": "Jugador con menos muertes (mín. 15 min jugados).",
    },
    {
        "key": "best_streak",
        "name": "🔥 Racha Legendaria",
        "color": 0xE67E22,
        "category": "crown",
        "hoist": False,
        "desc": "Mayor racha histórica sin morir (mín. 10 min).",
    },
    {
        "key": "most_playtime",
        "name": "⏳ Viciado del Server",
        "color": 0x3498DB,
        "category": "crown",
        "hoist": False,
        "desc": "Jugador con más horas acumuladas (mín. 15 min).",
    },
    {
        "key": "weekly_deaths",
        "name": "🪦 Víctima de la Semana",
        "color": 0xE74C3C,
        "category": "crown",
        "hoist": False,
        "desc": "Quien lleva más muertes en la semana actual.",
    },
    {
        "key": "fastest_death",
        "name": "⚡ Muerte Express",
        "color": 0xF1C40F,
        "category": "crown",
        "hoist": False,
        "desc": "Récord de la muerte más rápida tras entrar al mundo.",
    },
    {
        "key": "boss_slayer",
        "name": "⚔️ Matabosses",
        "color": 0x9B59B6,
        "category": "crown",
        "hoist": False,
        "desc": "Quien ha estado en más derrotas de jefes en vivo.",
    },
    {
        "key": "task_mvp",
        "name": "🏗️ Arquitecto de la Base",
        "color": 0x1ABC9C,
        "category": "crown",
        "hoist": False,
        "desc": "Quien más tareas completó en `/tareas`.",
    },
    # 1 Live Status Role (hoisted!)
    {
        "key": "playing_now",
        "name": "🎮 Jugando Terraria",
        "color": 0x57F287,
        "category": "live",
        "hoist": True,
        "desc": "Se asigna automáticamente mientras estás dentro del servidor.",
    },
    # 4 Interactive Class Roles (mutually exclusive via /clase)
    {
        "key": "class_melee",
        "name": "⚔️ Guerrero",
        "color": 0xE74C3C,
        "category": "class",
        "hoist": False,
        "desc": "Elegido en `/clase` (cuerpo a cuerpo).",
    },
    {
        "key": "class_ranger",
        "name": "🏹 Tirador",
        "color": 0x2ECC71,
        "category": "class",
        "hoist": False,
        "desc": "Elegido en `/clase` (arcos y armas de fuego).",
    },
    {
        "key": "class_mage",
        "name": "🔮 Mago",
        "color": 0x9B59B6,
        "category": "class",
        "hoist": False,
        "desc": "Elegido en `/clase` (magia y maná).",
    },
    {
        "key": "class_summoner",
        "name": "👻 Invocador",
        "color": 0x3498DB,
        "category": "class",
        "hoist": False,
        "desc": "Elegido en `/clase` (súbditos y látigos).",
    },
    # 4 Permanent Milestone Roles
    {
        "key": "veteran_10h",
        "name": "⭐ Veterano de Terraria",
        "color": 0xF39C12,
        "category": "milestone",
        "hoist": False,
        "desc": "Alcanzar 10+ horas jugadas en el servidor.",
    },
    {
        "key": "survivor_1h",
        "name": "💎 Sobreviviente Maestro",
        "color": 0x00BCD4,
        "category": "milestone",
        "hoist": False,
        "desc": "Aguantar 1+ hora seguida sin morir en Modo Maestro.",
    },
    {
        "key": "master_slayer",
        "name": "🌙 Maestro de Terraria",
        "color": 0xF1C40F,
        "category": "milestone",
        "hoist": False,
        "desc": "Derrotar a Moon Lord en este mundo.",
    },
    {
        "key": "craft_master",
        "name": "🧪 Maestro Artesano",
        "color": 0x1ABC9C,
        "category": "milestone",
        "hoist": False,
        "desc": "Tener 10+ piezas marcadas en tu `/crafteo`.",
    },
    # v9: 4 New Competitive Crowns
    {
        "key": "first_blood",
        "name": "🩸 Primera Sangre",
        "color": 0xDC143C,
        "category": "crown",
        "hoist": False,
        "desc": "Primero en morir durante la sesión actual.",
    },
    {
        "key": "night_owl",
        "name": "🌙 Búho Nocturno",
        "color": 0x4B0082,
        "category": "crown",
        "hoist": False,
        "desc": "Más tiempo jugado de madrugada (12 AM–6 AM VET, mín. 15 min).",
    },
    {
        "key": "richest_bettor",
        "name": "💰 Magnate de la Base",
        "color": 0xF1C40F,
        "category": "crown",
        "hoist": False,
        "desc": "Más monedas virtuales acumuladas en `/apuesta` (mín. >1,000).",
    },
    {
        "key": "challenge_king",
        "name": "🎲 Rey de los Retos",
        "color": 0xE67E22,
        "category": "crown",
        "hoist": False,
        "desc": "Más puntos acumulados completando retos en `/reto`.",
    },
    # v9: 3 Fun Voted Roles (/votar-rol)
    {
        "key": "vote_lost",
        "name": "🧭 El que Siempre se Pierde",
        "color": 0x1ABC9C,
        "category": "voted",
        "hoist": False,
        "desc": "Elegido por votación del grupo en `/votar-rol`.",
    },
    {
        "key": "vote_traps",
        "name": "💣 Amante de las Trampas",
        "color": 0xE74C3C,
        "category": "voted",
        "hoist": False,
        "desc": "Elegido por votación del grupo en `/votar-rol`.",
    },
    {
        "key": "vote_nurse",
        "name": "🏥 Cliente VIP de la Enfermera",
        "color": 0xFF69B4,
        "category": "voted",
        "hoist": False,
        "desc": "Elegido por votación del grupo en `/votar-rol`.",
    },
]

ROLE_BY_KEY: dict[str, dict] = {r["key"]: r for r in AUTO_ROLES_CATALOG}
VOTED_ROLES: list[dict] = [r for r in AUTO_ROLES_CATALOG if r["category"] == "voted"]


# --- 6 Optional Alert Subscription Types ---
ALERT_TYPES: list[dict] = [
    {"key": "server_on", "emoji": "🟢", "label": "Servidor encendido", "desc": "Aviso cuando el server termina de levantar."},
    {"key": "boss", "emoji": "👁️", "label": "Despierta un jefe", "desc": "Ping cuando empieza un jefe en vivo."},
    {"key": "event", "emoji": "🌙", "label": "Eventos e invasiones", "desc": "Luna de Sangre, Eclipse Solar, Duendes, etc."},
    {"key": "merchant", "emoji": "🎩", "label": "Mercader Ambulante", "desc": "Ping apenas llega para no perder sus ítems."},
    {"key": "npc", "emoji": "🏠", "label": "Llega un NPC", "desc": "Cuando un nuevo NPC se muda al pueblo."},
    {"key": "role_change", "emoji": "👑", "label": "Cambio de corona", "desc": "Cuando alguien le quita un rol de ranking a otro."},
]


# --- Group & Personal Achievements ---
def evaluate_achievements(
    progress: dict,
    deaths: dict[str, int],
    playtime_seconds: dict[str, float],
    best_streak_seconds: dict[str, float],
    boss_kills_by_player: dict[str, int],
    tasks_completed: int = 0,
    player_name: Optional[str] = None,
    craft_owned_count: int = 0,
) -> tuple[list[tuple[str, str, str, bool, str]], list[tuple[str, str, str, bool, str]]]:
    """Evaluates (group_medals[7], personal_medals[10]).
    Each tuple: (emoji, titulo, descripcion, desbloqueado, progreso_txt).
    """
    bosses = progress.get("bosses") or {}
    events = progress.get("events") or {}
    npcs = progress.get("npcs") or {}
    defeated_cnt = sum(1 for v in bosses.values() if v)
    rescuable_cnt = sum(1 for v in npcs.values() if v)
    total_deaths = sum(deaths.values())
    total_hours = sum(playtime_seconds.values()) / 3600.0
    mechs_done = sum(1 for k in ("twins", "destroyer", "skeletron_prime") if bosses.get(k))

    group_medals: list[tuple[str, str, str, bool, str]] = [
        ("🩸", "Primera Sangre", "Derrotar al primer jefe del mundo", defeated_cnt >= 1, f"{min(defeated_cnt, 1)}/1"),
        ("🔥", "Señores del Infierno", "Activar Hardmode venciendo al Muro de Carne", bool(progress.get("hardmode") or bosses.get("wall_of_flesh")), "1/1" if (progress.get("hardmode") or bosses.get("wall_of_flesh")) else "0/1"),
        ("🤖", "Cazadores de Máquinas", "Vencer a los 3 jefes mecánicos", mechs_done >= 3, f"{mechs_done}/3"),
        ("🌿", "Terror de la Jungla", "Derrotar a Plantera y al Golem", bool(bosses.get("plantera") and bosses.get("golem")), f"{int(bool(bosses.get('plantera'))) + int(bool(bosses.get('golem')))}/2"),
        ("🌙", "Leyendas de Terraria", "Derrotar a Moon Lord en Modo Maestro", bool(bosses.get("moon_lord")), "1/1" if bosses.get("moon_lord") else "0/1"),
        ("🏠", "Pueblo Completo", "Rescatar a los 7 NPCs clave del mapa", rescuable_cnt >= 7, f"{rescuable_cnt}/7"),
        ("⚔️", "Bautizo de Fuego", "Sobrevivir a 10+ muertes grupales y 10h juntos", total_deaths >= 10 and total_hours >= 10.0, f"{total_deaths}m · {total_hours:.1f}h"),
    ]
    _ = events

    p_deaths = deaths.get(player_name, 0) if player_name else 0
    p_secs = playtime_seconds.get(player_name, 0.0) if player_name else 0.0
    p_hours = p_secs / 3600.0
    p_streak_m = (best_streak_seconds.get(player_name, 0.0) / 60.0) if player_name else 0.0
    p_bosses = boss_kills_by_player.get(player_name, 0) if player_name else 0

    personal_medals: list[tuple[str, str, str, bool, str]] = [
        ("👣", "Primeros Pasos", "Jugar al menos 30 minutos", p_secs >= 1800, f"{p_secs/60:.0f}/30 min"),
        ("⏱️", "Calentando Motores", "Alcanzar 2 horas jugadas", p_hours >= 2.0, f"{p_hours:.1f}/2h"),
        ("⭐", "Veterano", "Alcanzar 10 horas jugadas", p_hours >= 10.0, f"{p_hours:.1f}/10h"),
        ("🛡️", "Duro de Matar", "Racha de 30 min sin morir", p_streak_m >= 30.0, f"{p_streak_m:.0f}/30 min"),
        ("💎", "Sobreviviente Maestro", "Racha de 60 min sin morir", p_streak_m >= 60.0, f"{p_streak_m:.0f}/60 min"),
        ("💀", "Probando la Gravedad", "Morir al menos 1 vez en Maestro", p_deaths >= 1, f"{min(p_deaths, 1)}/1"),
        ("🪦", "Coleccionista de Lápidas", "Acumular 20 muertes", p_deaths >= 20, f"{p_deaths}/20"),
        ("⚔️", "Cazajefes", "Participar en 3 victorias contra jefes", p_bosses >= 3, f"{p_bosses}/3"),
        ("🏗️", "Constructor de Equipo", "Completar 3 tareas en `/tareas`", tasks_completed >= 3, f"{tasks_completed}/3"),
        ("🧪", "Maestro Artesano", "Marcar 10 piezas en `/crafteo`", craft_owned_count >= 10, f"{craft_owned_count}/10"),
    ]
    return group_medals, personal_medals


# ============================================================================
# v9 DATASETS: Shimmer, Challenges, Reforges, Fishing
# ============================================================================

SHIMMER_UPGRADES: list[dict] = [
    {"id": 5337, "name": "Cristal vital", "how": "Lanza un **Cristal de vida** al Fulgor", "effect": "+20% regeneración de vida permanente"},
    {"id": 5338, "name": "Fruta de la égida", "how": "Lanza una **Fruta de la vida** al Fulgor (Hardmode)", "effect": "+4 defensa permanente"},
    {"id": 5339, "name": "Cristal arcano", "how": "Lanza un **Cristal de maná** al Fulgor", "effect": "+Regeneración de maná permanente"},
    {"id": 5342, "name": "Ambrosia", "how": "Lanza cualquier **fruta** al Fulgor", "effect": "+5% vel. de minería y construcción permanente"},
    {"id": 5341, "name": "Gusano de goma", "how": "Lanza un **Gusano dorado** al Fulgor", "effect": "+3 poder de pesca permanente"},
    {"id": 5340, "name": "Perla galáctica", "how": "Lanza una **Perla rosa** al Fulgor", "effect": "+0.03 de suerte permanente"},
    {"id": 5326, "name": "Pan artesanal", "how": "Cómpralo al **Esqueleto mercader** (luna nueva/cuarto menguante)", "effect": "+4 bloques de alcance de estaciones de crafteo"},
    {"id": 5043, "name": "Favor del Dios Antorcha", "how": "Sobrevive al evento del **Dios Antorcha** (100 antorchas en cavernas)", "effect": "Convierte antorchas normales al bioma automáticamente"},
    {"id": 5343, "name": "Mochila de vendedor ambulante", "how": "Lanza un **Sombrero de buhonero** al Fulgor", "effect": "+1 ítem extra permanente del Mercader Ambulante (todo el mundo)"},
    {"id": 5336, "name": "Técnicas de combate avanzadas: volumen 2", "how": "Lanza un **Libro de hechizos** al Fulgor", "effect": "+Defensa y daño permanente para todos los NPCs del pueblo"},
]

SHIMMER_TRANSMUTATIONS_TEXT = (
    "**🔄 Cambios 1:1 para evitar farmear el doble:**\n"
    "• **Escudo de cruz ansata (Ankh):**\n"
    "  Vendaje ↔ Armadura pulida · Bezoar ↔ Venda con ojos\n"
    "  Reloj rápido ↔ Mapa tríptico · Megáfono ↔ Nazar\n"
    "  Vitaminas ↔ Espejo de bolsillo\n"
    "• **Accesorios del Pescador (Teléfono/Teleconcha):**\n"
    "  Guía de pesca → Radio meteorológica → Sextante (en ciclo)\n"
    "• **Accesorios de lava:**\n"
    "  Piedra de magma ↔ **Talismán de lava** *(¡ahorra horas de cuevas!)*\n"
    "• **Descrafteo gratis:** tira armas/accesorios crafteables para recuperar TODOS sus materiales y volver a fabricar buscando mejor reforja gratis.\n"
    "• **Mejoras Post-Moon Lord:**\n"
    "  Varita de la discordia → **Varita de la armonía** (sin enfriamiento)\n"
    "  Clentaminator → **Terraformador** (más alcance y ahorra solución)\n"
    "  Cubo de agua sin fondo → **Cubo de fulgor sin fondo**"
)

SHIMMER_LOCATION_TEXT = (
    "**📍 Dónde encontrar el bioma Éter (Fulgor):**\n"
    "• Siempre se genera en el **mismo lado del mundo que la Jungla**, entre el **Océano** y el borde interior de las **Cavernas**.\n"
    "• Cava un pozo vertical debajo de la arena/playa de ese lado o cerca de donde empieza el bosque pegado al mar.\n"
    "• Si te caes dentro del líquido brillante, entrarás en fase y atravesarás bloques hacia abajo (usa poción de recuperación o lleva ganchos/cuerdas).\n"
    "• **Tip de equipo:** lleva el **Cubo de agua sin fondo** tras Moon Lord o usa teletransportadores hacia un Pilón cercano."
)

# --- Challenge Roulette (24 challenges for Master Mode) ---
CHALLENGE_POOL: list[dict] = [
    {"text": "Derrotar un jefe **sin usar pociones de buff** (solo curación).", "stage": "any", "points": 2},
    {"text": "Pelear el próximo jefe **solo con yoyos**.", "stage": "any", "points": 2},
    {"text": "Sobrevivir una **Luna de Sangre** completa con **0 muertes** del grupo.", "stage": "any", "points": 2},
    {"text": "Construir una **casa temática** para 2 NPCs en el bioma de nieve.", "stage": "any", "points": 1},
    {"text": "Hacer una **arena nueva de 3 pisos** con fogatas y linternas de corazón.", "stage": "any", "points": 1},
    {"text": "Pescar **5 cajas** (de cualquier bioma) en una sola sesión.", "stage": "any", "points": 1},
    {"text": "Conseguir una **montura o mascota rara** y presumirla en la base.", "stage": "any", "points": 1},
    {"text": "Reorganizar y **renombrar al menos 4 cofres** de la base.", "stage": "any", "points": 1},
    {"text": "Vencer un jefe usando **armaduras de un nivel inferior**.", "stage": "any", "points": 3},
    {"text": "Completar **3 misiones seguidas** del Pescador en el mundo.", "stage": "any", "points": 1},
    {"text": "Conseguir y colocar **2 Pilones distintos** conectados.", "stage": "pre", "points": 2},
    {"text": "Matar al **Ojo de Cthulhu** usando solo **armas arrojadizas o arcos de madera/oro**.", "stage": "pre", "points": 2},
    {"text": "Construir el **Hellevator** (túnel recto al Infierno) con cuerda o plataforma.", "stage": "pre", "points": 1},
    {"text": "Desbloquear el **Favor del Dios Antorcha** en el subsuelo.", "stage": "pre", "points": 2},
    {"text": "Vencer a **Abeja Reina** sin que nadie salga del bioma de la Jungla.", "stage": "pre", "points": 2},
    {"text": "Derrotar a **Skeletron** con **0 muertes** en Modo Maestro.", "stage": "pre", "points": 3},
    {"text": "Derrotar a **2 jefes distintos en la misma noche** de Terraria.", "stage": "any", "points": 3},
    {"text": "Vencer al **Muro de Carne** sin usar Abegranadas ni Cañón de estrellas.", "stage": "pre", "points": 3},
    {"text": "Derrotar un **jefe mecánico** usando solo armas de **una clase distinta** a la tuya.", "stage": "hm", "points": 2},
    {"text": "Vencer a **2 jefes mecánicos** la misma noche.", "stage": "hm", "points": 3},
    {"text": "Excavar una **cámara limpia de 100×80** para pelear contra Plantera.", "stage": "hm", "points": 2},
    {"text": "Derrotar a **Duque Fishron** antes que a Golem.", "stage": "hm", "points": 3},
    {"text": "Sobrevivir un **Eclipse Solar** completo sin morir.", "stage": "hm", "points": 2},
    {"text": "Intentar vencer a la **Emperatriz de la Luz** (si es de día: ¡gloria eterna!).", "stage": "hm", "points": 3},
]

# --- Reforge Guides (7 sections) ---
REFORGE_GUIDES: dict[str, dict] = {
    "melee": {
        "title": "⚔️ Reforjas de Guerrero",
        "body": (
            "• **Espadas, Lanzas y Manguales:** **`Legendario`** *(+15% daño, +10% velocidad, +5% crítico, +10% tamaño, +15% empuje)*.\n"
            "• **Yoyos, Bumeranes y Armas sin empuje:** **`Piadoso`** *(+15% daño, +5% crítico, +15% empuje)* o **`Demoníaco`** *(+15% daño, +5% crítico)*.\n"
            "• **Consejo Modo Maestro:** si el arma no tiene mucho alcance, `Legendario` ayuda más por el +10% de tamaño."
        ),
    },
    "ranger": {
        "title": "🏹 Reforjas de Tirador",
        "body": (
            "• **Arcos, Pistolas y Rifles:** **`Irreal`** *(+15% daño, +10% velocidad, +5% crítico, +10% vel. proyectil, +15% empuje)*.\n"
            "• **Minishark / Megatiburón (sin empuje):** **`Demoníaco`** *(+15% daño, +5% crítico)* o **`Mortal`** *(+10% daño, +10% vel, +4% crítico)*.\n"
            "• **Consejo:** en armas rápidas como Megatiburón, **`Rápido`** también funciona muy bien si andas corto de platino."
        ),
    },
    "mage": {
        "title": "🔮 Reforjas de Mago",
        "body": (
            "• **Casi todas las armas mágicas:** **`Mítico`** *(+15% daño, +10% velocidad, +5% crítico, -10% costo de maná, +15% empuje)*.\n"
            "• **Armas sin empuje (ej. Último Prisma / Láser):** **`Demoníaco`** o **`Piadoso`**.\n"
            "• **Alternativa barata:** **`Maestro`** *(+15% daño, +5% crítico, -10% maná)*."
        ),
    },
    "summoner": {
        "title": "👻 Reforjas de Invocador",
        "body": (
            "• **Báculos de súbditos y centinelas:** **`Despiadado`** *(+18% daño, +10% empuje)* — ¡los súbditos **no hacen críticos**, así que puro daño gana!\n"
            "• **Látigos:** **`Legendario`** *(+15% daño, +10% velocidad, +10% tamaño = más alcance de látigo)*.\n"
            "• **Alternativa para súbditos:** **`Mítico`** solo si necesitas ahorrar maná al invocar."
        ),
    },
    "accesorios": {
        "title": "💍 Reforjas de Accesorios (Modo Maestro)",
        "body": (
            "• **`Protector` (+4 defensa):** brutal al inicio y Pre-Hardmode (con 6 accesorios son **+24 defensa** = mucho menos daño por golpe).\n"
            "• **`Amenazante` (+4% daño):** el estándar para jefes duros de Hardmode y para **Invocador** (súbditos no critean).\n"
            "• **`Afortunado` (+4% crítico):** excelente combinado con *Amenazante* para Tirador/Mago/Guerrero.\n"
            "• **`Rápido` (+4% velocidad):** útil para correr del Muro de Carne, Emperatriz o Duque Fishron.\n"
            "• **Recomendación:** Pre-HM usa todo *Protector*; en Hardmode mezcla *Amenazante* / *Protector* según qué tanto mueras."
        ),
    },
    "herramientas": {
        "title": "⛏️ Reforjas de Herramientas",
        "body": (
            "• **Picos, Hachas y Martillos:** **`Ligero`** *(+15% velocidad de uso — el poder de pico no cambia, solo la rapidez)*.\n"
            "• **Alternativa:** **`Ágil`** *(+10% velocidad)* si no quieres gastar mucho platino."
        ),
    },
    "ahorro": {
        "title": "💰 Cómo ahorrar platino al reforjar",
        "body": (
            "1. **Duende + Mecánica en Cavernas:** deja al Duende Chapucero viviendo solo junto a la Mecánica en el subsuelo (máx. 1 vecino extra) para el mayor descuento de felicidad.\n"
            "2. **Descrafteo gratis en Fulgor:** para ítems crafteables (como *Filo de la noche* o *Botas de terrachispa*), tíralos al **Fulgor** y vuelve a fabricarlos hasta que salga buena reforja **¡sin gastar ni 1 moneda!**\n"
            "3. **Tarjeta de descuento (Hardmode):** la sueltan los Piratas; baja 20% adicional todas las tiendas y reforjas."
        ),
    },
}

# --- Fishing Guides & Key Potion Fish ---
FISHING_POTION_FISH: list[dict] = [
    {"id": 2303, "name": "Pez de cueva blindado", "biome": "Subsuelo / Cavernas (cualquiera)", "potion": "Poción de resistencia (-10% daño)"},
    {"id": 2318, "name": "Ebonkoi", "biome": "Corrupción (cualquier capa)", "potion": "Poción de ira (+10% daño)"},
    {"id": 2319, "name": "Hemopiraña", "biome": "Carmesí (cualquier capa)", "potion": "Poción de furia (+10% crítico)"},
    {"id": 2310, "name": "Prismita", "biome": "Bendición (Hardmode)", "potion": "Poción de fuerza vital (+20% vida máx)"},
    {"id": 2305, "name": "Pez tigre carmesí", "biome": "Carmesí (cualquier capa)", "potion": "Poción alcanzacorazón"},
    {"id": 2306, "name": "Mendo congelado", "biome": "Tundra / Nieve", "potion": "Poción de calor"},
    {"id": 2311, "name": "Pez manteca multicolor", "biome": "Jungla subterránea", "potion": "Poción de invocación (+1 súbdito)"},
    {"id": 2313, "name": "Bacalao doble", "biome": "Jungla (superficie)", "potion": "Poción de reserva de munición"},
    {"id": 2309, "name": "Pez espectacular", "biome": "Subsuelo / Cavernas", "potion": "Poción de recuperación"},
    {"id": 2312, "name": "Koi aletafina", "biome": "Infierno (en **LAVA**)", "potion": "Poción del infierno"},
    {"id": 2315, "name": "Pez de obsidiana", "biome": "Infierno (en **LAVA**)", "potion": "Poción del infierno / piel obsidiana"},
    {"id": 2314, "name": "Aleta de miel", "biome": "Colmenas (en **MIEL**)", "potion": "Curación +120 vida (consumible)"},
]

FISHING_GUIDES: dict[str, dict] = {
    "cajas": {
        "title": "🎁 Cajas de Pesca (Pre-HM y Hardmode)",
        "body": (
            "• **Cajas de Madera / Hierro / Oro** → en Hardmode salen como **Perla / Mitrilo / Titanio** (dan lingotes de Hardmode **sin romper altares**).\n"
            "• **Cajas de Bioma:**\n"
            "  - *Bosque / Océano:* Botas caminante acuático, objetos de playa.\n"
            "  - *Nieve:* **Patines de hielo**, objetos de tundra.\n"
            "  - *Jungla:* **Tobillera del viento**, esporas y botas de jungla.\n"
            "  - *Mazmorra (tras Skeletron):* Escudo de cobalto y llaves/cofres.\n"
            "  - *Infierno (lava):* **Talismán de lava** y **Rosa de obsidiana** *(clave para Terrachispa)*.\n"
            "• **Tip:** ¿guardar tus cajas Pre-HM? No — desde 1.4 ya no cambian al entrar a Hardmode; ábrelas cuando necesites loot."
        ),
    },
    "reglas": {
        "title": "📏 Reglas de Estanques, Horarios y Cebos",
        "body": (
            "• **Tamaño mínimo sin penalización:**\n"
            "  - **Agua:** ≥ **300 bloques** de líquido libre (ej. 15×20).\n"
            "  - **Lava:** ≥ **200 bloques** (usa cebo del Infierno o caña Hotline).\n"
            "  - **Miel:** ≥ **50 bloques**.\n"
            "• **Mejores horas para pescar (+30% poder):** **4:30 AM – 6:00 AM** y **6:00 PM – 7:30 PM**.\n"
            "• **Lluvia (+20%)** y **Luna llena (+10%)** multiplican tu suerte.\n"
            "• **Cebos recomendados:** Cebo de aprendiz (15%) → Cebo de viajero (30%) → **Rondador encantado (35%)** *(gusano + estrella fugaz)* → **Cebo de maestro (50%)**."
        ),
    },
}

