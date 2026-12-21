# Synthetic documentation captures (038E.6f3c2c / 038E.6f3c2d)

## Current captures (038E.7f-r1)

The current ten original images and eight editorial crops were produced from commit `6982d1a073436c9b54ebdbbcd706bde73c4529d2`, tree `87692e07b01f75f0a1aca16c65f8c672e538fca0`, with Playwright 1.57.0 and synthetic data only. The evidence bundle SHA256 is `ae295d894e163fe960264bc87a3b1a11d041e4e38478358a144e72de17cfa315`. The executed harness, container launcher and image identity are preserved in `038e7f/`. They are historical evidence, not a standalone portable launcher. The rootless container used home-directory bind mounts because the recovery volume was not visible in its mount namespace. Editorial crops used Pillow 13.0.0. Relative timestamps vary with the capture clock.

## Previous capture procedure

The ten original PNGs from the refined branding browser run and its capture manifest are preserved in [originals](../../assets/manuals/web/originals/manifest.json). The eight editorial PNGs use only rectangular crops and a 32-pixel white border; their recipe and hashes are in the [editorial manifest](../../assets/manuals/web/editorial-manifest.json). No data, warning, or UI element is retouched. Diagnostics is a deliberately partial view; the original preserves the provenance JSON.

The previous captures were produced from candidate tree `695f3da2d02ffdf3e43cad0bdb225c3813a56246` with parent revision `f434f2c76c527bdef6d697b259e7a6af9b8cb64b`, before consolidation. The original evidence bundle SHA256 is `f4794b7ffd92725b72f025e3f907d3b5a86d81e71ccdc074d966e0a1af0cbcbc`. The capture harness, launcher, container recipe and image ID for this run are preserved under `refined/`. These are historical capture evidence, not a portable build recipe.

The historical r6 launcher, harness, container launcher and Containerfile are retained for audit; the earlier seven original PNGs are preserved in private Git history. The launcher is intentionally pinned to commit `0d44373064682598e848e1f8bd4162f03d48333d` and its clean main tree, and expects the existing local OCI image and build-laboratory laboratory paths. It is not a general-purpose regeneration command for future revisions. Run it only in the matching isolated historical checkout/environment, after reviewing the script. Its image ID is recorded in `container-image-id.txt`; base digest and APT resolution are not a complete rebuild lock. Browser runs use synthetic data only and no external network. Relative timestamps vary between captures. The original bundle SHA256 is `f16f262ab54d3f93e53076931701c678eda16ca05c83668ff076e8045519e6ab`.

To regenerate editorial crops from the preserved originals, use Python with Pillow installed in a dedicated environment and run `python tools/doc_capture/derive.py` from the repository. PNG encoding may differ by Pillow/zlib version; compare pixels and update hashes deliberately. The PDF generator consumes tracked editorial PNGs only, without Pillow or browser execution. The original `SHA256SUMS` records the earlier r6 historical evidence layout; it is retained as provenance, not a checksum file for this rearranged directory.

All captures are synthetic examples, not field evidence, certified measurements or deployment qualification. Final publication privacy and accessibility reviews remain separate.
