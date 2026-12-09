#!/usr/bin/env bash
# Vérifier puis déployer (extrait réécrit pour ce dépôt, forme du script de production).
# Une seule porte vers la production : rien n'est construit si un contrôle échoue, l'image est
# étiquetée au commit, la base est sauvegardée avant toute migration, et l'on attend que chaque
# service redevienne sain avant de rendre la main.
#
# Usage : MIGRER=1 ./verifier-deployer.sh "message de commit"
set -euo pipefail   # pipefail : sans lui, `controle | tail` renvoie 0 même si le contrôle échoue

PILE_DIR="${PILE_DIR:-/opt/plateforme}"
PROJET="${PROJET:-plateforme}"
MEMOIRE_MIN_GO="${MEMOIRE_MIN_GO:-7}"
SERVICES=(collecte moteur-1 api web)

log() { printf '[%(%H:%M:%S)T] %s\n' -1 "$*"; }
die() { log "ARRÊT : $*"; exit 1; }

# 0. Machine partagée : on ne lance pas une construction lourde sur une machine déjà à court de mémoire.
dispo_go=$(awk '/MemAvailable/ {printf "%d", $2/1048576}' /proc/meminfo)
(( dispo_go >= MEMOIRE_MIN_GO )) || die "mémoire disponible ${dispo_go} Go < ${MEMOIRE_MIN_GO} Go"

# 1. Contrôles : lint, format, types, tests (base de test jetable, plafonnée en mémoire).
log "contrôles"
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
docker run -d --rm --name "${PROJET}-test-pg" --memory 1g \
  --tmpfs /var/lib/postgresql/data:rw,size=700m \
  -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55461:5432 postgres:17-alpine \
  -c fsync=off -c max_wal_size=96MB >/dev/null
trap 'docker stop "${PROJET}-test-pg" >/dev/null 2>&1 || true' EXIT
uv run pytest -q
(cd web && npm ci --no-audit --no-fund && npm run lint && npm run typecheck && npm test && npm run build)

# 2. Commit et image étiquetée au commit (le commit est aussi écrit dans chaque ligne de journal).
git add -A
if ! git commit -q -m "${1:?message de commit}"; then log "rien à committer"; fi
sha=$(git rev-parse --short HEAD)
log "construction des images ${sha}"
docker build -q -f deploy/Dockerfile --build-arg "APP_COMMIT=${sha}" -t "${PROJET}:${sha}" . >/dev/null
docker build -q -f deploy/Dockerfile.web -t "${PROJET}-web:${sha}" . >/dev/null

# 3. Sauvegarde avant migration, puis migration.
cd "$PILE_DIR"
if [[ "${MIGRER:-0}" == 1 ]]; then
  log "sauvegarde avant migration"
  docker compose -p "$PROJET" exec -T db pg_dump -U app -Fc app > "sauvegardes/avant-${sha}.dump"
  docker compose -p "$PROJET" run --rm --no-deps -T -e APP_IMAGE="${PROJET}:${sha}" api db upgrade
fi

# 4. Bascule des services et attente de leur santé.
sed -i "s/^APP_IMAGE=.*/APP_IMAGE=${PROJET}:${sha}/; s/^APP_WEB_IMAGE=.*/APP_WEB_IMAGE=${PROJET}-web:${sha}/" .env
docker compose -p "$PROJET" up -d "${SERVICES[@]}"
for s in "${SERVICES[@]}"; do
  for _ in $(seq 1 30); do
    etat=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}running{{end}}' "${PROJET}-${s}-1" 2>/dev/null || echo absent)
    [[ "$etat" == healthy || "$etat" == running ]] && break
    sleep 5
  done
  [[ "$etat" == healthy || "$etat" == running ]] || die "$s n'est pas sain ($etat) : retour arrière possible avec l'image précédente"
done
log "déployé : ${sha}"

# 5. Ménage : on garde les deux dernières versions d'images.
docker images --format '{{.Repository}}:{{.Tag}}' "${PROJET}" | tail -n +3 | xargs -r docker rmi >/dev/null || true
