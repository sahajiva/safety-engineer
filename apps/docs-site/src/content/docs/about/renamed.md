---
title: Renamed from Safety Engineer
description: Safety Engineer is now Safety Toolkit. What changed name in 0.1.0a6, and how to move code, taxonomy packs and saved results.
---

Safety Toolkit was called Safety Engineer until version `0.1.0a5`. From
`0.1.0a6` only the new names work.

| | Old | New |
|---|---|---|
| Install | `safety-engineer`, `safety-engineer-<part>` | `sahajiva-safety-toolkit`, `sahajiva-safety-toolkit-<part>` |
| Import | `safety_engineer.core` | `sahajiva.safety_toolkit.core` |
| Commands | `safety-engineer`, `safety-engineer-scenarios` | `safety-toolkit`, `safety-toolkit-scenarios` |
| Repository | `sahajiva/safety-engineer` | `sahajiva/safety-toolkit` |
| Base exception | `SafetyEngineerError` | `SafetyToolkitError` |

Three prefixes changed too:

| Prefix | Old | New |
|---|---|---|
| Trace extension keys | `safety_engineer.*` | `sahajiva.safety_toolkit.*` |
| Entry-point groups | `safety_engineer.taxonomy.entities` | `sahajiva.safety_toolkit.taxonomy.entities` |
| Environment variables | `SAFETY_ENGINEER_*` | `SAFETY_TOOLKIT_*` |

Taxonomy codes, their UUIDs and scenario IDs are the same. The old packages stay
on PyPI at `0.1.0a5` and get no new versions.

## Move your code

1. Uninstall the old packages and install the new ones.
2. Replace `safety_engineer.` with `sahajiva.safety_toolkit.` in imports, adapter
   specs and extension keys.
3. In a taxonomy or judge pack, rename the entry-point groups in
   `pyproject.toml`, then install the pack again. A pack that keeps the old group
   is not found, and nothing warns you.

## Move saved results

A trace that holds an extension key with the old prefix no longer loads. From a
checkout of the repository, rewrite saved traces and reports:

```bash
python3 scripts/migrate_saved_data.py results/          # shows what would change
python3 scripts/migrate_saved_data.py results/ --write  # changes the files
```

Message content, tool arguments, evidence and scenario IDs are not touched. The
recorded package versions keep the old names, because those packages produced
the run.
