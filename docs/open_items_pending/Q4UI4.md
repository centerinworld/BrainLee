# Q4UI4 — Q4 cost display

Q4 inventory remains visible in the recent-cost table. Q4 material cost stays
`—` until a separate validated quarterly derivation exists. The payload marks
that state with `material_cost_basis: "unavailable"`; the frontend renders
material cost only when the basis is `"quarterly"`.

The collector normalization proposed in earlier iterations is intentionally not
part of this change.
