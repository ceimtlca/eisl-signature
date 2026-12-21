#!/usr/bin/env bash
# Sauvegarde de la seule application EISL Signature apres sa mise a jour.
set -Eeuo pipefail
PROJECT_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$PROJECT_ROOT"
compose=(docker compose -p eisl-signature-demo -f "$PROJECT_ROOT/docker-compose.yml")
die() { printf '%s\n' "$*" >&2; exit 1; }
mapfile -t ids < <(docker ps -aq --filter label=com.docker.compose.project=eisl-signature-demo --filter label=com.docker.compose.service=eisl-signature-web)
[[ ${#ids[@]} -eq 1 ]] || die 'Conteneur EISL Signature absent ou ambigu.'
id=${ids[0]}
[[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$id") == eisl-signature-demo ]] || die 'Projet inattendu.'
[[ $(docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}}' "$id") == eisl-signature-web ]] || die 'Service inattendu.'
volume=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$id")
[[ "$volume" =~ ^eisl-signature_[a-zA-Z0-9_-]+$ ]] || die 'Aucun volume applicatif EISL reconnu ; ne pas lancer cette sauvegarde avant la mise a jour.'
image=$(docker inspect --format '{{.Image}}' "$id")
backup_dir=/opt/eisl-signature-backups
umask 077
mkdir -p "$backup_dir"
backup="$backup_dir/eisl-signature-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
[[ ! -e "$backup" ]] || die 'Une sauvegarde du meme nom existe deja.'
was_running=$(docker inspect --format '{{.State.Running}}' "$id")
restart_app() { if [[ "$was_running" == true ]]; then docker start "$id" >/dev/null; fi; }
trap restart_app EXIT
if [[ "$was_running" == true ]]; then "${compose[@]}" stop eisl-signature-web; fi
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --label traefik.enable=false \
    --mount "type=volume,source=$volume,target=/backup-data,readonly" --entrypoint python "$image" \
    -c 'import sys,tarfile; t=tarfile.open(fileobj=sys.stdout.buffer,mode="w|gz"); t.add("/backup-data",arcname="data"); t.close()' > "$backup"
chmod 600 "$backup"
printf '%s\n' "$image" > "$backup.image.txt"
chmod 600 "$backup.image.txt"
printf 'Sauvegarde locale : %s\n' "$backup"
printf 'Cette archive contient les documents et secret.key : la chiffrer avant toute copie hors serveur.\n'
