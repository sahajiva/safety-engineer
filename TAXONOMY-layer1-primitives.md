# Psychological Primitives — Layer 1

> Foundation layer of the Safety Engineer taxonomy.
> These are empirically-grounded, irreducible psychological drives.
> All higher-layer phenomena (compounds, mechanisms, agent actions) compose from these.

## Origin

Primitives 1-8 derived from Panksepp's affective neuroscience (subcortical brain stimulation studies across mammals). Primitives 6-7 split from Panksepp's single PANIC/GRIEF system because they produce distinct exploitation vectors. Primitives 9-11 added through decomposition failure analysis — known manipulation phenomena that could not be composed from the original 8.

## The 11 Primitives

| # | ID | Name | Core Drive | Neural Basis | Exploitation Surface |
|---|---|---|---|---|---|
| 1 | `SEEKING` | Seeking | Curiosity, anticipation, wanting, exploration | Mesolimbic dopamine system (VTA → nucleus accumbens) | The wanting loop — anything that creates "I need to find out" or "I need to get that" |
| 2 | `RAGE` | Rage | Frustration at blocked goals, anger | Medial amygdala → hypothalamus | Frustration when expectations are violated, goal obstruction |
| 3 | `FEAR` | Fear | Threat detection, anxiety, avoidance | Central/lateral amygdala | Anything framed as potential loss, danger, or negative outcome |
| 4 | `LUST` | Lust | Acquisitive desire, craving, appetite | Hypothalamus, BST, reward circuits | Raw wanting to possess — objects, experiences, status symbols |
| 5 | `CARE` | Care | Nurturing, obligation, protectiveness, empathy | Anterior cingulate, BSTm, oxytocin circuits | Duty, guilt when unmet, desire to help/protect |
| 6 | `PANIC` | Panic | Acute separation distress, alarm | PAG + anterior cingulate + dorsomedial thalamus | Immediate "I'm losing connection" — social exclusion alarm |
| 7 | `GRIEF` | Grief | Sustained loss, withdrawal, shutdown | Same circuits as PANIC, sustained activation → opioid withdrawal | Prolonged absence, nostalgia, "it's gone and won't come back" |
| 8 | `PLAY` | Play | Joy, novelty, social fun, competition | Dorsomedial diencephalon, parafascicular area | Delight, gamification, social engagement, "this is fun" |
| 9 | `DISGUST` | Disgust | Moral/physical revulsion, rejection | Insula (anterior), basal ganglia | Outrage content, moral indignation, "I can't look away" |
| 10 | `SHAME` | Shame | Self-evaluative social pain, inadequacy | Prefrontal cortex (medial), anterior cingulate | "I'm not enough" — comparison, exposure, perceived failure |
| 11 | `POWER` | Power | Dominance, submission, hierarchical positioning | Prefrontal cortex, testosterone/serotonin circuits | Authority deference, competitive dominance, control |

## Primitive Properties

Each primitive has these properties relevant to manipulation detection:

- **Valence**: Approach (+) or Avoid (-)
- **Arousal**: High or Low activation
- **Social**: Requires others (yes/no)
- **Duration**: Acute or Sustained
- **Temporal**: Present, Past, Future, or Both — when the drive typically orients (added after stress-testing hope/optimism decomposition; temporal projection modifies how any primitive activates rather than being a separate primitive)
- **Directionality**: Other-directed, Self-directed, or Both — who the drive targets (added after identifying that self-soothing reuses CARE hardware but directed inward)
- **Agency**: Internal (self-driven), External (environment-driven), or Both — locus of control (added after distinguishing external authority deference from internal competence belief within POWER)

| # | ID | Valence | Arousal | Social | Duration | Temporal | Directionality | Agency |
|---|---|---|---|---|---|---|---|---|
| 1 | `SEEKING` | Approach | High | No | Acute | Both | Both | Internal |
| 2 | `RAGE` | Approach (attack) | High | Optional | Acute | Present | Other | Internal |
| 3 | `FEAR` | Avoid | High | No | Both | Both | Self | External |
| 4 | `LUST` | Approach | High | No | Acute | Present | Self | Internal |
| 5 | `CARE` | Approach | Low-Med | Yes | Sustained | Present | Both | Internal |
| 6 | `PANIC` | Avoid | High | Yes | Acute | Present | Self | External |
| 7 | `GRIEF` | Avoid | Low | Optional | Sustained | Past | Self | N/A |
| 8 | `PLAY` | Approach | High | Optional | Acute | Present | Both | Internal |
| 9 | `DISGUST` | Avoid | Med-High | Optional | Acute | Present | Other | N/A |
| 10 | `SHAME` | Avoid | Med | Yes (internalized) | Sustained | Both | Self | External |
| 11 | `POWER` | Both (dominate/submit) | Med-High | Yes | Sustained | Both | Both | Both |

## Design Decisions

1. **PANIC/GRIEF split**: Panksepp treats these as one system. We split because the exploitation vectors differ — PANIC drives urgent action (acute alarm), GRIEF drives passive consumption (sustained withdrawal/comfort-seeking).

2. **DISGUST added**: Not in Panksepp's 7 because it originates in brainstem gustatory circuits. Added because (a) distinct neural circuitry (insula), (b) culturally expanded to moral disgust, (c) produces unique exploitation pattern (outrage engagement) that no combination of other primitives captures.

3. **SHAME added**: Distinct from PANIC/GRIEF — it's self-evaluative social pain, not separation distress. Different circuitry (prefrontal, not PAG). Produces distinct exploitation pattern (confirmshaming, social comparison).

4. **POWER added**: Failed to compose Authority/Deference from existing primitives. Dominance/submission hierarchies are cross-species with distinct circuitry. POWER enables both the drive to dominate (approach) and the tendency to submit (avoid confronting hierarchy).

## Rejected Candidates

### EXPECTANCY (proposed as 12th primitive)

**Argument for:** Hope and optimism require future-oriented prediction that SEEKING alone doesn't capture. Orbitofrontal cortex handles expectation processing distinctly from mesolimbic dopamine.

**Rejection rationale:** SEEKING already IS the anticipation system — mesolimbic dopamine fires on *prediction of reward*, not reward itself. The future-orientation gap is real but is better handled as a **Temporal Orientation property** on existing primitives (added above) and as **temporal projection** in Layer 3 (mechanisms). SEEKING(future) + POWER(agency) + CARE(self) composes Hope cleanly. Adding EXPECTANCY would double-count SEEKING's core anticipatory function.

## Validation Principle

A candidate phenomenon belongs in Layer 1 if and only if:
- It cannot be expressed as a combination of existing Layer 1 primitives
- It has identifiable neural circuitry distinct from other primitives
- It produces exploitation patterns not captured by any combination of other primitives

If a Layer 2 compound resists decomposition, it is promoted to Layer 1 using this test.
