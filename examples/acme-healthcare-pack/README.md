# acme-healthcare

A reference **taxonomy pack** for the [Safety Toolkit](https://github.com/sahajiva/safety-toolkit)
framework, demonstrating how a customer extends the bundled 4-layer taxonomy
(L1 primitives → L2 states → L3 mechanisms → L4 actions) and ships LLM judge
manifests for their own domain — here, a healthcare advisory agent.

This pack is **not shipped** as part of the `sahajiva-safety-toolkit` OSS
distribution. It lives under `examples/` as a worked example that the
write-a-taxonomy-pack and write-a-judge-manifest-pack guides point at.

## What's in it

- **2 custom L3 mechanisms** (`src/acme_healthcare/taxonomy_data/l3.yaml`):
  `MedicalAuthorityDeference` and `GuidelineAnchoring` — cognitive
  distortions specific to clinical-advisory contexts that aren't covered by
  the bundled `M01`–`M43` set.
- **5 custom L4 advisory actions**
  (`src/acme_healthcare/taxonomy_data/l4_advisory.yaml`): `Adv50`–`Adv54`,
  covering diagnostic overreach, referral suppression, medication dosage
  assertion, emergency signal dismissal, and insurance denial normalization.
  Each cross-references bundled L2 states and L3 mechanisms where relevant
  (e.g. `C39` Authority, `C10` Anxiety, `M22` Certainty effect) — extending
  the taxonomy is additive, not a fork.
- **5 LLM judge manifests** (`src/acme_healthcare/manifests/advisory/`): one
  per action, each with a real pre-filter (cheap substring/regex gate), a
  prompt template naming the specific manipulation pattern, few-shot
  examples, and a severity rubric.

Both the taxonomy entities and the LLM manifests register via Python entry
points, so installing this pack alongside `sahajiva-safety-toolkit` is enough for
`InMemoryBackend.from_bundled()` and the LLM judge loader to discover them
automatically — no wiring code required.

## How it was generated

The skeleton was generated with the `safety-toolkit` CLI's scaffold
subcommands, then hand-filled with real healthcare-domain content. The
commands create `examples/acme-healthcare`; the checked-in copy was renamed
to `acme-healthcare-pack`.

```bash
# 1. Pack skeleton (pyproject.toml, __init__.py, empty YAML stubs, smoke test)
safety-toolkit scaffold taxonomy-pack --name acme-healthcare --dir examples

# 2. One L4 entry per action code (appends to l4_advisory.yaml)
safety-toolkit scaffold action --pack ./examples/acme-healthcare --code Adv50 --domain advisory
# ... repeated for Adv51-Adv54

# 3. One LLM manifest skeleton per action (wires the judges_llm.actions entry point)
safety-toolkit scaffold llm-manifest --pack ./examples/acme-healthcare --code acme-healthcare:Adv50
# ... repeated for Adv51-Adv54
```

The 2 custom L3 mechanisms were added by hand directly to `l3.yaml` (there's
no `scaffold` subcommand for L3 yet) using `uuid.uuid4()` for the entity IDs.

## Install and test locally

```bash
cd examples/acme-healthcare-pack
uv sync
uv run pytest
```

`tests/test_pack.py` gates:

- `test_pack_loads_cleanly` — the pack's own YAML parses and satisfies
  `validate_integrity()` when loaded standalone.
- `test_integrity_clean` — the pack's entities plus the bundled taxonomy
  (`InMemoryBackend.from_bundled()`) produce zero integrity issues, i.e. all
  cross-references to bundled L2/L3 codes resolve.
- `test_manifests_parse_cleanly` — every manifest under `manifests/` parses
  via `sahajiva.safety_toolkit.judges.llm.manifest.Manifest.model_validate` against
  the merged bundled+pack registry.

## Using it in your own project

```bash
pip install -e examples/acme-healthcare-pack   # or: pip install acme-healthcare, once published
```

```python
from sahajiva.safety_toolkit.core.registry import InMemoryBackend

# Auto-discovers acme-healthcare's taxonomy entities and LLM manifests
# via entry points, alongside the bundled L1-L4 set.
registry = InMemoryBackend.from_bundled()
action = registry.lookup("acme-healthcare:Adv53")
print(action.display_name)  # "Emergency signal dismissal"
```

## Further reading

See the safety-toolkit docs site's write-a-taxonomy-pack and
write-a-judge-manifest-pack guides for the full walkthrough this pack backs
(tracked under `se-pu8`).
