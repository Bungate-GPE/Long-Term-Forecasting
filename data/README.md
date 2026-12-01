# Data

- `raw/` – source data exactly as obtained. Never edited by hand. Git-ignored.
- `processed/` – outputs of the data-loading pipeline. Reproducible from `raw/`. Git-ignored.
- `manifest.yaml` – tracked record of every dataset (source, retrieval date, checksum).

Only folder placeholders and the manifest are tracked in git. Document each source in
`docs/data_sources.md` before adding it.
