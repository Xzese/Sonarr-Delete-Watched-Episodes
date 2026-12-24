"""Offline integration tests. Only run inside the dedicated Compose project."""

import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

PLEX = "http://127.0.0.1:32400"
JELLYFIN = "http://jellyfin:8096"
SONARR = "http://sonarr:8989"
FOLDER = Path("/tv/Fixture Show")
STATE = Path("/sonarr/lab.json")


def wait_for(description, probe):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            if result := probe():
                return result
        except (requests.ConnectionError, requests.Timeout):
            pass
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {description}")


def api(url, method="GET", **kwargs):
    response = requests.request(method, url, timeout=10, **kwargs)
    response.raise_for_status()
    return response


def ready():
    for url in [SONARR + "/ping", PLEX + "/identity", JELLYFIN + "/System/Info/Public"]:
        wait_for(url, lambda: requests.get(url, timeout=3).ok)


def plex_episodes():
    response = api(PLEX + "/library/sections/1/all", params={"type": 4, "includeGuids": 1})
    return ET.fromstring(response.content).findall("Video")


def setup():
    ready()
    api(
        PLEX + "/library/sections",
        "POST",
        params={
            "name": "TV Shows",
            "type": "show",
            "agent": "tv.plex.agents.series",
            "scanner": "Plex TV Series",
            "language": "en-US",
            "location": "/tv",
        },
    )
    password = secrets.token_hex(16)
    api(
        JELLYFIN + "/Startup/Configuration",
        "POST",
        json={"UICulture": "en-US", "MetadataCountryCode": "US", "PreferredMetadataLanguage": "en"},
    )
    api(JELLYFIN + "/Startup/User")
    api(JELLYFIN + "/Startup/User", "POST", json={"Name": "Tester", "Password": password})
    api(JELLYFIN + "/Startup/Complete", "POST")
    auth = api(
        JELLYFIN + "/Users/AuthenticateByName",
        "POST",
        headers={
            "Authorization": 'MediaBrowser Client="Lab", Device="Lab", DeviceId="sdwe", Version="1"'
        },
        json={"Username": "Tester", "Pw": password},
    ).json()
    token = auth["AccessToken"]
    user = auth["User"]["Id"]
    STATE.write_text(json.dumps({"token": token, "user": user}))
    api(
        JELLYFIN + "/Library/VirtualFolders",
        "POST",
        params={"name": "TV Shows", "collectionType": "tvshows", "refreshLibrary": "true"},
        headers={"X-Emby-Token": token},
        json={
            "LibraryOptions": {
                "PathInfos": [{"Path": "/tv"}],
                "EnableRealtimeMonitor": False,
                "TypeOptions": [
                    {"Type": kind, "MetadataFetchers": [], "ImageFetchers": []}
                    for kind in ["Series", "Season", "Episode"]
                ],
            }
        },
    )
    wait_for("Plex scan", lambda: len(plex_episodes()) == 2)
    print("Plex scanned both generated videos. Jellyfin library created.")


def seed():
    # Sonarr is stopped. Insert only into the empty, disposable database.
    with sqlite3.connect("file:/sonarr/sonarr.db?mode=rw", uri=True) as database:
        if database.execute("SELECT COUNT(*) FROM Series").fetchone()[0]:
            raise RuntimeError("Expected an empty lab database")
        database.execute(
            """INSERT INTO Series
            (Id, TvdbId, TvRageId, Title, TitleSlug, CleanTitle, Status, Images, Path, Monitored,
             SeasonFolder, LastInfoSync, Runtime, SeriesType, UseSceneNumbering, Year, Seasons,
             Ratings, Genres, QualityProfileId, Tags, TvMazeId, OriginalLanguage)
            VALUES (5, 99, 0, 'Fixture Show', 'fixture-show', 'fixtureshow', 1, '[]', ?,
            1, 1, datetime('now'), 30, 0, 0, 2025, '[]', '{"votes":0,"value":0}',
            '[]', 1, '[4,5]', 0, 1)""",
            (str(FOLDER),),
        )
        for number in (1, 2):
            file = FOLDER / f"Fixture Show - S01E0{number}.mkv"
            database.execute(
                """INSERT INTO Episodes
                (Id, SeriesId, SeasonNumber, EpisodeNumber, Title, EpisodeFileId, Monitored,
                 AirDateUtc, AirDate, Images, UnverifiedSceneNumbering, TvdbId, Runtime)
                VALUES (?, 5, 1, ?, 'Fixture episode', ?, 1, '2025-01-01T00:00:00Z',
                '2025-01-01', '[]', 0, ?, 30)""",
                (number, number, number, 100 + number),
            )
            database.execute(
                """INSERT INTO EpisodeFiles
                (Id, SeriesId, Quality, Size, DateAdded, SeasonNumber, RelativePath, Languages)
                VALUES (?, 5, '{"quality":4,"revision":{"version":1,"real":0}}', ?,
                '2025-01-01T12:00:00Z', 1, ?, '[1]')""",
                (number, file.stat().st_size, file.name),
            )
        database.executemany(
            "INSERT INTO Tags (Id, Label) VALUES (?, ?)",
            ((4, "sdwe-delete"), (5, "sdwe-keep"), (6, "delete")),
        )


def check():
    ready()
    state = json.loads(STATE.read_text())
    key = ET.parse("/sonarr/config.xml").findtext("ApiKey")
    headers = {"X-Api-Key": key}
    jelly_headers = {"X-Emby-Token": state["token"]}
    user = JELLYFIN + "/Users/" + state["user"]
    series_url = SONARR + "/api/v3/series/5"
    series = api(series_url, headers=headers).json()
    assert series["path"] == str(FOLDER) and series["tvdbId"] == 99
    assert len(list(FOLDER.glob("*.mkv"))) == 2, "Recreate the lab before running check again"

    def set_tags(tags):
        series["tags"] = tags
        api(series_url, "PUT", headers=headers, json=series)

    def cleanup(provider, expected, *, apply=False, **settings):
        # Never import a developer's .env, library URLs, or API credentials.
        env = {
            "PATH": os.environ["PATH"],
            "SONARR_URL": SONARR,
            "SONARR_KEY": key,
            "PLEX_URL": PLEX,
            "PLEX_TOKEN": "local-lab",
            "JELLYFIN_URL": JELLYFIN,
            "JELLYFIN_TOKEN": state["token"],
            "JELLYFIN_USER_ID": state["user"],
            "MEDIA_SERVICE": provider,
            "DAYS_TO_DELETE": "0",
            "WATCH_POLICY": "selected-user",
            "MAX_FILES": "1",
            "LOG_FILE": "/tmp/cleanup.log",
            **settings,
        }
        command = [sys.executable, "src/delete_watched_episodes.py", "--json"]
        if apply:
            command.append("--apply")
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=150)
        report = json.loads(result.stdout)
        assert result.returncode == 0, report
        assert [item["file_id"] for item in report["results"]] == expected, report
        assert all(
            item["status"] == ("deleted" if apply else "preview") for item in report["results"]
        )
        assert all(
            item["identity"]["path"].startswith(str(FOLDER) + "/") for item in report["results"]
        )

    def jellyfin_episodes():
        items = api(
            user + "/Items",
            headers=jelly_headers,
            params={
                "Recursive": "true",
                "IncludeItemTypes": "Episode",
                "Fields": "ProviderIds",
            },
        ).json()["Items"]
        return (
            {item["ProviderIds"].get("Tvdb"): item for item in items} if len(items) == 2 else None
        )

    episodes = wait_for("Jellyfin scan", jellyfin_episodes)
    assert set(episodes) == {"101", "102"}
    api(user + "/PlayedItems/" + episodes["102"]["Id"], "POST", headers=jelly_headers)
    first = next(ep for ep in plex_episodes() if ep.get("index") == "1")
    api(
        PLEX + "/:/scrobble",
        params={"key": first.get("ratingKey"), "identifier": "com.plexapp.plugins.library"},
    )
    print("Plex watched episode 1. Jellyfin watched episode 2.")
    cleanup("plex", [], apply=True)
    set_tags([6])
    cleanup("plex", [])
    cleanup("plex", [1], SONARR_DELETE_TAG="DELETE")
    set_tags([4])
    cleanup("plex", [], USE_SONARR_TAGS="false")
    cleanup("plex", [1])
    cleanup("jellyfin", [2])
    assert len(list(FOLDER.glob("*.mkv"))) == 2
    print("PASS Keep priority, generic tags, custom labels, opt-out and both previews")
    for provider, number in [("plex", 1), ("jellyfin", 2)]:
        cleanup(provider, [number], apply=True)
        assert not (FOLDER / f"Fixture Show - S01E0{number}.mkv").exists()
        episode = api(SONARR + f"/api/v3/episode/{number}", headers=headers).json()
        assert episode["hasFile"] is False and episode["monitored"] is False
        cleanup(provider, [], apply=True)
        print(
            f"PASS {provider} deleted only episode {number}, preserved its record and repeated safely"
        )


if __name__ == "__main__":
    {"setup": setup, "seed": seed, "ready": ready, "check": check}[sys.argv[1]]()
