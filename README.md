# Terraria Modo Maestro en Heroku (`worker` + `playit.gg` + Backup en GitHub)

Servidor dedicado de **Terraria 1.4.6.2** (vanilla, compatible con crossplay PC/Móvil) listo para correr en un **dyno `Basic` (\$7/mes)** de Heroku — cubierto al 100% por el crédito estudiantil de **\$13/mes**.

## Archivos incluidos
- `heroku.yml` — Configura Heroku para construir el `Dockerfile` como proceso `worker`.
- `Dockerfile` — Instala **TerrariaServer 1.4.6.2** (Linux) y **playit.gg**.
- `entrypoint.sh` — Arranca Terraria + `playit.gg`, restaura el mundo `.wld` desde GitHub al iniciar, guarda cada 15 min y respalda al recibir `SIGTERM` (cuando Heroku reinicia el dyno cada ~24 h).
- `app.json` — Valores por defecto (Modo Maestro, Mundo Mediano, 6 jugadores).

## Pasos para desplegar en tu app `terraria`

### 1. Subir este proyecto a un repositorio privado de GitHub
Crea un repo privado llamado **`terraria-heroku`** en tu cuenta de GitHub y sube estos archivos.

### 2. Cambiar la app de Heroku al stack `container`
Como este proyecto usa `Dockerfile` + `heroku.yml`, Heroku necesita el stack `container`:
```bash
heroku stack:set container -a terraria
```
*(Si usas la CLI de Heroku también puedes desplegar directo sin GitHub con `heroku container:push worker -a terraria && heroku container:release worker -a terraria`).*

### 3. Configurar las variables en Heroku (`Settings → Reveal Config Vars`)
| Variable | Valor recomendado |
| :--- | :--- |
| `WORLD_NAME` | `Maestro` |
| `WORLD_SIZE` | `2` *(Mediano — nota: en 512 MB RAM puede ir justo si entran los 6 a la vez)* |
| `DIFFICULTY` | `2` *(Modo Maestro)* |
| `MAX_PLAYERS` | `6` |
| `SERVER_PASSWORD` | Tu contraseña (opcional) |
| `PLAYIT_SECRET` | Tu clave secreta de playit.gg *(ver paso 4)* |
| `GITHUB_BACKUP_REPO` | `danielfernandez15001-png/terraria-heroku` |
| `GITHUB_TOKEN` | Token de GitHub con permiso `Contents: Read & Write` en ese repo |

### 4. Vincular `playit.gg` (túnel TCP al puerto `7777`)
1. Activa el dyno **`worker` (`Basic` \$7/mes)** en **Resources**.
2. Abre **More → View logs** en tu app de Heroku.
3. Si `PLAYIT_SECRET` está vacío, `playit` imprimirá un link de vinculación en los logs. Ábrelo, vincula tu cuenta de **playit.gg** y crea un túnel **TCP** apuntando al puerto local **`7777`**.
4. Copia el `secret_key` y pégalo en la variable `PLAYIT_SECRET` de Heroku para que no se pierda el túnel cuando el dyno se reinicie.
5. Comparte con tus amigos la dirección y puerto que te dé **playit.gg**.
