app_name = "c4sky"
app_title = "C4Sky"
app_publisher = "connect4systems"
app_description = "Installation Team Management"
app_email = "info@connect4systems.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "c4sky",
# 		"logo": "/assets/c4sky/logo.png",
# 		"title": "C4Sky",
# 		"route": "/c4sky",
# 		"has_permission": "c4sky.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/c4sky/css/c4sky.css"
# app_include_js = "/assets/c4sky/js/c4sky.js"

# include js, css files in header of web template
# web_include_css = "/assets/c4sky/css/c4sky.css"
# web_include_js = "/assets/c4sky/js/c4sky.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "c4sky/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "c4sky/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "c4sky.utils.jinja_methods",
# 	"filters": "c4sky.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "c4sky.install.before_install"
# after_install = "c4sky.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "c4sky.uninstall.before_uninstall"
# after_uninstall = "c4sky.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "c4sky.utils.before_app_install"
# after_app_install = "c4sky.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "c4sky.utils.before_app_uninstall"
# after_app_uninstall = "c4sky.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "c4sky.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"c4sky.tasks.all"
# 	],
# 	"daily": [
# 		"c4sky.tasks.daily"
# 	],
# 	"hourly": [
# 		"c4sky.tasks.hourly"
# 	],
# 	"weekly": [
# 		"c4sky.tasks.weekly"
# 	],
# 	"monthly": [
# 		"c4sky.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "c4sky.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "c4sky.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "c4sky.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["c4sky.utils.before_request"]
# after_request = ["c4sky.utils.after_request"]

# Job Events
# ----------
# before_job = ["c4sky.utils.before_job"]
# after_job = ["c4sky.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"c4sky.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }


# Installation configuration is synced from numbered fixtures in dependency order.
# Use c4sky.configuration.export_configuration to retain that order when re-exporting.
# Installation Note automatic creation.
required_apps = ["erpnext", "hrms"]
doc_events = {
    "Customer Satisfaction Report": {
        "before_insert": "c4sky.customer_survey.protect_report_insert",
        "after_insert": "c4sky.whatsapp.messaging.on_survey_response",
    },
    "Sales Order": {"on_submit": "c4sky.installation.on_sales_order_submit"},
    "Installation Note": {
        "on_submit": "c4sky.whatsapp.messaging.on_installation_submit",
        "before_validate": "c4sky.installation.prepare_order_type_items",
        "validate": "c4sky.installation_workflow.validate_note_totals",
        "before_update_after_submit": "c4sky.installation_workflow.validate_note_totals",
    },
    "Inspection Report": {
        "before_validate": [
            "c4sky.inspection.validate_inspection_report",
            "c4sky.report_visits.preserve_legacy_times",
        ],
        "validate": "c4sky.installation_workflow.validate_report",
        "before_submit": "c4sky.installation_workflow.submit_report",
        "before_update_after_submit": "c4sky.installation_workflow.validate_report",
        "on_submit": "c4sky.installation_workflow.sync_note_totals",
        "before_cancel": "c4sky.installation_workflow.cancel_report",
        "on_cancel": "c4sky.installation_workflow.sync_note_totals",
    },
    "Installation Report": {
        "before_validate": "c4sky.report_visits.preserve_legacy_times",
        "validate": [
            "c4sky.inspection.validate_installation_report",
            "c4sky.installation_workflow.validate_report",
        ],
        "before_update_after_submit": [
            "c4sky.inspection.validate_installation_report",
            "c4sky.installation_workflow.validate_report",
        ],
        "before_submit": "c4sky.installation_workflow.submit_report",
        "on_submit": "c4sky.installation_workflow.sync_note_totals",
        "before_cancel": "c4sky.installation_workflow.cancel_report",
        "on_cancel": "c4sky.installation_workflow.sync_note_totals",
    },
    "Report Visit Log": {
        "before_insert": "c4sky.report_visits.protect_visit_log",
        "validate": "c4sky.report_visits.protect_visit_log",
        "before_rename": "c4sky.report_visits.protect_visit_log",
        "on_trash": "c4sky.report_visits.allow_visit_log_delete",
    },
    "Installation Visit Correction": {
        "before_insert": "c4sky.report_visits.protect_visit_log",
        "validate": "c4sky.report_visits.protect_visit_log",
        "before_rename": "c4sky.report_visits.protect_visit_log",
        "on_trash": "c4sky.report_visits.protect_visit_log",
    },
    "DocShare": {"validate": "c4sky.installation_workflow.validate_report_share"},
}

has_permission = {
    "Installation Report": "c4sky.installation_workflow.report_permission",
    "Inspection Report": "c4sky.installation_workflow.report_permission",
    "Installation Note": "c4sky.installation_workflow.note_permission",
}
permission_query_conditions = {
    "Installation Report": "c4sky.installation_workflow.report_query",
    "Inspection Report": "c4sky.installation_workflow.inspection_query",
    "Installation Note": "c4sky.installation_workflow.note_query",
}

after_migrate = ["c4sky.workflow_migration.execute", "c4sky.whatsapp.migration.execute", "c4sky.whatsapp.migration.initialize_media"]

scheduler_events = {
    "cron": {"*/5 * * * *": ["c4sky.whatsapp.messaging.dispatch_pending", "c4sky.whatsapp.tracking.queue_status_refreshes"]},
}

override_doctype_class = {
    "Installation Note": "c4sky.overrides.installation_note.C4SkyInstallationNote",
}

override_doctype_dashboards = {
    "Installation Note": "c4sky.overrides.installation_note_dashboard.get_data",
}

doctype_js = {
    "Installation Note": "public/js/installation_note.js",
}
