# Documentation

The documentation site is built with DocFX. Install DocFX, then run
`docfx docs/docfx.json` from the repository root. The output is `docs/_site/`.
Update `toc.yml` when a page moves, and use this repository's pinned Git
source in examples. To enable deployment, configure GitHub Pages to use
GitHub Actions and set the repository variable `DOCS_PAGES_ENABLED` to `true`.
