#!/usr/bin/env bash
# Premiere installation uniquement, sur la VM deja inspectee.
# Ne redemarre et ne modifie aucun conteneur existant.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ "$(pwd -P)" != /opt/eisl-signature-demo/deploy/hostinger ]]; then
    printf 'Arret : cloner le depot dans /opt/eisl-signature-demo.\n' >&2
    exit 1
fi
repository_root=$(cd ../.. && pwd -P)

for executable in docker curl awk; do
    command -v "$executable" >/dev/null
done
docker compose version
if [[ "$(docker info --format '{{.Swarm.LocalNodeState}}')" != inactive ]]; then
    printf 'Arret : ce paquet vise Docker Compose hors Swarm.\n' >&2
    exit 1
fi
if [[ "$(docker inspect --format '{{.HostConfig.NetworkMode}}' traefik-ok1i-traefik-1)" != host ]]; then
    printf 'Arret : le mode reseau de Traefik differe du mode inspecte.\n' >&2
    exit 1
fi
if [[ -n "$(docker ps -aq --filter label=com.docker.compose.project=eisl-signature-demo)" ]]; then
    printf 'Arret : un projet EISL existe deja. Utiliser une mise a jour ciblee.\n' >&2
    exit 1
fi
if docker network inspect eisl-signature-demo_proxy >/dev/null 2>&1; then
    printf 'Arret : le reseau EISL existe deja. Ne pas le supprimer ; examiner son origine.\n' >&2
    exit 1
fi

mapfile -t existing_ids < <(docker ps -aq)
if [[ ${#existing_ids[@]} -eq 0 ]]; then
    printf 'Arret : les conteneurs existants attendus sont absents.\n' >&2
    exit 1
fi
snapshot_format='{{.Id}} {{.Name}} {{.State.Status}} {{.State.StartedAt}} {{.RestartCount}}'
before=$(docker inspect --format "$snapshot_format" "${existing_ids[@]}")
conflicts=$(docker inspect --format '{{range $key, $value := .Config.Labels}}{{printf "%s=%s\n" $key $value}}{{end}}' "${existing_ids[@]}" |
    awk -F= '$1 ~ /^traefik\.http\.(routers|services)\.eisl-signature-demo\./ || ($1 ~ /^traefik\.http\.routers\..+\.rule$/ && index($0,"signature-test.apps-ceimtl.cloud")) {print $1}')
if [[ -n "$conflicts" ]]; then
    printf 'Arret : routage EISL deja present dans les labels existants :\n%s\n' "$conflicts" >&2
    exit 1
fi

# Cible fixee pour cette premiere installation. Aucun fichier CEI lu ou source.
export EISL_DOMAIN=signature-test.apps-ceimtl.cloud
export TRAEFIK_HTTPS_ENTRYPOINT=websecure
compose=(docker compose -p eisl-signature-demo -f "$repository_root/docker-compose.yml")

printf '\n=== Validation Compose et construction de l image EISL ===\n'
"${compose[@]}" config --quiet
"${compose[@]}" build --pull eisl-signature-web

printf '\n=== Test Nginx sans route Traefik active ===\n'
"${compose[@]}" run --rm --no-deps --label traefik.enable=false eisl-signature-web nginx -t

printf '\n=== Demarrage du seul service EISL ===\n'
"${compose[@]}" up -d --no-deps --no-build --pull never --wait --wait-timeout 60 eisl-signature-web
"${compose[@]}" ps

after=$(docker inspect --format "$snapshot_format" "${existing_ids[@]}")
if [[ "$before" != "$after" ]]; then
    printf '\nALERTE : un conteneur existant a change d etat pendant le lancement. Examiner avant de continuer.\n' >&2
    printf 'Aucune commande de modification de ces conteneurs n a ete lancee par ce script.\n' >&2
    exit 1
fi
printf '\nConteneurs existants : identifiants, etats, demarrages et compteurs inchanges.\n'

printf '\n=== Verification HTTPS et acces public au prototype ===\n'
http_status=''
prototype_header=''
for attempt in {1..15}; do
    response_headers=$(curl --silent --show-error --head \
        --connect-timeout 3 --max-time 10 \
        --resolve signature-test.apps-ceimtl.cloud:443:127.0.0.1 \
        https://signature-test.apps-ceimtl.cloud/) || response_headers=''
    http_status=$(printf '%s\n' "$response_headers" | awk '$1 ~ /^HTTP\// {code=$2} END {print code}')
    prototype_header=$(printf '%s\n' "$response_headers" | awk 'tolower($1)=="x-eisl-prototype:" {gsub(/\r/,"",$2); print $2}')
    if [[ "$http_status" == 200 && "$prototype_header" == signature-demo ]]; then break; fi
    sleep 2
done
if [[ "$http_status" != 200 || "$prototype_header" != signature-demo ]]; then
    printf 'EISL est demarre, mais la route HTTPS attendue n est pas confirmee (HTTP %s).\n' "${http_status:-000}" >&2
    printf 'Ne pas modifier Traefik. Transmettre cette sortie pour diagnostic.\n' >&2
    exit 1
fi
printf '\nHTTPS valide, prototype EISL identifie, acces sans mot de passe (HTTP 200).\n'
printf 'Ouvrir https://signature-test.apps-ceimtl.cloud/ directement.\n'
printf 'Utiliser uniquement des PDF fictifs.\n'
