# Local rehearsal

Start the service using the Windows steps in README.md. The launcher creates two fictional schools. The web entry uses school-provisioned phone numbers and OTP, not seeded usernames and passwords. No phone mapping, SMS credentials or shared bypass code is distributed. Without those, the public snapshot can display the login form but cannot deliver a code. Do not enter a real pupil’s information or configure a live sender for a demo.

To exercise the authenticated paths without sending messages, run `python manage.py test` inside the configured environment. The tests use disposable records and simulate delivery or authenticate test users. `python manage.py test shoot.tests.ShootTests.test_selection_rejects_wrong_roll_without_writing` exercises the report-to-portrait selection path.

