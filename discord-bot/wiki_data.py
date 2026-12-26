"""Static Spanish wiki data and hard crafting recipe trees for Terraria."""

from __future__ import annotations

# Key Terraria item IDs -> Spanish display names (covers ores, bars, potions,
# rare loot, boss summons, Terraspark, Ankh Shield, Zenith, etc.)
ITEM_NAMES: dict[int, str] = {
    # Ores & Bars
    11: "Lingote de hierro", 12: "Mineral de cobre", 13: "Mineral de oro",
    14: "Mineral de plata", 19: "Lingote de oro", 20: "Lingote de cobre",
    21: "Lingote de plata", 22: "Mineral de hierro", 56: "Mineral de demonita",
    57: "Lingote de demonita", 116: "Lingote de piedra infernal",
    117: "Lingote de meteorito", 173: "Obsidiana", 174: "Piedra infernal",
    175: "Lingote de estaño", 176: "Mineral de estaño", 177: "Mineral de plomo",
    178: "Mineral de tungsteno", 179: "Mineral de platino",
    364: "Mineral de cobalto", 365: "Mineral de mitrilo", 366: "Mineral de adamantita",
    381: "Lingote de cobalto", 382: "Lingote de mitrilo", 391: "Lingote de adamantita",
    699: "Mineral de estaño", 700: "Mineral de plomo", 701: "Mineral de tungsteno",
    702: "Mineral de platino", 703: "Lingote de estaño", 704: "Lingote de plomo",
    705: "Lingote de tungsteno", 706: "Lingote de platino",
    880: "Mineral carmesí", 1104: "Mineral de paladio", 1105: "Mineral de oricalco",
    1106: "Mineral de titanio", 1184: "Lingote de paladio", 1191: "Lingote de oricalco",
    1198: "Lingote de titanio", 1006: "Lingote de clorofita", 1225: "Lingote sagrado",
    1257: "Lingote carmesí", 1552: "Lingote de shroomita", 1725: "Lingote espectral",
    3460: "Mineral de luminita", 3467: "Lingote de luminita",
    # Souls & Boss Materials
    520: "Alma de luz", 521: "Alma de noche", 547: "Alma de terror",
    548: "Alma de poder", 549: "Alma de visión", 575: "Alma de vuelo",
    1332: "Icor", 522: "Flama maldita", 501: "Gel", 38: "Lente",
    # Common Utilities & Potions
    28: "Poción de curación menor", 188: "Poción de curación",
    499: "Poción de curación mayor", 3544: "Poción de supercuración",
    292: "Poción de piel de hierro", 290: "Poción de rapidez",
    289: "Poción de regeneración", 298: "Poción de aliento",
    296: "Poción de obsesión", 2322: "Poción de resistencia",
    2323: "Poción de ira", 2324: "Poción de rabia", 2329: "Poción de invocación",
    2350: "Poción de recuerdo", 50: "Espejo mágico", 3199: "Espejo de hielo",
    # Boss Summons
    43: "Ojo sospechoso", 70: "Comida de gusano", 1331: "Columna sangrienta",
    560: "Corona de slime", 1133: "Abejorro", 544: "Ojo mecánico",
    556: "Gusano mecánico", 557: "Calavera mecánica", 1293: "Tablilla de Lihzahrd",
    2673: "Gusano trufa", 3601: "Sello celestial",
    # Terraspark Boots tree
    54: "Botas de Hermes", 1579: "Botas de ráfaga", 3200: "Botas de vela",
    4055: "Botas de duna", 405: "Botas cohete", 399: "Botas espectro",
    898: "Botas de relámpago", 1862: "Botas de chispas de escarcha",
    53: "Tobillera del viento", 212: "Aglet", 863: "Patines de hielo",
    158: "Calavera de obsidiana", 860: "Caminante acuático", 906: "Encanto de lava",
    907: "Botas de obsidiana caminante", 908: "Botas de lava",
    3997: "Piedra de magma", 4056: "Rosa de obsidiana", 5000: "Botas Terraspark",
    # Ankh Shield tree
    156: "Escudo de cobalto", 397: "Escudo de obsidiana", 885: "Bezoar",
    886: "Armadura pulida", 887: "Vendaje adhesivo", 888: "Megáfono",
    889: "Nazar", 890: "Mapa tríptico", 891: "Venda con ojos",
    892: "Vitaminas", 893: "Reloj rápido", 901: "Contramaldición",
    902: "Cuerda de planes", 903: "Guía de blindaje", 904: "Botiquín",
    905: "Espejo de bolsillo", 1612: "Encanto de Ankh", 1613: "Escudo de Ankh",
    5354: "Reloj de bolsillo reflectante",
    # Zenith tree
    3507: "Espada corta de cobre", 65: "Furia de estrellas", 989: "Espada encantada",
    1123: "Ira de estrellas", 1166: "Espada del apicultor", 190: "Espada de hierba",
    121: "Hielo oscuro / Demoníaca", 795: "Carnicera de sangre",
    155: "Muramasa", 273: "Filo de la noche", 1227: "Excalibur",
    675: "Filo de la noche verdadero", 674: "Excalibur verdadera",
    757: "Espada Terra", 1826: "Espada del jinete", 126: "Espada de semillas",
    3063: "Meowmere", 3065: "Furia estelar", 4956: "Zenith",
    # Misc valuable loot
    29: "Cristal de vida", 109: "Cristal de maná", 1291: "Fruta de la vida",
    22: "Mineral de hierro", 112: "Flor de fuego", 157: "Aqua Scepter",
    165: "Bala de agua", 163: "Lanza oscura", 331: "Esporas de la jungla",
    210: "Enredadera", 231: "Aguijón", 319: "Aleta de tiburón",
}

# Crafting tracker recipes: recipe_key -> {title, final_id, ingredients: [(item_id, label)]}
CRAFT_RECIPES: dict[str, dict] = {
    "terraspark": {
        "title": "Botas de Terraspark",
        "final_id": 5000,
        "ingredients": [
            (54, "Botas de Hermes (o Ráfaga/Vela/Duna)"),
            (405, "Botas cohete (Duende)"),
            (53, "Tobillera del viento (Jungla)"),
            (212, "Aglet (Cofres superficie)"),
            (863, "Patines de hielo (Bioma nieve)"),
            (860, "Botas caminante acuático (Cofres agua)"),
            (906, "Encanto de lava (Cavernas bajas)"),
            (158, "Calavera de obsidiana (20 obsidiana)"),
            (4056, "Rosa de obsidiana (Infierno)"),
            (399, "Botas espectro (intermedio)"),
            (898, "Botas de relámpago (intermedio)"),
            (1862, "Botas de chispas de escarcha (intermedio)"),
            (908, "Botas de lava (intermedio)"),
        ],
    },
    "ankh": {
        "title": "Escudo de Ankh",
        "final_id": 1613,
        "ingredients": [
            (156, "Escudo de cobalto (Mazmorra)"),
            (158, "Calavera de obsidiana (20 obsidiana)"),
            (397, "Escudo de obsidiana (intermedio)"),
            (885, "Bezoar (Jungla)"),
            (886, "Armadura pulida (Esqueletos)"),
            (887, "Vendaje adhesivo (Hombres lobo/Rusted)"),
            (888, "Megáfono (Pixies/Momias)"),
            (889, "Nazar (Calaveras malditas)"),
            (890, "Mapa tríptico (Murciélagos)"),
            (891, "Venda con ojos (Slimes corruptos/Momias)"),
            (892, "Vitaminas (Corruptores/Floaty Gross)"),
            (893, "Reloj rápido (Espectros/Pixies)"),
            (5354, "Espejo de bolsillo (Medusas)"),
            (1612, "Encanto de Ankh (intermedio)"),
        ],
    },
    "zenith": {
        "title": "Zenith",
        "final_id": 4956,
        "ingredients": [
            (3507, "Espada corta de cobre"),
            (65, "Furia de estrellas (Islas flotantes)"),
            (989, "Espada encantada (Santuarios)"),
            (1166, "El Apicultor (Abeja Reina)"),
            (757, "Espada Terra (Eclipse Solar)"),
            (1826, "Espada del Jinete (Luna Calabaza)"),
            (126, "Espada de Semillas (Plantera)"),
            (3063, "Meowmere (Moon Lord)"),
            (3065, "Furia Estelar (Moon Lord)"),
        ],
    },
}

# Mini Spanish Wiki: key -> {type, title, progress_key, body}
WIKI_ENTRIES: dict[str, dict] = {
    # Jefes
    "rey slime": {
        "type": "boss", "key": "king_slime",
        "title": "👑 Rey Slime",
        "body": "**Invocación:** Corona de Slime (20 gel + corona de oro/platino) o durante Lluvia de Slimes.\n**Maestro:** Usa plataforma larga y gancho/cuerda. Suelta la **Montura de Slime** (excelente para esquivar).",
    },
    "ojo de cthulhu": {
        "type": "boss", "key": "eye_of_cthulhu",
        "title": "👁️ Ojo de Cthulhu",
        "body": "**Invocación:** Ojo sospechoso (6 lentes en altar) o natural de noche con 200+ vida.\n**Maestro:** En fase 2 embiste rapidísimo. Usa **Botas de Hermes** + arena de 2–3 pisos y granadas/arco de oro.",
    },
    "devoramundos": {
        "type": "boss", "key": "evil_boss",
        "title": "🐛 Devoramundos",
        "body": "**Invocación:** Rompe 3 Orbes Sombríos o usa Comida de Gusano en la Corrupción.\n**Maestro:** Armas perforantes (**Jester Arrows**, **Vilethorn**, **Puntas**) lo destrozan. Suelta la **Bufanda de Gusano** (-17% daño).",
    },
    "cerebro de cthulhu": {
        "type": "boss", "key": "evil_boss",
        "title": "🧠 Cerebro de Cthulhu",
        "body": "**Invocación:** Rompe 3 Corazones Carmesí o usa Columna Sangrienta en el Carmesí.\n**Maestro:** En fase 1 elimina los Creepers con armas de área. Suelta el **Cerebro de Confusión** (esquiva golpes).",
    },
    "abeja reina": {
        "type": "boss", "key": "queen_bee",
        "title": "🐝 Abeja Reina",
        "body": "**Invocación:** Rompe una larva en una colmena de la Jungla subterránea o usa Abejorro.\n**Maestro:** Suelta el **Bezoar** (para Ankh) y el **Arco de Abejas** (clave contra el Muro de Carne).",
    },
    "skeletron": {
        "type": "boss", "key": "skeletron",
        "title": "💀 Skeletron",
        "body": "**Invocación:** Habla con el Anciano en la Mazmorra de noche (*Curse*).\n**Maestro:** Rompe **ambas manos** primero o la cabeza tiene demasiada defensa. Da acceso a la Mazmorra y al Escudo de Cobalto.",
    },
    "deerclops": {
        "type": "boss", "key": "deerclops",
        "title": "🦌 Deerclops",
        "body": "**Invocación:** Cosa de Ciervo o natural en la Tundra de medianoche durante ventisca.\n**Maestro:** No desaparece si mueres (puedes volver). Quédate cerca para evitar sus manos sombrías.",
    },
    "muro de carne": {
        "type": "boss", "key": "wall_of_flesh",
        "title": "🔥 Muro de Carne (Hardmode)",
        "body": "**Invocación:** Tira un Muñeco Vudú del Guía a la lava en el Infierno.\n**Maestro:** Construye un puente largo de 1,000+ bloques en el Infierno. **Beenades** y **Cañón de Estrellas** lo derriten. Al caer activa **Hardmode**.",
    },
    "reina slime": {
        "type": "boss", "key": "queen_slime",
        "title": "💗 Reina Slime",
        "body": "**Invocación:** Cristal Gelatinoso en la Bendición subterránea.\n**Maestro:** Suelta la **Montura Gelatinosa** (la mejor montura para volar y esquivar al principio de Hardmode).",
    },
    "los gemelos": {
        "type": "boss", "key": "twins",
        "title": "👀 Los Gemelos",
        "body": "**Invocación:** Ojo Mecánico de noche en Hardmode.\n**Maestro:** Enfócate primero en **Spazmatism** (el verde que tira fuego maldito). Usa un puente largo con **Daedalus Stormbow** o **Megashark**.",
    },
    "el destructor": {
        "type": "boss", "key": "destroyer",
        "title": "🐛 El Destructor",
        "body": "**Invocación:** Gusano Mecánico de noche en Hardmode.\n**Maestro:** **Daedalus Stormbow + Flechas Sagradas** o **Nimbus Rod** desde una plataforma alta lo destruyen en segundos.",
    },
    "skeletron prime": {
        "type": "boss", "key": "skeletron_prime",
        "title": "🤖 Skeletron Prime",
        "body": "**Invocación:** Calavera Mecánica de noche en Hardmode.\n**Maestro:** Prioriza el **Láser** y la **Sierra**, muévete en círculo alrededor de la cabeza y usa pociones de piel de hierro + ira/rabia.",
    },
    "plantera": {
        "type": "boss", "key": "plantera",
        "title": "🌿 Plantera",
        "body": "**Invocación:** Rompe un Bulbo de Plantera en la Jungla subterránea tras vencer los 3 mecánicos.\n**Maestro:** Haz una arena **enorme** (100×80 bloques) en la jungla. En fase 2 haz círculos constantes.",
    },
    "golem": {
        "type": "boss", "key": "golem",
        "title": "🗿 Golem",
        "body": "**Invocación:** Célula de Poder de Lihzahrd en el altar del Templo de la Jungla.\n**Maestro:** Rompe los puños primero, vuela por encima de la cabeza y usa **Vampire Knives** o **Megashark/Chlorophyte**.",
    },
    "duque fishron": {
        "type": "boss", "key": "duke_fishron",
        "title": "🦈 Duque Fishron",
        "body": "**Invocación:** Pesca en el Océano con un **Gusano Trufa** como cebo.\n**Maestro:** Uno de los más rápidos en Maestro. Suelta **Tsunami**, **Razorblade Typhoon** y **Flairon**.",
    },
    "emperatriz de la luz": {
        "type": "boss", "key": "empress_of_light",
        "title": "🦋 Emperatriz de la Luz",
        "body": "**Invocación:** Mata una **Prismatic Lacewing** en la Bendición de noche (de día mata de 1 golpe, pero suelta la **Terraprisma**).",
    },
    "sectario lunatico": {
        "type": "boss", "key": "lunatic_cultist",
        "title": "🧙 Sectario Lunático",
        "body": "**Invocación:** Derrota a los 4 cultistas frente a la entrada de la Mazmorra tras vencer a Golem.\n**Maestro:** En los clones, golpea **solo al que tiene ojos distintos/sombra**. Al morir activa las **4 Torres Celestiales**.",
    },
    "moon lord": {
        "type": "boss", "key": "moon_lord",
        "title": "🌙 Moon Lord",
        "body": "**Invocación:** Derrota las 4 Torres Celestiales o usa un Sello Celestial.\n**Maestro:** Baja la vida de las 3 manos/cabeza casi al mismo tiempo para que los True Eyes salgan juntos. Usa **enfermera**, **corazón de linternas** y **Solsticio/Vórtice**.",
    },
    # NPCs
    "duende chapucero": {
        "type": "npc", "key": "Duende Chapucero",
        "title": "🛠️ Duende Chapucero",
        "body": "**Cómo desbloquearlo:** Vence al **Ejército de Duendes** y encuéntralo atado en las cavernas.\n**Por qué es clave:** Vende **Botas Cohete**, **Taller del Chapucero** (para fusionar accesorios) y reforja tus armas.",
    },
    "mecanica": {
        "type": "npc", "key": "Mecánica",
        "title": "🔧 Mecánica",
        "body": "**Cómo desbloquearla:** Tras vencer a Skeletron, encuéntrala atada dentro de la **Mazmorra**.\n**Qué vende:** Cables, actuadores, teletransportadores y herramientas de ingeniería.",
    },
    "mago": {
        "type": "npc", "key": "Mago",
        "title": "🧙 Mago",
        "body": "**Cómo desbloquearlo:** En **Hardmode**, encuéntralo atado en las cavernas.\n**Qué vende:** Bola de cristal (buff mágico), campana mágica y suministros para magos.",
    },
    "estilista": {
        "type": "npc", "key": "Estilista",
        "title": "✂️ Estilista",
        "body": "**Cómo desbloquearla:** Encuéntrala atada en un **Nido de Arañas** subterráneo.",
    },
    "tabernero": {
        "type": "npc", "key": "Tabernero",
        "title": "🍺 Tabernero",
        "body": "**Cómo desbloquearlo:** Tras vencer al Devoramundos/Cerebro, encuéntralo inconsciente en la superficie/cavernas.\n**Qué vende:** Armas y armaduras para el evento **Ejército del Antiguo**.",
    },
    "pescador": {
        "type": "npc", "key": "Pescador",
        "title": "🎣 Pescador",
        "body": "**Cómo desbloquearlo:** Encuéntralo durmiendo en cualquiera de los dos **Océanos**.\n**Por qué importa:** Da misiones diarias para conseguir los accesorios del **Buscador de Peces / Teléfono**.",
    },
    "recaudador": {
        "type": "npc", "key": "Recaudador",
        "title": "🎩 Recaudador de Impuestos",
        "body": "**Cómo desbloquearlo:** En **Hardmode**, usa **Polvo de Purificación** sobre un *Alma Torturada* en el Infierno.",
    },
}
