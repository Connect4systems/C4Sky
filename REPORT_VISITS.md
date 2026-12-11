# Report visit tracking

Installation Report now uses the confirmed Employee team, Installation Manager
controls and time totals described in [TECHNICIAN_WORKFLOW.md](TECHNICIAN_WORKFLOW.md).
That document supersedes the Installation Report behavior described below.

Inspection Report shows a read-only visit section.
The Installation Manager first sets the report to Ordered and saves. Visit
captures automatically update On Way, In Progress and Finished; the manager
uses Submit after Finished to set the final Submitted status. See
[INSPECTION_REPORT.md](INSPECTION_REPORT.md) for the submission workflow.
After saving, technicians record these events in order:

1. بدء التحرك من الشركة — departure
2. الوصول لموقع العميل — arrival
3. الانتهاء من العمل — completion

Each action requests a fresh, high-accuracy browser location. When it succeeds,
the server captures its own date/time, the authenticated user, an active Employee
for that user/company when available, latitude, longitude, and accuracy in meters.
An Employee mapping is optional. The report displays the current user's three
timestamps, map links and accuracy, followed by the report's team visit history.
Different technicians have independent sequences on the same accessible report.

No Employee Checkin, attendance, checkout, or Project Attendance records are
created. The old Checkin/Project Attendance creation actions are removed from
Installation Note scripts. Existing HRMS records and their linking fields are
unchanged.

## Persistence and permissions

Captures live in the standalone Report Visit Log DocType, linked to the report
through a Dynamic Link. Capturing requires read and write access to a saved,
noncancelled report. Reading history requires read access to that report. Users
without write access see history without capture buttons. System Managers can
read the underlying logs; technicians view them through authorized report calls.

The POST capture endpoint accepts coordinates and an event, never a user-supplied
timestamp or technician identity. It checks coordinates and GPS accuracy, uses
the server clock/session, and enforces departure → arrival → completion. A report
row lock, current locking reads, and a unique event key prevent concurrent clicks
from overwriting or duplicating a user's event. Retrying a recorded event returns
the original capture.

Logs cannot be created through ordinary document APIs, edited, or renamed.
System Managers can delete Report Visit Log records through the standard Delete
action; a server hook rejects deletion by other roles, even if permission checks
are bypassed. Installation Visit Correction records remain protected against
deletion. Deleting a GPS log does not reset Installation Report technician times
or calculated hours; those are changed through audited manager corrections.
A server-only context permits insertion solely within the capture
endpoint; client flags cannot enable it. Legacy Inspection Report time values are
preserved, hidden, and no longer editable. They are not converted into GPS events.
New report time displays come only from captured logs and stay out of editable
report data, preventing one technician from overwriting another's times.

The browser needs location permission and a secure context such as HTTPS.
Permission denial, unsupported geolocation, timeouts, and failed captures leave
the event unrecorded and allow retrying. Device-reported coordinates and accuracy
are stored as reported; this feature does not attest to a device's physical GPS.

## Checks and deployment

Run `python -m unittest discover -s c4sky/tests`,
`node c4sky/tests/test_report_actions.js`, and
`node c4sky/tests/test_report_visits.js`.

Changes are local until deployed. On an isolated site, run
`bench --site <site> migrate`, `bench build --app c4sky`, and clear the site cache.
Validate both report forms using installer accounts on an actual mobile browser:
GPS success/denial, three sequential actions, a retry, two users, and concurrent
requests. Confirm server timestamps, read-only map/time display, and absence of
new HRMS attendance records before production deployment.

Frappe 15 skips `doctype_js` for custom DocTypes. Consequently, the two report
Client Script fixtures contain their report-specific source plus report_visits.js.
When changing these source files, update the corresponding Client Script fixture;
a regression check enforces that the packaged scripts exactly match the sources.
