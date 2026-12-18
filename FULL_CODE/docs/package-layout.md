# Submission package layout

The expected archive filename is `ZE26R25_R5.zip`.

The organiser's archive layout is a project root containing only:

```text
README.md                 # team-authored setup/run instructions
.gitignore
FULL_CODE/
submission/
  R5_predictions.csv
  R5_emerging_flags.csv
  detector_cmd.txt
```

An optional `LICENSE` may be included after licence review. Keep the project
documentation under `FULL_CODE/docs/`. Do not include the organiser's dataset,
models, reports, backups, virtual environment, `baseline/`,
`sample_submission/`, or the provided `evaluate.py` in the final archive.
Preserve the organiser README separately for reference; the development backup
is outside the package. `FULL_CODE/.streamlit/`
contains the project-local theme; launch Streamlit with the working directory
set to `FULL_CODE/` so the root archive does not need a `.streamlit/` folder.
