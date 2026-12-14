# Student Tracking System – Roadmap

## Phase 1 (built in this zip)
Login (admin/teacher roles), Dashboard, Student CRUD + search + CSV export, Daily attendance, Marks entry, Audit log, Auto data cleanup.

## Parent portal (added)
Admin creates a parent login linked to child roll numbers. Parent sees today's status, monthly days present/absent, % and a day-by-day view. Parents can access nothing else.

## Absence alerts (added)
Same-day SMS/WhatsApp to parent when attendance is saved as absent; alert log kept 180 days then auto-deleted.

## Phase 2 (next features)
Fee tracking, report cards (PDF), parent portal, SMS/WhatsApp alerts for absence, timetable, homework, notices, bulk CSV import, charts, Hindi/English toggle.

## Phase 3
Teacher/class assignment, leave requests, library, transport, backups to cloud, PostgreSQL, Docker deployment.

## Data to KEEP
Student profile (while enrolled), attendance & marks (during enrolment + 1 year after leaving), fee records (7 years, for accounts).

## Data to DELETE
Audit log: after 180 days (automatic). Students moved to trash: permanently deleted after 365 days (automatic). Session data on logout. Temporary exports: delete after download.

## Privacy
Store only what is needed, hash passwords, restrict delete to admin, take regular backups.
