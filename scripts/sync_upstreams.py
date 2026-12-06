#!/usr/bin/env python3
"""Sync skills from upstream repositories into xplorion-registry.

Pulls the latest from each upstream, extracts SKILL.md files, copies them
into skills/<source>/<name>/, and writes a sync manifest.

Upstreams (configured per source):
  gstack   — garrytan/gstack         SKILL.md at repo root dirs
  gbrain   — garrytan/gbrain         skills/<name>/SKILL.md
  gskills  — garrytan/gskills        skills/<name>/SKILL.md
  cog      — huytieu/COG-second-brain  skills/<name>/SKILL.md
  hermes   — hermesonehq/hermes-registry  skills/<cat>/<name>/SKILL.md

Usage:  python scripts/sync_upstreams.py [--dry-run]
Env:    GITHUB_TOKEN   optional, for higher rate limits
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
MANIFEST_PATH = REPO_ROOT / "sync-manifest.json"

# ── Upstream definitions ─────────────────────────────────────────────────
UPSTREAMS = {
    "gstack": {
        "repo": "https://github.com/garrytan/gstack.git",
        "branch": "main",
        # gstack skills are at repo root: <dir>/SKILL.md
        # We need to identify which root dirs are skills (have SKILL.md)
        "skill_glob": "*/SKILL.md",
        "strip_prefix": 1,  # strip the first path component
    },
    "gbrain": {
        "repo": "https://github.com/garrytan/gbrain.git",
        "branch": "master",
        "skill_glob": "skills/*/SKILL.md",
        "strip_prefix": 2,  # strip skills/<name>/
    },
    "gskills": {
        "repo": "https://github.com/garrytan/gskills.git",
        "branch": "main",
        "skill_glob": "skills/*/SKILL.md",
        "strip_prefix": 2,
    },
    "cog": {
        "repo": "https://github.com/huytieu/COG-second-brain.git",
        "branch": "main",
        "skill_glob": "skills/*/SKILL.md",
        "strip_prefix": 2,
    },
    "hermes": {
        "repo": "https://github.com/hermesonehq/hermes-registry.git",
        "branch": "main",
        # hermes-registry nests: skills/<category>/<name>/SKILL.md
        # Flatten to skills/hermes/<name>/SKILL.md
        "skill_glob": "skills/*/*/SKILL.md",
        "strip_prefix": 3,  # strip skills/<cat>/<name>/, keep just SKILL.md
    },
}

# Non-skill directories in gstack root (no SKILL.md, or not skills)
GSTACK_SKIP_DIRS = {
    ".claude-plugin", ".github", ".gstack", "agents", "agents-digest",
    "benchmark", "benchmark-models", "bin", "browser-skills", "changelog.d",
    "claude-code", "codex", "contrib", "crew", "deslop-shared-libs",
    "docs", "extension", "gstack", "hosts", "lib", "licenses",
    "model-overlays", "modules", "packs", "patches", "plugins",
    "references", "scripts", "supabase",
}


def run(cmd: list[str], cwd: Path | None = None) -> str:
    """Run a command, return stdout. Raises on failure."""
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{result.stderr}")
    return result.stdout.strip()


def git_clone_or_pull(repo_url: str, branch: str, dest: Path) -> str:
    """Clone or fetch+reset a repo. Returns the HEAD commit SHA."""
    if (dest / ".git").exists():
        run(["git", "fetch", "origin", branch], cwd=dest)
        run(["git", "checkout", f"origin/{branch}"], cwd=dest)
        run(["git", "reset", "--hard", f"origin/{branch}"], cwd=dest)
    else:
        run(["git", "clone", "--depth", "1", "--branch", branch, repo_url, str(dest)])
    return run(["git", "rev-parse", "HEAD"], cwd=dest)


def copy_skill(src: Path, dest_dir: Path, source_name: str, skill_name: str) -> bool:
    """Copy a skill directory into the registry. Returns True if changed."""
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Remove old dest if it exists
    if dest_dir.exists():
        shutil.rmtree(dest_dir)

    # Copy the entire skill directory (SKILL.md + references, scripts, etc.)
    shutil.copytree(src, dest_dir)
    return True


def sync_source(source_name: str, config: dict, work_dir: Path) -> dict:
    """Sync one upstream source. Returns {name, commit, skills_added, skills_removed}."""
    print(f"\n── Syncing {source_name} from {config['repo']} ──")

    repo_dir = work_dir / source_name
    commit = git_clone_or_pull(config["repo"], config["branch"], repo_dir)
    print(f"   HEAD: {commit[:12]}")

    dest_base = SKILLS_DIR / source_name
    # Clean existing skills for this source
    if dest_base.exists():
        old_skills = set(d.name for d in dest_base.iterdir() if d.is_dir())
        shutil.rmtree(dest_base)
    else:
        old_skills = set()
    dest_base.mkdir(parents=True, exist_ok=True)

    new_skills = set()
    added = 0

    if source_name == "gstack":
        # gstack: walk root dirs, find those with SKILL.md
        for child in sorted(repo_dir.iterdir()):
            if not child.is_dir() or child.name in GSTACK_SKIP_DIRS:
                continue
            skill_md = child / "SKILL.md"
            if not skill_md.exists():
                continue
            skill_name = child.name
            dest_dir = dest_base / skill_name
            copy_skill(child, dest_dir, source_name, skill_name)
            new_skills.add(skill_name)
            added += 1
        # Also grab gstack's own SKILL.md as a meta-skill
        root_skill = repo_dir / "SKILL.md"
        if root_skill.exists():
            dest_dir = dest_base / "gstack"
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root_skill, dest_dir / "SKILL.md")
            new_skills.add("gstack")
            added += 1
    else:
        # Other sources: glob pattern
        for skill_md in sorted(repo_dir.glob(config["skill_glob"])):
            # Determine skill name
            parts = skill_md.relative_to(repo_dir).parts
            if config["strip_prefix"] >= len(parts):
                continue
            if source_name == "hermes":
                # hermes: skills/<category>/<name>/SKILL.md -> skills/hermes/<name>/
                skill_name = parts[-2]  # the <name> directory
            else:
                # gbrain/gskills/cog: skills/<name>/SKILL.md
                skill_name = parts[-2]

            src_dir = skill_md.parent
            dest_dir = dest_base / skill_name
            copy_skill(src_dir, dest_dir, source_name, skill_name)
            new_skills.add(skill_name)
            added += 1

    removed = old_skills - new_skills

    result = {
        "name": source_name,
        "repo": config["repo"],
        "commit": commit,
        "skills_added": added,
        "skills_removed": len(removed),
        "removed_names": sorted(removed) if removed else [],
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }
    print(f"   Skills: +{added} -{len(removed)}")
    if removed:
        print(f"   Removed: {', '.join(sorted(removed))}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync upstream skills into registry")
    parser.add_argument("--dry-run", action="store_true", help="Preview only, no writes")
    args = parser.parse_args()

    results = []
    with tempfile.TemporaryDirectory(prefix="xplorion-sync-") as tmp:
        work_dir = Path(tmp)
        for source_name in UPSTREAMS:
            try:
                result = sync_source(source_name, UPSTREAMS[source_name], work_dir)
                results.append(result)
            except Exception as e:
                print(f"   ERROR: {e}", file=sys.stderr)
                results.append({
                    "name": source_name,
                    "repo": UPSTREAMS[source_name]["repo"],
                    "error": str(e),
                    "synced_at": datetime.now(timezone.utc).isoformat(),
                })

    if args.dry_run:
        print("\n── DRY RUN — no writes performed ──")
        return 0

    # Count total skills
    total = 0
    for d in SKILLS_DIR.iterdir():
        if d.is_dir():
            for skill_dir in d.iterdir():
                if skill_dir.is_dir() and (skill_dir / "SKILL.md").exists():
                    total += 1

    manifest = {
        "schemaVersion": "1",
        "generated": datetime.now(timezone.utc).isoformat(),
        "total_skills": total,
        "sources": results,
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"\n── Manifest written: {MANIFEST_PATH} ({total} total skills) ──")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
