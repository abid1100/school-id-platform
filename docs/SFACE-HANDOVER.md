# Local studio handover
From the project folder double-click `Start SFace Studio.cmd`. On a new workstation install the pinned requirements-studio-vision.txt in the project .venv, provide local model_assets/opencv/{yunet,sface}.onnx from the OpenCV Zoo and a Python build with Tk. No NIM, AuraFace, SMS token, image upload or face gallery is used by this tool.

1. Use one authorized class/camera session per folder; confirm filenames follow capture order. Do not mix retake folders or classes. Rehearse with `photo-eval/rehearsal-images`.
2. Review the actual portraits. Sets are adjacent-take suggestions, not roster IDs. Select a frame and split/merge before it if incorrect. Unreadable or multi-face frames remain held.
3. Export reviewed sets to a new **private** JSON. It contains filenames and hashes; it is not the backend upload. Keep locally according to school retention policy.
4. Export a separate **timing manifest**, entering the measured camera offset. Enter the session number from the studio page. Upload only this opaque ID/time/candidate-set JSON to the matching ended session on the web studio page. Do not reuse a manifest across sessions. Tied, missing or low-resolution timestamps, duplicate image content and held portraits do not get a usable time. A successful candidate report is not print permission.

## Staging and launch limits
`config.staging` requires DJANGO_SECRET_KEY, SCHOOL_PUBLIC_HOST and PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD. Use managed TLS for DB and the public hostname; install the trusted PostgreSQL CA on the host. Serve static files from collectstatic via the ingress; isolate the app behind it. Only set SCHOOL_TRUST_TLS_PROXY=1 if the ingress overwrites forwarded-proto and clients cannot directly reach the app. Run migrate and check --deploy with --settings=config.staging. Do not run seed_demo or Django runserver on public staging. No domain, server, subscription, live payment or SMS delivery was provisioned here.

Launch requires a real staging request/restore drill, verified school-phone onboarding and SMS delivery with abuse limits, provider payment reconciliation, controlled real-world review and physical duplex/stock acceptance. Keep actual pupil data off test systems. Do not use candidate sets as a basis for releasing cards.
