---
trigger: always_on
description: "Keep code consistent with the thesis: use stated values as written, read assumed values from config, never invent facts or sources."
---

# Thesis fidelity

- The thesis (`docs/THESIS_MAPPING.md` links each section to this repo) is authoritative. If code and thesis disagree, do not silently pick one: fix the code if the thesis is right, otherwise add an entry to `docs/OPEN_QUESTIONS.md` section B.
- Values listed in `contracts/assumptions.yaml` (note split, Jaccard 0.8, bcrypt cost 12, token lifetimes, lockout, seeds 42/43/44, timeouts, Peak milk figures, stockout rule) are **assumed**. Use them exactly as written, load them from config or env, and never change their value. Only Jesse confirms them.
- Measures and success criteria (Table 3.13) are fixed before experiments. Do not add, drop or redefine a metric after seeing results.
- Do not invent facts about Miva Open University, datasets, citations or results. Cite only what is in the thesis or verified from a primary source. Report unfavourable results as they are.
- Scope: English, Nigerian Pidgin and mixed notes only. Do not add other languages, voice, or messaging channels.
- Illustrative numbers in the thesis (₦30,000 per carton, ₦12,000 per carton) are test vectors, not product data.
