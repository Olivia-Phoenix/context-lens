# Docs

User-facing and reference documentation is written in LaTeX and built to PDF.

| Source | Output | Role |
|---|---|---|
| `user-guide.tex` | `user-guide.pdf` | End-user guide for the viewer and CLI. |
| `templates/preamble.tex` | - | Shared packages, layout, and macros. |
| `templates/userguide.tex` | `templates/userguide.pdf` | Skeleton for new user guides. |
| `build.ps1` | - | Builds every document (or checks PDFs with `-Check`). |

Build everything from the repository root:

```powershell
.\docs\build.ps1
```

Check that every committed PDF is current:

```powershell
.\docs\build.ps1 -Check
```

## Rule

User-facing documentation is LaTeX first: start a new guide by copying
`templates/userguide.tex`, input `templates/preamble.tex`, and build with
`.\docs\build.ps1`. Do not add hand-maintained Markdown user guides; any
Markdown or HTML rendering is generated from the LaTeX source.
