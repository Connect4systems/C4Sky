# Installation technicians and visit hours

Installation Manager is the role that confirms teams, assigns technicians and
corrects visit statuses/timestamps. Projects Manager does not grant these actions.
Technicians must be active Employees in the report company, with separate enabled
user accounts carrying Installation User. The Employee search in the report team
and Technician Report uses this role filter. Non-manager technicians can search
only their own Employee record.

## Create, confirm and assign

Creating an Installation Report fetches unique Employees from the source
Installation Note's `installation_team_table`. The report retains its existing
`installation_team` child table (Payroll Employee Detail), labelled Technicians,
so existing employee/reward data is retained. The team can be reviewed in Draft.
The server also fetches the team when a new report is saved without any team rows.

Installation Manager presses Order on a saved report. The server validates all
employees, freezes the confirmed team, records Ordered At, sets Ordered status
and creates a Frappe assignment for each technician. Repeating Order is safe.
Only confirmed, currently assigned technicians can capture their own visits.

Manage > Manage Technicians changes an ordered team with a required reason.
Removed technicians remain in the table with Currently Assigned unchecked; their
timestamps, hours and GPS history remain. Their open assignments are closed and
further captures are rejected. Replacement employees receive assignments.
Employee user identity cannot be switched after it has been confirmed.

## Each employee's visit

| Action | Technician status | Server capture |
| --- | --- | --- |
| Team confirmed | Ordered | Assignment |
| Start moving from company | On Way | Departure timestamp and GPS |
| Arrive / start work on site | In Progress | Site Start timestamp and GPS |
| Finish work on site | Finished | Site Finish timestamp and GPS |

Every capture requires fresh browser geolocation, valid coordinates and accuracy.
Times come from the server. A report lock and unique employee/event keys prevent
duplicate events. GPS failure does not record an event. Each employee proceeds
independently, and completion closes only that employee's open assignment.
Assigned technicians may capture through the controlled endpoint even when they
do not have general write permission on the report.

| Time field (decimal hours) | Formula |
| --- | --- |
| Working Hours | Site Finish minus Site Start |
| Travel Time | Site Start minus Company Departure |
| Total Time | Site Finish minus Company Departure |

Example: 08:00 departure, 09:00 site start, 13:30 site finish gives 4.5 working
hours, 1 travel hour and 5.5 total hours. Return travel is not captured.
Missing milestones leave the corresponding report duration blank. Travel can be
calculated when site start is recorded; working/total hours require site finish.

The automatic overall status is Ordered until someone departs, On Way until
someone starts on site, In Progress until all currently assigned technicians
finish, then Finished. Other technicians' earlier events do not lower its status.

## Installation Note and Technician Report

The Installation Note's Installation Team Table shows Working Hours, Travel Time
and Total Time per Employee, summed across linked, ordered, noncancelled reports.
Retained historical technician rows are included, even after their assignment is
removed. Duplicate employee rows on a note receive totals only on the first row.
These calculated fields cannot be edited through ordinary document saves.
Newly assigned employees are added to the note's team table when needed.

The note also shows visit history, linked reports, effective timestamps and
original GPS map links. Every new installation GPS event links directly to its
Employee, Installation Report and Installation Note. The manager can see the
whole visit history; the history endpoint scopes other users to their own events.

Technician Report has one row per employee per ordered report, with employee,
Installation Note, Installation Report, visit date, status, current assignment,
departure/site start/site finish, the three time fields, an incomplete marker
and a manual correction marker. Standard filters are Technician, From/To Date,
Installation Note, Installation Report and Technician Status. Date filters use
the site start date, then departure date, then the scheduled report date.
Time columns have separate totals. Cancelled reports are excluded.

Installation Managers can view all technicians; Installation Users see their own
visit rows, including retained history. The report is available from both
installation workspaces and the Installation Report form.

## Manual corrections and audit

Manage > Correct Technician Visit lets Installation Managers change a technician's
effective status and timestamps, with a required reason. The server validates
Departure <= Site Start <= Site Finish and requires the milestones for the
selected status. Moving to an earlier status requires clearing later timestamps.
Durations, note totals and automatic report status are recalculated together.

Each correction retains previous/new values, reason, editor, time and both source
links in an immutable Installation Visit Correction document. Manage > Correction
History opens this history. Original Report Visit Log records are never changed.
A corrected timestamp does not invent a GPS capture. Clearing an event that
already has an original GPS capture does not allow a second physical capture;
an Installation Manager must correct its effective timestamp.

System Managers may delete Report Visit Log records using the standard Delete
action. Other roles cannot delete them. This removes the stored GPS event without
resetting Installation Report effective timestamps or hour totals. Installation
Visit Correction records remain protected against deletion.

Manage > Set Report Status can override the overall status with a reason. This
sets Manual Status Override and persists through subsequent captures. Choosing
Automatic restores calculation from technician statuses. Report status overrides
do not change individual visit times or hours.

## Deployment and validation

No production data has been changed by this implementation. Deploy the app code,
then run on a test site:

```sh
bench --site <site> migrate
bench build --app c4sky
bench --site <site> clear-cache
```

Numbered fixtures create the summary fields, immutable correction DocType,
manager permissions and packaged Client Scripts. The standard Technician Report
lives under `c4sky/c4sky/report/technician_report`. Existing Submitted statuses
remain supported for historical reports. Existing GPS captures are retained;
legacy captures are not automatically converted into employee working hours.
An Installation Manager can enter audited effective times after ordering an
existing report.

Local checks:

```sh
python -m unittest discover -s c4sky/tests
node c4sky/tests/test_report_actions.js
node c4sky/tests/test_report_visits.js
node c4sky/tests/test_installation_workflow.js
```

The local tests use Frappe/database stubs. Before production deployment, verify
the migration and assignment notifications on a Frappe/ERPNext/HRMS site, then
test two technician accounts on mobile browsers over HTTPS, GPS success/denial,
concurrent captures, manager corrections, submitted reports, team replacements,
note totals and Technician Report access/export. Attendance/Employee Checkin
records are not created by this workflow. Inspection Report keeps its separate
existing visit capture behavior.
