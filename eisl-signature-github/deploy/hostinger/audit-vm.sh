#!/usr/bin/env bash
# Lecture seule. Aucun fichier cree, aucun conteneur ou reseau modifie.
# Ne retourne ni les variables d'environnement completes ni les secrets Docker.
set -euo pipefail

printf '\n=== Systeme et ressources ===\n'
uname -srm
if command -v free >/dev/null 2>&1; then free -h; fi
df -h /

printf '\n=== Docker ===\n'
docker info --format 'Version={{.ServerVersion}} Swarm={{.Swarm.LocalNodeState}}'
docker compose version
docker ps -a --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'

printf '\n=== Reseaux ===\n'
docker network ls

while IFS= read -r container_id; do
    [[ -n "$container_id" ]] || continue
    printf '\n=== Conteneur : identite et reseaux ===\n'
    docker inspect --format 'Nom={{.Name}} ID={{.Id}} Debut={{.State.StartedAt}} Redemarrages={{.RestartCount}} Projet={{index .Config.Labels "com.docker.compose.project"}}' "$container_id"
    docker inspect --format '{{range $name, $network := .NetworkSettings.Networks}}Reseau={{$name}} {{end}}' "$container_id"

    printf '\nRoutage Traefik (selection sans mots de passe) :\n'
    while IFS= read -r label_line; do
        label_key=${label_line%%=*}
        case "$label_key" in
            traefik.enable|traefik.docker.network|traefik.http.routers.*.rule|traefik.http.routers.*.entrypoints|traefik.http.routers.*.tls|traefik.http.routers.*.tls.certresolver|traefik.http.routers.*.service|traefik.http.services.*.loadbalancer.server.port)
                printf '%s\n' "$label_line"
                ;;
        esac
    done < <(docker inspect --format '{{range $key, $value := .Config.Labels}}{{printf "%s=%s\n" $key $value}}{{end}}' "$container_id")

    container_image=$(docker inspect --format '{{.Config.Image}}' "$container_id")
    container_name=$(docker inspect --format '{{.Name}}' "$container_id")
    if [[ "${container_image,,} ${container_name,,}" == *traefik* ]]; then
        printf '\nArguments Traefik selectionnes :\n'
        while IFS= read -r argument; do
            case "${argument,,}" in
                --entrypoints.*.address=*|--providers.docker|--providers.docker=true|--providers.docker=false|--providers.docker.network=*|--providers.docker.exposedbydefault=*|--providers.docker.constraints=*|--configfile=*)
                    printf '%s\n' "$argument"
                    ;;
            esac
        done < <(docker inspect --format '{{range .Config.Cmd}}{{println .}}{{end}}' "$container_id")
        printf '\nMontages Traefik (chemins uniquement, pas de contenu) :\n'
        docker inspect --format '{{range .Mounts}}{{println .Type .Source "->" .Destination}}{{end}}' "$container_id"
    fi
done < <(docker ps -aq)

printf '\nAudit termine. Aucune commande de modification executee.\n'
