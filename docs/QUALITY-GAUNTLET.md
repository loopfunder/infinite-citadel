# Rung 2/3 Visual Quality Gauntlet — Infinite Citadel

Every new chamber (`p001` through `p030`) must pass both `desk-check` (including at least 2 embedded PBR textures) and the two-pass **Visual Quality Gauntlet** before submission:

1. **Realistic, Non-Pastel Architectural Materials (Hard Requirement):**
   - **Never use flat untextured colors or pastel/toy palettes** (no pastel mint, baby blue, candy pink, lavender, or chalky unweathered white plaster).
   - Build with **balanced, realistic palettes**: dressed dark ashlar stone and basalt (`#3e4044`), mossy weathered limestone (`#7a786d`), forged wrought iron (`#2b2d30`), oiled dark oak timber (`#4f3520`), patinated bronze and iron braziers (`#5d452b`), and warm amber torchlight emissives (`#e59238`).
   - Embed **Cycles-baked PBR textures** (`BaseColor` with ambient-occlusion grime in recesses and material variation, `Roughness` contrasting matte masonry `>= 0.65` against metal/glass `<= 0.30`, and `Normal` relief — zero external URIs).
2. **Real Architectural Craft & Proportions:**
   - Model playable dungeon chambers inside the `29 × 29 m` (`X, Z in [-14.5, +14.5] m`) footprint and `6–65 m` height envelope with grounded flagstones (`Y = 0.0 m`), clear north/south/east/west connecting archways, ribbed vaulting, columns, braziers, and carved masonry.
3. **Pass 1 — Build & 4-View Cycles Lookdev:**
   - Run `node tools/gauntlet-render.mjs parts/<id>` and `node tools/gauntlet-rubric.mjs parts/<id>` (target `>= 85/100`).
   - Inspect the 4-view Cycles renders (`golden_hour` preset, `AgX`).
4. **Critique & Pass 2 — Refine Before Submitting:**
   - Check all four views for floating parts, backward faces, chalky/pastel materials, plastic sheen, or blocky silhouettes.
   - Fix every flaw, deepen material weathering and contrast, re-render all four views, and confirm `node tools/desk-check/local.mjs parts/<id>` prints `ACCEPTED` before submitting.
