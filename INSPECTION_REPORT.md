# Inspection Report

Installation Notes with Order Type `معاينة` expose **Create → Inspection Report**.
Notes with Order Type `تركيبات` or `صيانة` expose **Create → Installation Report**.
The note must be saved and not cancelled. Users must have create permission for
the target report. Save rules also enforce the source note's order type and read
permission, including reports created directly or through the API.

Selecting `صيانة` adds Item `Maint1`; selecting `تركيبات` adds Item `S1`, with
quantity 1 for a new service row. Switching between these types reuses an
unlinked service row. Other items and rows linked to sales/delivery documents or
serial numbers are preserved. Saving applies the same defaults for API-created
notes and recalculates quantities and amounts. New service rows start with rate
0; existing quantities and rates are retained when switching service codes.

Items are optional for `معاينة`. A narrow Installation Note controller override
skips only ERPNext's empty-table check for that order type. Other standard
validations remain active, and any item rows supplied must still be valid.
Creating an inspection uses a mapped document so its Installation Note link,
inspection type and customer details are populated before opening the form.
Creation also copies unique Employees from the Installation Note's Installation
Team Table into Inspection Report's Technicians table. Direct creation and empty
Draft reports fetch the same team; existing technician rows and signatures are
preserved when refreshing source details.

Inspection Report fetches the customer, customer name, mobile from
`Customer.رقم_الموبيل`, address and company. Its read-only inspection type comes
from `Installation Note.custom_insptype`. Select the inspection type on the note
before creating the report. A saved inspection cannot switch source notes or
inspection types; create another report to preserve the existing inspection.

## Template mapping

| Inspection type | Source | Fields |
| --- | --- | --- |
| بوابات | تقرير عمل بوابة.xlsx and محضر لعمل معاينااات 2024.pdf | Item, type/model, quantity, execution status, notes |
| انظمة مراقبة | معاينة كاميرات.pdf | HD/IP cameras, indoor/outdoor, quantities, DVR/NVR, network responsibility, cable type/unit/quantity, accessory type/size/quantity |
| شاتر | معاينة شاتر.pdf | Item, operation, internal/external box, length/width in cm, sheet type, color, جلسات, quantity, notes |
| اخري | محضر لعمل معاينااات 2024.pdf | General category, item description, type/model, quantity, notes |

Visit times now come from report-specific GPS captures; see [REPORT_VISITS.md](REPORT_VISITS.md).
Technician signatures/incentives, manager signature and customer receipt signature
follow the common fields in the supplied forms. Multiple
technicians can be entered instead of limiting the form to four signature slots.
The ambiguous `جلسات` label is retained as free text pending a precise definition.
Models, sizes and unusual specifications stay free text. Dropdowns include other
choices and accompanying details where applicable; suggested colors, operation
types and general categories can be adjusted through Customize Form.

Each table shows a small set of summary columns. Inline grid editing is disabled
so technicians open a row to edit its fields together on a mobile device. Only
tables for the selected inspection type are shown. Saving rows belonging to a
different type is rejected, as are negative quantities, dimensions and incentives.

Installation Users can create and edit their own inspections. Installation
Managers, Operation, Accounts Users and System Managers can create and edit
inspections. Existing Installation Report permissions remain unchanged.

## Validation and deployment

Inspection Report is submittable. An Installation Manager selects Ordered in
the Status field and saves before visits begin. Each GPS departure updates the
report to On Way; arrival updates it to In Progress. When all listed technician
Employees have recorded completion, the status becomes Finished. If no team is
listed, completion is calculated across the users who have recorded a visit.
Only listed technicians may capture when a team is specified. Each capture
reloads the form so its status badge reflects the saved status.

The Installation Manager then uses the standard Submit action to finalize the
Finished inspection. Submission sets status to Submitted and docstatus to 1.
Other roles cannot submit, and submission before Finished is rejected by the
server. Submitted inspections cannot capture more visits. Technician users
cannot manually change the operational status. Existing Arabic statuses are
converted to their equivalent English values when saved.

The form also exposes an explicit Order button for Installation Managers. It
saves pending changes, sets Ordered on the server and reloads the report. The
header shows the operational status, and Save remains the primary action until
Finished. Visit action buttons load even when a customized layout omits the
visit-history HTML field.

Run the Python checks with `python -m unittest discover -s c4sky/tests` and the
client behavior checks with `node c4sky/tests/test_report_actions.js`.

This change is prepared locally. On an isolated Frappe 15 site, run
`bench --site <site> migrate` and `bench build --app c4sky`, then clear the site
cache. Numbered fixtures create the inspection DocTypes, selector and report
Client Scripts; app hooks provide the Installation Note script and server validation.
Verify all four inspection types
using an installer account on an actual phone, including row editing and
signatures, before production deployment. Existing reports remain readable;
saving an Installation Report now requires a linked installation/maintenance
note, so legacy reports with another or missing order type need source correction.
