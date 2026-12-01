# Retire OpenSpec; product memory lives in `docs/records/spec.md`

Decided: 2026-12-01
Because: the daridev phases read one `docs/records/spec.md`, while OpenSpec held the same truth in 16 capability files, 11 archived changes and 10 generated agent shims — every phase had to reconcile two memories.
Alternatives: keep both (drift, every story edited in two places); keep OpenSpec alone (the daridev phases cannot read it); export the specs to plain docs and keep the tooling (still two sources plus a CLI dependency).
Consequence: `openspec` is not a project dependency, the 16 specs are 75 bullets under `## <capability>`, and the 165 scenarios live only at `0b7c971`. New behavior gets one bullet through `pair`, never a change folder.
