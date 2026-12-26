#!/usr/bin/env bash
set -euo pipefail

# --- Configuration via Heroku Config Vars ---
WORLD_NAME="${WORLD_NAME:-Maestro}"
WORLD_SIZE="${WORLD_SIZE:-1}"            # 1=Small (recommended for 512MB), 2=Medium, 3=Large
DIFFICULTY="${DIFFICULTY:-2}"            # 0=Classic, 1=Expert, 2=Master, 3=Journey
MAX_PLAYERS="${MAX_PLAYERS:-4}"
SERVER_PASSWORD="${SERVER_PASSWORD:-}"
SERVER_PORT="${SERVER_PORT:-7777}"
BACKUP_INTERVAL="${BACKUP_INTERVAL:-900}" # Seconds between GitHub backups (default 15 min)

GITHUB_TOKEN="${GITHUB_TOKEN:-}"
GITHUB_BACKUP_REPO="${GITHUB_BACKUP_REPO:-}" # format: owner/repo
GITHUB_BACKUP_BRANCH="${GITHUB_BACKUP_BRANCH:-backups}"

PLAYIT_SECRET="${PLAYIT_SECRET:-}"

WORLD_DIR="/data/worlds"
WORLD_FILE="${WORLD_DIR}/${WORLD_NAME}.wld"
CONFIG_FILE="/app/serverconfig.txt"
BACKUP_DIR="/tmp/world-backup"
FIFO="/tmp/terraria.in"

mkdir -p "${WORLD_DIR}"

# --- Helpers for optional GitHub world backup ---
backup_enabled() {
  [[ -n "${GITHUB_TOKEN}" && -n "${GITHUB_BACKUP_REPO}" ]]
}

repo_url() {
  echo "https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_BACKUP_REPO}.git"
}

restore_world() {
  if ! backup_enabled; then
    echo "[backup] GITHUB_TOKEN / GITHUB_BACKUP_REPO no configurados. Sin respaldo en GitHub."
    return 0
  fi

  echo "[backup] Intentando restaurar mundo desde ${GITHUB_BACKUP_REPO} (${GITHUB_BACKUP_BRANCH})..."
  rm -rf "${BACKUP_DIR}"
  if git clone --depth 1 --branch "${GITHUB_BACKUP_BRANCH}" "$(repo_url)" "${BACKUP_DIR}" 2>/dev/null; then
    if [[ -f "${BACKUP_DIR}/${WORLD_NAME}.wld" ]]; then
      cp "${BACKUP_DIR}/${WORLD_NAME}.wld" "${WORLD_FILE}"
      echo "[backup] Mundo restaurado: ${WORLD_FILE}"
    else
      echo "[backup] La rama '${GITHUB_BACKUP_BRANCH}' no tiene '${WORLD_NAME}.wld'. Se creará un mundo nuevo."
    fi
  else
    echo "[backup] Rama '${GITHUB_BACKUP_BRANCH}' no encontrada aún. Se inicializará al primer guardado."
    mkdir -p "${BACKUP_DIR}"
    git -C "${BACKUP_DIR}" init -b "${GITHUB_BACKUP_BRANCH}"
    git -C "${BACKUP_DIR}" remote add origin "$(repo_url)"
  fi

  git -C "${BACKUP_DIR}" config user.name "terraria-heroku-bot"
  git -C "${BACKUP_DIR}" config user.email "bot@terraria-heroku.local"
}

push_world() {
  if ! backup_enabled; then
    return 0
  fi

  if [[ ! -f "${WORLD_FILE}" ]]; then
    return 0
  fi

  cp "${WORLD_FILE}" "${BACKUP_DIR}/${WORLD_NAME}.wld"
  git -C "${BACKUP_DIR}" add "${WORLD_NAME}.wld"

  if git -C "${BACKUP_DIR}" diff --cached --quiet; then
    echo "[backup] Sin cambios en ${WORLD_NAME}.wld."
    return 0
  fi

  git -C "${BACKUP_DIR}" commit -m "Backup ${WORLD_NAME} $(date -u +'%Y-%m-%dT%H:%M:%SZ')"
  if git -C "${BACKUP_DIR}" push -u origin "${GITHUB_BACKUP_BRANCH}"; then
    echo "[backup] Mundo respaldado en GitHub correctamente."
  else
    echo "[backup] ERROR al subir respaldo a GitHub."
  fi
}

# --- Step 1: Restore world if backup is configured ---
restore_world

# --- Step 2: Generate Terraria serverconfig.txt ---
cat > "${CONFIG_FILE}" <<EOF
world=${WORLD_FILE}
worldpath=${WORLD_DIR}/
autocreate=${WORLD_SIZE}
worldname=${WORLD_NAME}
difficulty=${DIFFICULTY}
maxplayers=${MAX_PLAYERS}
port=${SERVER_PORT}
password=${SERVER_PASSWORD}
secure=1
upnp=0
EOF

echo "[terraria] Configuración lista:"
echo "  Mundo: ${WORLD_NAME} (size=${WORLD_SIZE}, difficulty=${DIFFICULTY})"
echo "  Max jugadores: ${MAX_PLAYERS} | Puerto local: ${SERVER_PORT}"

# --- Step 3: Start playit.gg tunnel ---
PLAYIT_PID=""
if [[ -n "${PLAYIT_SECRET}" ]]; then
  echo "[playit] Iniciando playit.gg con PLAYIT_SECRET..."
  mkdir -p /root/.config/playit_gg
  printf 'secret_key = "%s"\n' "${PLAYIT_SECRET}" > /root/.config/playit_gg/playit.toml
  playit --secret "${PLAYIT_SECRET}" &
  PLAYIT_PID=$!
else
  echo "[playit] PLAYIT_SECRET vacío. Revisa los logs de abajo para vincular tu túnel en playit.gg:"
  playit &
  PLAYIT_PID=$!
fi

# --- Step 4: Start Terraria Dedicated Server with FIFO stdin ---
rm -f "${FIFO}"
mkfifo "${FIFO}"
# Keep FIFO open for writing so Terraria does not hit EOF
exec 3<> "${FIFO}"

/app/terraria/TerrariaServer.bin.x86_64 -config "${CONFIG_FILE}" < "${FIFO}" &
TERRARIA_PID=$!

# --- Step 5: Periodic save + backup loop ---
(
  while kill -0 "${TERRARIA_PID}" 2>/dev/null; do
    sleep "${BACKUP_INTERVAL}"
    if kill -0 "${TERRARIA_PID}" 2>/dev/null; then
      echo "[backup] Ejecutando guardado periódico..."
      echo "save" >&3 || true
      sleep 8
      push_world || true
    fi
  done
) &
LOOP_PID=$!

# --- Step 6: Graceful shutdown on Heroku SIGTERM (~24h restart / redeploy) ---
shutdown() {
  echo "[shutdown] Señal recibida. Guardando mundo y apagando..."
  kill "${LOOP_PID}" 2>/dev/null || true

  if kill -0 "${TERRARIA_PID}" 2>/dev/null; then
    echo "save" >&3 || true
    sleep 5
    echo "exit" >&3 || true
    wait "${TERRARIA_PID}" 2>/dev/null || true
  fi

  push_world || true

  if [[ -n "${PLAYIT_PID}" ]]; then
    kill "${PLAYIT_PID}" 2>/dev/null || true
  fi

  exec 3>&- || true
  rm -f "${FIFO}"
  exit 0
}

trap shutdown SIGTERM SIGINT

# Wait for Terraria server to exit
wait "${TERRARIA_PID}" || true
shutdown
