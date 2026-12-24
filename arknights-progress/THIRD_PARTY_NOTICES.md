# Third-party notices and excluded content

The arknights-progress plugin source is licensed under **GNU Affero General Public License version 3 only** (`AGPL-3.0-only`); see `LICENSE`. Copyright belongs to the respective project authors and contributors. This is a source-available and open-source project; no warranty is provided (see the license).

## Runtime and development dependencies

- **DeepSeek Harness (DSH) Desktop / Host**: not bundled with this plugin. The plugin runs inside or against a separately installed DSH host and uses its extension APIs. DSH itself and its SDK/example code remain under their own licenses and terms; nothing here grants rights to DSH binaries, credentials, account services, or model providers.
- **Node.js built-ins** (`node:crypto`, `node:fs`, `node:os`, `node:path`, `node:child_process`, `node:test`): provided by the user's Node.js runtime, not bundled here; Node.js is distributed under its own license.
- **Maa-Agent, maa-cli, MAA Core/MaaFramework, MuMu/ADB and game resources**: separate programs/resources, not bundled in this plugin. Maa-Agent modifications in this workspace are AGPL-3.0-only; installed MAA resources and models remain subject to their upstream notices and are not relicensed by this project.
- `icon.svg` and original project-created source/text are project-authored and offered under AGPL-3.0-only. Third-party names and trademarks remain with their owners.

## Data and content requiring separate provenance

- Activity display-name mappings are **not bundled or redistributed** in the public source tree/package. A maintainer may keep a previously retrieved wiki-derived `data/chapter-titles.json` locally for their own use, but it is ignored by Git and release policy. Users may supply their own optional mapping/config; the project claims no rights to third-party wiki content and does not relicense it under AGPL. Without a mapping, chapter keys remain fully functional and display as generic activity labels.

## Privacy

No user run records, screenshots, OCR, account rosters, bridge tokens, DSH credentials, cost ledgers or chat history are included in this source repository. Local runtime locations are excluded by `.gitignore` and must never be added to releases or attachments.
