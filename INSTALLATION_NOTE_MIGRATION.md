# Installation Note migration

C4Sky now owns the Installation Note and Installation Note Item customizations,
the installation team employee child-table fields, the Sales Order automatic
creation checkbox, and the Attendance Request link. It provides the Open
Installation Note number card on the Installation Monitoring dashboard.

Install C4Sky on the existing site before deploying the matching Skyway removals,
then run `bench --site <site> migrate` with both updated apps present. Back up the
site first. ERPNext and HRMS are required. Existing documents and custom field
names are preserved; no data deletion patch is included.

Sales Order submission creates a draft Installation Note when the checkbox is
enabled. Items reference the Sales Order and its actual item rows. This corrects
the former reference to an undefined Delivery Note. Delivery Note automatic
creation remains disabled; the legacy helper is available but has no hook.

The shared Monitoring dashboard stays in Skyway; its Installation Note card is
provided by C4Sky's separate Installation Monitoring dashboard.

The default print format setting still references `Install`, which was absent
from both repositories. Verify that format exists on the target site. Check
database-only Client Script and Server Script records before deployment; no
exported records or related JavaScript were found in either repository.

Local verification covered Python syntax, JSON parsing, customization transfer,
checkbox behavior, copied item values, source references, and hook registration
with a mocked Frappe module. Live bench migration and UI checks remain required.
