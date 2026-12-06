# Xplorion Registry

Unified skill catalog for XPLORION OS — powers the skill galleries in
XPLORION Solo, Paperclip, and Claude Desktop from a single source of truth.

Skills are synced daily from upstream repositories and indexed into
`index.json`, consumed directly by the Xplorion Solo desktop app
(Hermes-compatible registry format).

## Sources

| Source | Upstream | Skills |
|--------|----------|--------|
| `gstack/` | [garrytan/gstack](https://github.com/garrytan/gstack) | Review, QA, Ship, Office Hours, … |
| `gbrain/` | [garrytan/gbrain](https://github.com/garrytan/gbrain) | Capture, Brain Ingest, Citation Fixer, … |
| `gskills/` | [garrytan/gskills](https://github.com/garrytan/gskills) | 127 curated skills |
| `cog/` | [huytieu/COG-second-brain](https://github.com/huytieu/COG-second-brain) | Daily Brief, Write-a-Post, Plan, … |
| `hermes/` | [hermesonehq/hermes-registry](https://github.com/hermesonehq/hermes-registry) | Community skills |
| `xplorion/` | Xplorion originals | Custom skills |

## How It Works

```
Daily GitHub Action
───────────────────
1. Clone/fetch each upstream
2. Extract SKILL.md files → skills/<source>/<name>/
3. Generate index.json + categories.json
4. Commit + push
         │
   ┌─────┼─────────┬──────────────┐
   ▼     ▼         ▼              ▼
 Solo  Paperclip  Claude    npx skills add
```

## Structure

```
xplorion-registry/
├── skills/                  ← synced skills (one dir per source)
│   ├── gstack/
│   ├── gbrain/
│   ├── gskills/
│   ├── cog/
│   ├── hermes/
│   └── xplorion/
├── scripts/
│   ├── sync_upstreams.py    ← pulls from upstream repos
│   ├── build_index.py       ← generates index.json
│   └── _common.py           ← shared helpers
├── index.json               ← GENERATED — machine-readable catalog
├── categories.json          ← GENERATED — taxonomy
├── sync-manifest.json       ← GENERATED — last sync audit
└── .github/workflows/
    └── sync-upstreams.yml   ← daily sync action
```

## Consuming

**XPLORION Solo:** Set registry URL to this repo. Gallery + install work natively.

**Paperclip:** Add as `github` source. Auto-updates on agent runs.

**Claude Desktop / Codex / CLI:**
```bash
npx skills add llannan/xplorion-registry
```

## Manual Sync

```bash
pip install -r requirements.txt
python scripts/sync_upstreams.py
python scripts/build_index.py
```
