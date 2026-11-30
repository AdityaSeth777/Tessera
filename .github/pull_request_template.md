## What and why

<!-- What does this change, and what problem does it solve? Link the issue if there is one. -->

## How it was checked

<!-- Tests added or run. For UI changes, add a screenshot or a short recording. For color or HDR changes, say which viewers and which kind of screen (SDR or HDR) you checked the output on. -->

## Checklist

- [ ] `python -m pytest` passes
- [ ] Nothing sends media or data off the machine
- [ ] Placement math changed in both `layout.js` and `render.py`, or not touched
- [ ] Mac app checked (`macapp/verify.sh` on a fresh build) if `macapp/` or code bundled in the app changed
- [ ] Line added under **Unreleased** in `CHANGELOG.md`
