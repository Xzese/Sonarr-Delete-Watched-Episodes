#!/bin/sh
set -eu
cd "$(dirname "$0")"

compose() {
    docker compose --env-file /dev/null -p sdwe-lab -f compose.yaml "$@"
}

runner() {
    compose run --rm --no-deps -T runner "$@"
}

up() {
    if [ -n "$(compose ps -aq)" ] || [ -n "$(docker volume ls -q --filter label=com.docker.compose.project=sdwe-lab)" ]; then
        echo 'The lab already exists. Run lab.sh down before creating a new lab.' >&2
        exit 1
    fi
    if [ "$1" = test ]; then
        trap down EXIT
    fi
    compose build runner
    compose run --rm -T fixture
    compose up -d sonarr plex jellyfin
    runner setup
    compose stop sonarr
    runner seed
    compose stop plex
    compose run --rm --no-deps -T --entrypoint /bin/sh plex -c 'exec "/usr/lib/plexmediaserver/Plex SQLite" "$1"' sh \
        '/config/Library/Application Support/Plex Media Server/Plug-in Support/Databases/com.plexapp.plugins.library.db' < plex.sql
    compose start sonarr plex
    runner ready
}

down() {
    compose down --volumes --remove-orphans
}

case "${1:-test}" in
    up) up up ;;
    check) runner check ;;
    down) down ;;
    test)
        up test
        runner check
        ;;
    *) echo 'Usage: lab.sh [up|check|down|test]' >&2; exit 2 ;;
esac
