# Steam Workshop ingestion

## Purpose

The ingest-workshop command converts a ModsConfig.xml profile into verified local Workshop item folders on a CI worker. It uses the RimSort/RimPy-compatible Steam Workshop database for package-ID-to-Published-File-ID mapping and SteamCMD anonymous login for public Workshop downloads.

RimSort documents steamDB.json as a database keyed by Published File ID, with each entry carrying packageId and optional Steam dependency metadata. The maintained public database is published at [RimSort/Steam-Workshop-Database](https://github.com/RimSort/Steam-Workshop-Database). The format is compatible with RimPy's database schema. See the [RimSort database guide](https://rimsort.github.io/RimSort/user-guide/basic-usage) and [database reference](https://rimsort.github.io/RimSort/user-guide/databases).

## Local usage

Install SteamCMD separately, then run:

    rimworld-mod-validator ingest-workshop ModsConfig.xml --steam-db steamDB.json --steamcmd /path/to/steamcmd.sh --workshop-root .workshop-cache --algorithm topological --output reports/workshop-ingestion.json --analysis-output reports/workshop-analysis.json

The command:
1. Reads active package IDs without changing their source order.
2. Treats official ludeon.rimworld* packages as game/DLC content rather than Workshop downloads.
3. Resolves remaining package IDs only when the database mapping is unique.
4. Downloads each item using anonymous login and Workshop download for RimWorld App ID 294100.
5. Verifies About.xml packageId and, when present, About/PublishedFileId.txt.
6. Hashes every file path and file content using SHA-256.
7. Runs the existing static analyzer against the downloaded item roots.

Unmapped, ambiguous, inaccessible, malformed, and mismatched items are preserved as explicit per-item statuses. A non-complete ingestion exits with code 4 so CI cannot silently pass a partial profile.

## GitHub Actions

Run Actions → Steam Workshop profile ingestion → Run workflow and supply the repository path to a ModsConfig.xml. The workflow fetches the current public SteamDB, installs SteamCMD on the Ubuntu worker, downloads public Workshop items anonymously, runs analysis, and uploads JSON evidence as an artifact.

No Steam username, password, Steam Web API key, or user-supplied mod directory is required. The profile file and SteamDB are metadata inputs; actual mod files are fetched by the worker at run time.

## Important limits

- This stage downloads Workshop content; it does not install or launch the proprietary RimWorld game. Live startup, gameplay, and performance testing require a separate game-runtime image/workflow.
- Anonymous SteamCMD access is not guaranteed for every item. Private, removed, age/region-restricted, temporarily unavailable, or otherwise non-public items can fail. The workflow records the failure and fails closed.
- SteamDB package mappings can be stale or ambiguous. Every successful download is checked against its actual About.xml package ID.
- Workshop content is untrusted input. CI should run in an ephemeral worker with no secrets and limited permissions. Do not execute mod-provided binaries or scripts during ingestion.
- The workflow deliberately does not cache mutable Workshop item directories. A future cache must key entries by Workshop ID and verified content hash, and must still revalidate metadata.
- The public SteamDB is downloaded at workflow runtime. Its exact bytes and SHA-256 are recorded in the ingestion manifest to make later analyses auditable.
