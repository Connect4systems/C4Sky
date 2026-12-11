# Installation configuration move to C4Sky

## Scope

This package moves Installation Note customizations and logic, Installation
Report, Customer Satisfaction Report and its customer-satisfaction Web Form
into C4Sky. The manifest lists 115 configuration records captured from
production on 2026-12-11, including one new item provenance field needed for
ERPNext compatibility. No business transaction records were exported.

Related fields, scoped permissions, scripts, the Install print format, saved
reports, installation dashboard/cards, workspaces, and the inactive workflow
and notification are included. Existing names, web form URL and configured
enabled/disabled states are preserved. The production-only order_type and
employee reward fields are included.

The custom Installation Report and Customer Satisfaction Report DocTypes keep
their names and custom status, with module ownership changed to C4Sky. The
standard Installation Note and child/employee DocTypes remain in ERPNext/HRMS.
Existing installation links on Attendance Request, Employee Checkin and
Timesheet are included as related fields.

Project Attendance and its geolocation script stay as existing site
dependencies and are not modified or imported by this package. Unused
Installation Team definitions, unrelated permissions, geocoding changes and CI
changes are excluded. Broader repairs and development are deferred until after
the move.

## Import and export

Frappe 15 imports the numbered JSON files in c4sky/fixtures in alphabetical
order. Roles and custom DocTypes precede custom fields, permissions and the
configuration that references them. Previous partial customization exports and
the duplicate number-card export were removed to avoid overwriting the complete
production snapshots.

To re-export reviewed changes to these exact records on a development site:

```sh
bench --site <development-site> execute c4sky.configuration.export_configuration
```

The manifest controls this scope and numbered import order. Add newly owned
records to it explicitly before exporting. Saved report filters, including
historical dates and company filters, are preserved.

## Necessary compatibility correction

Sales Order creation uses the source company and totals. ERPNext reserves native
Installation Note item prevdoc fields for Delivery Notes. Sales Order row IDs
are kept in a hidden sales_order_item field instead, with the Sales Order link
on the header. Native Delivery Note references remain empty for Sales Orders.
The unhooked Delivery Note helper still uses native Delivery Note references;
automatic Delivery Note creation remains disabled.

## Checks completed

Ten local tests passed for fixture completeness/order, production states,
module ownership, public web form route/settings, source item references,
checkbox behavior, totals, and Python syntax. The two included client scripts
passed Node syntax checks without execution. Python lint checks passed.

Read-only SSH inspection found /home/connect/frappe-bench with Frappe 15.88.0,
ERPNext 15.87.0 and HRMS 15.52.2. The prior partial migration was already in
clean C4Sky/Skyway server checkouts. Other custom app source files scanned had
no installation references. Standard field anchors were verified.

## Deployment status

Changes are prepared locally. No production source files, configuration,
database records or services were changed. A real Bench install/migrate and
web-form submission test still need to be performed in an isolated environment.

Before deployment, confirm which sites use the shared C4Sky checkout, capture
current commits and back up the skyway.live database and public/private files.
Validate a fresh install and an upgrade against a restored backup. Deploy only
the reviewed C4Sky changes, run bench --site skyway.live migrate, and clear the
site cache. Restart processes only as part of an approved deployment. Verify
existing notes/reports, related links, permissions, print format and public
web-form behavior. Keep test transactions on the isolated test site.

No business-record deletion patch is included. Keep the captured checkout and
backup available for rollback. Repairs and further development follow the move.
