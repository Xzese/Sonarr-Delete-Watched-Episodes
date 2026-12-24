#!/bin/sh
set -eu
folder="/tv/Fixture Show"
mkdir -p "$folder"
printf '%s\n' '<tvshow><title>Fixture Show</title><tvdbid>99</tvdbid><uniqueid type="tvdb" default="true">99</uniqueid></tvshow>' > "$folder/tvshow.nfo"
for number in 1 2; do
    file="$folder/Fixture Show - S01E0$number"
    /usr/lib/jellyfin-ffmpeg/ffmpeg -loglevel error -f lavfi -i color=size=160x90:rate=1 -t 90 -c:v mpeg4 "$file.mkv"
    printf '<episodedetails><title>Fixture %s</title><season>1</season><episode>%s</episode><uniqueid type="tvdb" default="true">10%s</uniqueid></episodedetails>\n' "$number" "$number" "$number" > "$file.nfo"
done
chown -R 1000:1000 "$folder"
