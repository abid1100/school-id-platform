# School ID Card Platform

A local rehearsal system for school ID issuance. Families submit card details, teachers reconcile rolls, photographers record an ordered shoot, and a Windows studio operator reviews portraits before selecting a candidate for a roll. **Candidate selection works; approved card production is not implemented.** Use fictional records only.

## What works

| Component | Implemented scope |
|---|---|
| Family and school web screens | School-linked phone sign-in with simulated OTP; versioned ID form; guardian links; teacher and vice-principal roster workflows. |
| Capture and studio | Timestamped capture events, roster snapshots, EXIF intake, local YuNet detection and SFace comparison of adjacent takes, operator split/merge and held-frame review. This is not identity lookup. |
| School backend | Tenant-scoped assignments, orders and cash receipts, session-bound manifest upload, timing/appearance conflict reports and candidate selection. |
| Candidate safeguard | Selecting a roll-1 frame for roll 2 returns HTTP 409 without saving a record. Retrying the valid selection leaves one row bound to the image SHA-256. |
| Supporting tools | Local Windows WPF review viewer, synthetic payment and print-calibration labs, PostgreSQL verification and test harnesses. |

**Not shipped:** approval of an exact portrait + form revision, invalidation of old approvals and generation of the final approved card PDF. The calibration PDF generator is not that workflow. Real SMS, reconciled hosted payments, deployed staging, school acceptance and physical printer validation are also outside this snapshot.

## Run the web rehearsal (Windows PowerShell)

From the extracted repository root, with Python 3.11 installed:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\start-demo.cmd
```

Open http://127.0.0.1:8000/ . The launcher migrates a new local SQLite database and seeds fictional schools. Stop it with Ctrl+C. See `LOCAL_DEMO.md` for the OTP limitation and how to exercise authenticated workflows without a live SMS sender. No shared staff password, production database or school records ship with the repository. Do not expose the development server publicly.

## Optional: Windows portrait studio

Install `requirements-studio-vision.txt` into the same environment and use a Python installation with Tk. Obtain the model files from the [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) and [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) model directories, review their terms, and place the actual ONNX binaries (not Git LFS pointers) at `model_assets/opencv/yunet.onnx` and `model_assets/opencv/sface.onnx`. Launch `Start SFace Studio.cmd`. No cloud vision key is needed. See `docs/SFACE-HANDOVER.md`. Bring your own authorized synthetic test portraits; the evaluation images and model weights are not redistributed.

## Tests and layout

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-postgres.txt -r requirements-studio-vision.txt
.\.venv\Scripts\python.exe manage.py test
```

Local PostgreSQL verification instructions: `docs/POSTGRES_LOCAL.md`. Fixture- or database-specific tests may skip when their prerequisites are absent. Specialist QA scripts may require additional tooling (Edge/Playwright, PDF tooling, or optional experimental recognition models); these aren't web runtime dependencies.

- `portal/`, `schooldesk/`, `roster/`: authentication, school forms and enrolment.
- `shoot/`, `shootmatch/`, `studio_import/`, `studio_desktop/`: shoot recording, frame matching and local review tools.
- `operations/`, `orders/`, `printjobs/`: assignments, receipts and candidate portrait persistence.
- `config/`, `templates/`, `static/`: Django settings, routing and web UI.
- `qa/`, `qa_pg/`: integration, calibration and rehearsal tooling. `migrations/` inside each app contains the database schema history.

This is a source distribution. Runtime databases, keys, student imagery, hosted inference experiments, generated QA evidence, build artifacts and developer environments are intentionally omitted. Do not commit them later.
