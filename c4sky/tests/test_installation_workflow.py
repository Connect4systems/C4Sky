"""Installation team, permission, hours and audit rules without a live Frappe site."""

import copy
import importlib.util
import json
import re
import sqlite3
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]


class Record(dict):
	def __getattr__(self, key):
		try:
			return self[key]
		except KeyError:
			raise AttributeError(key) from None

	__setattr__ = dict.__setitem__
	set = dict.__setitem__

	def as_dict(self):
		return dict(self)


class Document(Record):
	def append(self, field, values):
		row = Record(values)
		row.name = f"ROW-{len(self.get(field) or []) + 1}"
		self.setdefault(field, []).append(row)
		return row


class TestInstallationWorkflow(unittest.TestCase):
	def setUp(self):
		self.now = datetime(2026, 12, 11, 8)
		self.frappe = types.ModuleType("frappe")
		self.frappe._ = lambda value: value
		self.frappe.whitelist = lambda **kwargs: lambda fn: fn
		self.frappe.validate_and_sanitize_search_inputs = lambda fn: fn
		self.frappe.PermissionError = PermissionError
		self.frappe.ValidationError = ValueError
		self.frappe.session = Record(user="manager")
		self.roles = {
			"manager": ["Installation Manager"],
			"tech1": ["Installation User"],
			"tech2": ["Installation User"],
			"tech3": ["Installation User"],
			"projects": ["Projects Manager"],
		}
		self.frappe.get_roles = lambda user=None: self.roles.get(user or self.frappe.session.user, [])
		self.frappe.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
		self.employees = {
			f"EMP-{i}": Record(
				employee_name=f"Technician {i}", user_id=f"tech{i}", company="Company", status="Active"
			)
			for i in (1, 2, 3)
		}
		self.logs = []
		self.corrections = []
		self.assignments = []
		self.shares = {}
		self.todos = {}
		self.totals = []
		self.inspection_totals = []
		self.query_rows = []
		self.frappe.db = Record(
			sql=Mock(side_effect=self.sql),
			get_value=Mock(side_effect=self.get_value),
			set_value=Mock(),
			escape=lambda value: "'" + value.replace("'", "''") + "'",
		)
		self.frappe.get_all = Mock(side_effect=self.get_all)
		self.frappe.get_doc = Mock(side_effect=self.get_doc)

		def throw(message, exception=ValueError):
			raise exception(message)

		self.frappe.throw = throw
		utils = types.ModuleType("frappe.utils")
		utils.get_datetime = lambda value: (
			value if isinstance(value, datetime) else datetime.fromisoformat(value)
		)
		utils.now_datetime = lambda: self.now
		assign = types.ModuleType("frappe.desk.form.assign_to")

		def add_assignment(values):
			self.assignments.append(values)
			for user in values["assign_to"]:
				name = f"TODO-{user}"
				self.todos[name] = Record(
					name=name,
					reference_type=values["doctype"],
					reference_name=values["name"],
					allocated_to=user,
					status="Open",
					save=Mock(),
				)

		assign.add = add_assignment
		share = types.ModuleType("frappe.share")

		def grant(doctype, name, **kwargs):
			self.workflow.validate_report_share(Record(share_doctype=doctype, share_name=name, **kwargs))
			self.shares[(doctype, name, kwargs["user"])] = kwargs

		share.add_docshare = grant
		share.remove = lambda dt, name, user, **kwargs: self.shares.pop((dt, name, user), None)
		self.patcher = patch.dict(
			sys.modules,
			{
				"frappe": self.frappe,
				"frappe.utils": utils,
				"frappe.desk.form.assign_to": assign,
				"frappe.share": share,
			},
		)
		self.patcher.start()
		self.addCleanup(self.patcher.stop)
		self.workflow = self.load("_installation_workflow_test", APP / "installation_workflow.py")
		self.visits = self.load("_installation_visits_test", APP / "report_visits.py")
		self.source = Document(company="Company", installation_team_table=[])
		source_module = types.ModuleType("c4sky.inspection")
		source_module.get_source = Mock(side_effect=lambda *args, **kwargs: self.source)
		self.module_patcher = patch.dict(
			sys.modules,
			{
				"c4sky.installation_workflow": self.workflow,
				"c4sky.report_visits": self.visits,
				"c4sky.inspection": source_module,
			},
		)
		self.module_patcher.start()
		self.addCleanup(self.module_patcher.stop)
		self.report = Document(
			doctype="Installation Report",
			name="REP-1",
			installation_note="NOTE-1",
			company="Company",
			status="Draft",
			docstatus=0,
			ordered_at=None,
			status_override=0,
			installation_team=[],
			check_permission=Mock(),
		)
		self.previous = None
		self.report.get_doc_before_save = lambda: self.previous
		self.report.save = self.save
		for employee in ("EMP-1", "EMP-2"):
			self.report.append("installation_team", {"employee": employee})

	def load(self, name, path):
		spec = importlib.util.spec_from_file_location(name, path)
		module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(module)
		return module

	def save(self, **kwargs):
		self.workflow.validate_report(self.report)
		self.previous = Document(
			{
				key: copy.deepcopy(value)
				for key, value in self.report.items()
				if key not in ("save", "get_doc_before_save", "check_permission")
			}
		)
		return self.report

	def sql(self, query, values=None, **kwargs):
		if "select t.employee, t.working_hours" in query:
			return self.inspection_totals if "tabInspection Technician" in query else self.totals
		if "select t.employee, t.employee_name" in query:
			return self.query_rows
		return [("REP-1",)]

	def get_value(self, doctype, name, field):
		if doctype in ("Installation Report", "Inspection Report"):
			return self.report.installation_note
		if doctype == "User":
			return 1
		if doctype == "Report Visit Log":
			return next((log.name for log in self.logs if log.event_key == name["event_key"]), None)
		if doctype == "Employee":
			return self.employees[name].get(field)

	def get_all(self, doctype, filters=None, **kwargs):
		if doctype == "Report Visit Log":
			return [log for log in self.logs if all(log.get(key) == value for key, value in filters.items())]
		if doctype == "ToDo":
			return [
				row.name
				for row in self.todos.values()
				if all(row.get(key) == value for key, value in filters.items())
			]
		return []

	def get_doc(self, *args, **kwargs):
		if args[0] == "Employee":
			return self.employees[args[1]]
		if args[0] in ("Installation Report", "Inspection Report"):
			return self.report
		if args[0] == "ToDo":
			return self.todos[args[1]]
		if args[0] == "Installation Note":
			return self.note
		if isinstance(args[0], dict):
			doc = Document(args[0])
			doc.is_new = lambda: not doc.get("name")

			def insert(**kwargs):
				self.visits.protect_visit_log(doc)
				collection = self.logs if doc.doctype == "Report Visit Log" else self.corrections
				doc.name = f"LOG-{len(collection) + 1}"
				collection.append(doc)
				return doc

			doc.insert = insert
			return doc
		raise AssertionError(args)

	def capture(self, event):
		return self.visits.capture_report_visit(self.report.doctype, self.report.name, event, 30, 31, 5)

	def test_order_validates_users_confirms_team_and_assigns_once(self):
		self.workflow.order_report("REP-1")
		self.assertEqual(self.report.status, "Ordered")
		self.assertEqual(len(self.assignments), 2)
		self.assertEqual(self.report.ordered_at, self.now)
		self.assertEqual(self.report.installation_team[0].visit_user, "tech1")
		self.workflow.order_report("REP-1")
		self.assertEqual(len(self.assignments), 2)
		self.assertFalse(self.workflow._updating.get())

	def test_draft_report_fetches_unique_source_employees_before_save(self):
		self.report.installation_team.clear()
		note = Document(
			installation_team_table=[
				Record(employee="EMP-1", employee_name="Technician 1"),
				Record(employee="EMP-1"),
				Record(employee="EMP-2"),
				Record(employee=None),
			]
		)
		inspection = types.ModuleType("c4sky.inspection")
		inspection.get_source = Mock(return_value=note)
		with patch.dict(sys.modules, {"c4sky.inspection": inspection}):
			self.workflow.validate_report(self.report)
		self.assertEqual([row.employee for row in self.report.installation_team], ["EMP-1", "EMP-2"])
		self.assertEqual(self.report.status, "Draft")
		self.assertFalse(self.report.get("ordered_at"))

	def test_active_employee_company_role_and_enabled_user_are_required(self):
		for changes in ({"status": "Left"}, {"company": "Other"}, {"user_id": None}, {"user_id": "projects"}):
			with self.subTest(changes=changes):
				with patch.dict(self.employees["EMP-1"], changes), self.assertRaises(ValueError):
					self.workflow.order_report("REP-1")
		self.frappe.db.get_value = lambda *args: 0
		with self.assertRaises(ValueError):
			self.workflow.employee_details("EMP-1", "Company")

	def test_only_installation_manager_can_order_correct_assign_and_override(self):
		for user in ("tech1", "projects", "Guest"):
			self.frappe.session.user = user
			for fn, args in (
				(self.workflow.order_report, ("REP-1",)),
				(self.workflow.correct_technician, ("REP-1", "EMP-1", "Finished")),
				(self.workflow.manage_technicians, ("REP-1", ["EMP-1"], "Reason")),
				(self.workflow.set_report_status, ("REP-1", "Finished", "Reason")),
			):
				with self.subTest(user=user, fn=fn.__name__), self.assertRaises(PermissionError):
					fn(*args)

	def test_two_independent_visits_calculate_site_travel_and_total_hours(self):
		self.workflow.order_report("REP-1")
		self.frappe.session.user = "tech1"
		self.capture("departure")
		self.assertEqual(self.report.status, "On Way")
		self.now += timedelta(hours=1)
		self.capture("arrival")
		self.assertEqual(self.report.status, "In Progress")
		self.frappe.session.user = "tech2"
		self.capture("departure")
		self.assertEqual(self.report.status, "In Progress")
		self.now += timedelta(minutes=30)
		self.capture("arrival")
		self.now += timedelta(hours=4)
		self.frappe.session.user = "tech1"
		self.capture("completion")
		first, second = self.report.installation_team
		self.assertEqual((first.working_hours, first.travel_time, first.total_time), (4.5, 1, 5.5))
		self.assertEqual(second.visit_status, "In Progress")
		self.assertEqual(self.report.status, "In Progress")
		self.frappe.session.user = "tech2"
		self.now += timedelta(hours=1)
		self.capture("completion")
		self.assertEqual((second.working_hours, second.travel_time, second.total_time), (5, 0.5, 5.5))
		self.assertEqual(self.report.status, "Finished")
		self.assertTrue(all(log.installation_note == "NOTE-1" for log in self.logs))
		self.assertEqual(len(self.logs), 6)

	def test_capture_requires_order_assignment_valid_gps_and_event_sequence(self):
		self.frappe.session.user = "tech1"
		with self.assertRaises(PermissionError):
			self.capture("departure")
		self.frappe.session.user = "manager"
		self.workflow.order_report("REP-1")
		for user in ("manager", "tech3"):
			self.frappe.session.user = user
			with self.assertRaises(PermissionError):
				self.capture("departure")
		self.frappe.session.user = "tech1"
		with self.assertRaises(ValueError):
			self.capture("arrival")
		with self.assertRaises(ValueError):
			self.visits.capture_report_visit("Installation Report", "REP-1", "departure", None, 31, 5)
		self.capture("departure")
		self.now += timedelta(hours=1)
		self.capture("departure")
		self.assertEqual(len(self.logs), 1)
		self.assertEqual(self.report.installation_team[0].departure_at.hour, 8)

	def test_correction_preserves_original_gps_and_records_reason_before_after_editor(self):
		self.workflow.order_report("REP-1")
		self.frappe.session.user = "tech1"
		self.capture("departure")
		original = dict(self.logs[0])
		self.frappe.session.user = "manager"
		self.workflow.correct_technician(
			"REP-1",
			"EMP-1",
			"Finished",
			"2026-12-11 08:00:00",
			"2026-12-11 09:00:00",
			"2026-12-11 13:30:00",
			"Forgot phone at site",
		)
		row = self.report.installation_team[0]
		self.assertEqual((row.working_hours, row.travel_time, row.total_time), (4.5, 1, 5.5))
		self.assertEqual(row.manually_corrected, 1)
		self.assertEqual(dict(self.logs[0]), original)
		self.assertEqual(len(self.corrections), 1)
		audit = self.corrections[0]
		self.assertEqual(audit.changed_by, "manager")
		self.assertEqual(audit.reason, "Forgot phone at site")
		self.assertEqual(json.loads(audit.before_values)["visit_status"], "On Way")
		self.assertEqual(json.loads(audit.after_values)["visit_status"], "Finished")

	def test_status_time_validation_and_incomplete_durations(self):
		self.assertEqual(self.workflow.durations({}), dict.fromkeys(self.workflow.DURATIONS))
		for row in (
			{"visit_status": "Finished"},
			{"visit_status": "In Progress", "site_start": "2026-12-11 09:00:00"},
			{
				"visit_status": "On Way",
				"departure_at": "2026-12-11 10:00:00",
				"site_start": "2026-12-11 09:00:00",
			},
			{"visit_status": "Ordered", "departure_at": "2026-12-11 08:00:00"},
			{"visit_status": "bad"},
		):
			with self.subTest(row=row), self.assertRaises(ValueError):
				self.workflow.validate_row(Record(row))
		row = Record(
			visit_status="In Progress", departure_at="2026-12-11 08:00:00", site_start="2026-12-11 09:00:00"
		)
		self.workflow.validate_row(row)
		self.assertIsNone(row.working_hours)
		self.assertEqual(row.travel_time, 1)

	def test_manual_report_override_persists_until_automatic_is_restored(self):
		self.workflow.order_report("REP-1")
		with self.assertRaises(ValueError):
			self.workflow.set_report_status("REP-1", "In Progress", "")
		self.report.status_override = 0
		self.workflow.set_report_status("REP-1", "In Progress", "Manager confirms site work")
		self.frappe.session.user = "tech1"
		self.capture("departure")
		self.assertEqual(self.report.status, "In Progress")
		self.frappe.session.user = "manager"
		self.workflow.set_report_status("REP-1", None, "Resume automatic calculation")
		self.assertEqual(self.report.status, "On Way")
		self.assertEqual(self.report.status_override, 0)

	def test_removing_a_technician_retains_their_history_and_revokes_capture(self):
		self.workflow.order_report("REP-1")
		self.frappe.session.user = "tech1"
		self.capture("departure")
		self.frappe.session.user = "manager"
		self.workflow.manage_technicians("REP-1", ["EMP-2", "EMP-3"], "Replacement technician")
		self.assertEqual(len(self.report.installation_team), 3)
		self.assertEqual(self.report.installation_team[0].visit_assigned, 0)
		self.assertEqual(self.report.installation_team[0].departure_at.hour, 8)
		self.assertEqual(self.report.installation_team[2].visit_user, "tech3")
		self.frappe.session.user = "tech1"
		with self.assertRaises(PermissionError):
			self.capture("arrival")
		self.assertEqual(len(self.logs), 1)

	def test_direct_document_api_cannot_spoof_visit_times_status_or_team(self):
		self.workflow.order_report("REP-1")
		self.frappe.session.user = "tech1"
		row = self.report.installation_team[0]
		row.site_start = "2026-12-11 09:00:00"
		row.working_hours = 99
		row.visit_status = "Finished"
		self.report.status = "Finished"
		self.workflow.validate_report(self.report)
		self.assertIsNone(row.site_start)
		self.assertIsNone(row.working_hours)
		self.assertEqual(row.visit_status, "Ordered")
		self.assertEqual(self.report.status, "Ordered")
		self.report.installation_team.pop()
		with self.assertRaises(ValueError):
			self.workflow.validate_report(self.report)

	def test_permissions_and_report_filters_are_scoped_to_technician(self):
		self.workflow.order_report("REP-1")
		self.assertTrue(self.workflow.report_permission(self.report, "tech1", "read"))
		self.assertFalse(self.workflow.report_permission(self.report, "tech3", "read"))
		self.assertFalse(self.workflow.report_permission(self.report, "tech1", "submit"))
		self.assertEqual(self.workflow.report_query("manager"), "")
		self.assertIn("visit_user='tech1'", self.workflow.report_query("tech1"))
		self.frappe.session.user = "tech1"
		self.workflow.technician_rows(
			{"employee": "EMP-2", "from_date": "2026-12-01", "to_date": "2026-12-31"}
		)
		query, params = self.frappe.db.sql.call_args.args
		self.assertIn("t.visit_user=%(user)s", query)
		self.assertEqual(params["user"], "tech1")
		self.assertEqual(params["employee"], "EMP-2")
		self.workflow.technician_query("Employee", "Name", "name", 0, 20, {})
		query, params = self.frappe.db.sql.call_args.args
		self.assertIn("r.role='Installation User'", query)
		self.assertIn("e.user_id = %(user)s", query)
		self.frappe.session.user = "projects"
		with self.assertRaises(PermissionError):
			self.workflow.technician_rows({})

	def test_note_totals_cannot_be_forged_and_duplicate_rows_do_not_double_count(self):
		self.totals = [Record(employee="EMP-1", working_hours=4.5, travel_time=1, total_time=5.5)]
		self.note = Document(name="NOTE-1", installation_team_table=[], is_new=lambda: False)
		for _i in range(2):
			self.note.append("installation_team_table", {"employee": "EMP-1", "working_hours": 99})
		self.workflow.validate_note_totals(self.note)
		self.assertEqual(self.note.installation_team_table[0].working_hours, 4.5)
		self.assertEqual(self.note.installation_team_table[1].working_hours, 0)
		self.note.installation_team_table.clear()
		with self.assertRaises(ValueError):
			self.workflow.validate_note_totals(self.note)

	def test_note_totals_sum_reports_using_current_locking_reads(self):
		self.totals = [
			Record(employee="EMP-1", working_hours=4.5, travel_time=1, total_time=5.5),
			Record(employee="EMP-1", working_hours=2, travel_time=0.5, total_time=2.5),
		]
		self.assertEqual(
			self.workflow.note_totals("NOTE-1"),
			[{"employee": "EMP-1", "working_hours": 6.5, "travel_time": 1.5, "total_time": 8, "reward": 0}],
		)
		query = self.frappe.db.sql.call_args.args[0]
		self.assertIn("for update", query)
		self.assertIn("r.docstatus=1", query)
		self.assertIn("t.parentfield=%s", query)

	def test_inspection_order_grants_read_write_and_tracks_two_workers_independently(self):
		self.report.doctype = "Inspection Report"
		self.report.technicians = self.report.pop("installation_team")
		self.workflow.order_report("REP-1", report_type="Inspection Report")
		for user in ("tech1", "tech2"):
			share = self.shares[("Inspection Report", "REP-1", user)]
			self.assertEqual((share["read"], share["write"], share["submit"], share["share"]), (1, 1, 0, 0))
		self.assertTrue(all(a["doctype"] == "Inspection Report" for a in self.assignments))
		self.frappe.session.user = "tech1"
		for event in ("departure", "arrival", "completion"):
			self.now += timedelta(minutes=30)
			self.capture(event)
		self.assertEqual(self.report.status, "In Progress")
		self.frappe.session.user = "tech2"
		for event in ("departure", "arrival", "completion"):
			self.now += timedelta(minutes=15)
			self.capture(event)
		self.assertEqual(self.report.status, "Finished")
		self.assertEqual(self.report.technicians[0].working_hours, 0.5)
		self.assertEqual(self.report.technicians[1].working_hours, 0.25)
		self.assertTrue(all(log.report_type == "Inspection Report" for log in self.logs))
		self.frappe.session.user = "manager"
		self.workflow.review_rewards(
			"REP-1",
			[{"employee": "EMP-1", "reward": 75}],
			"Manager approval",
			report_type="Inspection Report",
		)
		self.assertEqual(self.report.technicians[0].incentive, 75)
		self.assertEqual(self.corrections[-1].report_type, "Inspection Report")
		self.assertEqual(self.corrections[-1].report, "REP-1")
		self.workflow.submit_report(self.report)
		self.assertEqual(self.report.status, "Submitted")

	def test_revoke_removes_share_and_denies_read_write_and_events(self):
		self.workflow.order_report("REP-1")
		self.workflow.manage_technicians("REP-1", ["EMP-2"], "Reassign")
		self.assertNotIn(("Installation Report", "REP-1", "tech1"), self.shares)
		for action in ("read", "write", "submit"):
			self.assertFalse(self.workflow.report_permission(self.report, "tech1", action))
		self.frappe.session.user = "tech1"
		with self.assertRaises(PermissionError):
			self.visits.get_report_visits("Installation Report", "REP-1")

	def test_manager_can_remove_every_technician_then_reassign_after_order(self):
		self.workflow.order_report("REP-1")
		self.frappe.session.user = "tech1"
		self.capture("departure")
		self.frappe.session.user = "manager"
		self.workflow.manage_technicians("REP-1", [], "Remove current team pending reassignment")
		self.assertEqual(self.shares, {})
		self.assertEqual(len(self.report.installation_team), 2)
		self.assertEqual(len(self.logs), 1)
		with self.assertRaises(ValueError):
			self.workflow.submit_report(self.report)
		self.workflow.correct_technician(
			"REP-1",
			"EMP-1",
			"Finished",
			"2026-12-11 08:00:00",
			"2026-12-11 09:00:00",
			"2026-12-11 13:00:00",
			"Review retained visit",
		)
		self.assertEqual(self.report.installation_team[0].working_hours, 4)
		self.workflow.manage_technicians("REP-1", ["EMP-2"], "Assign replacement team")
		self.assertIn(("Installation Report", "REP-1", "tech2"), self.shares)
		self.assertNotIn(("Installation Report", "REP-1", "tech1"), self.shares)

	def test_stale_or_manual_shares_cannot_grant_unassigned_access(self):
		self.workflow.order_report("REP-1")
		for values in ({"user": "tech3"}, {"user": "tech1", "submit": 1}, {"user": "tech1", "everyone": 1}):
			with self.subTest(values=values), self.assertRaises(PermissionError):
				self.workflow.validate_report_share(
					Record(share_doctype="Installation Report", share_name="REP-1", **values)
				)

	def test_visits_are_private_to_each_employee_and_history_survives_submit(self):
		self.workflow.order_report("REP-1")
		for user in ("tech1", "tech2"):
			self.frappe.session.user = user
			self.capture("departure")
		result = self.visits.get_report_visits("Installation Report", "REP-1")
		self.assertEqual(len(result["logs"]), 1)
		self.assertEqual(result["next_event"], "arrival")
		self.report.docstatus = 1
		self.report.status = "Submitted"
		self.assertIsNone(self.visits.get_report_visits("Installation Report", "REP-1")["next_event"])
		with self.assertRaises(ValueError):
			self.capture("arrival")

	def test_submission_rejects_incomplete_team_even_when_manager_overrides_finished(self):
		self.workflow.order_report("REP-1")
		self.workflow.set_report_status("REP-1", "Finished", "Review incomplete override")
		with self.assertRaises(ValueError):
			self.workflow.submit_report(self.report)
		self.frappe.session.user = "tech1"
		with self.assertRaises(PermissionError):
			self.workflow.submit_report(self.report)

	def test_submitted_reports_reject_time_reward_team_and_status_changes(self):
		self.workflow.order_report("REP-1")
		self.report.docstatus = 1
		self.report.status = "Submitted"
		for fn, args in (
			(self.workflow.correct_technician, ("REP-1", "EMP-1", "Finished")),
			(self.workflow.review_rewards, ("REP-1", [], "Reason")),
			(self.workflow.manage_technicians, ("REP-1", ["EMP-2"], "Reason")),
			(self.workflow.set_report_status, ("REP-1", "Ordered", "Reason")),
		):
			with self.subTest(fn=fn.__name__), self.assertRaises(ValueError):
				fn(*args)

	def test_reward_changes_are_manager_only_and_audited(self):
		self.workflow.order_report("REP-1")
		self.workflow.review_rewards("REP-1", [{"employee": "EMP-1", "reward": 125}], "Reviewed reward")
		self.assertEqual(self.report.installation_team[0].reward, 125)
		self.assertEqual(self.corrections[-1].action, "Review Rewards")
		self.frappe.session.user = "tech1"
		with self.assertRaises(PermissionError):
			self.workflow.review_rewards("REP-1", [{"employee": "EMP-1", "reward": 999}], "Forged")
		self.report.installation_team[0].reward = 999
		self.workflow.validate_report(self.report)
		self.assertEqual(self.report.installation_team[0].reward, 125)

	def test_invalid_and_negative_rewards_are_rejected(self):
		self.workflow.order_report("REP-1")
		for value in (-1, float("nan"), float("inf"), "bad"):
			with self.subTest(value=value), self.assertRaises(ValueError):
				self.workflow.review_rewards("REP-1", [{"employee": "EMP-1", "reward": value}], "Review")

	def test_only_manager_can_create_either_report_even_with_forged_assignment(self):
		for report_type in ("Installation Report", "Inspection Report"):
			self.report.doctype = report_type
			self.report.technicians = []
			self.frappe.session.user = "tech1"
			with self.subTest(report_type=report_type), self.assertRaises(PermissionError):
				self.workflow.validate_report(self.report)

	def install_sql_database(self):
		connection = sqlite3.connect(":memory:")
		connection.row_factory = sqlite3.Row
		self.addCleanup(connection.close)
		for dt in ("Installation Report", "Inspection Report"):
			connection.execute(
				f"create table `tab{dt}` (name text, installation_note text, docstatus int, ordered_at text, status text, inst_date text, inspection_date text)"
			)
		for dt in ("Payroll Employee Detail", "Inspection Technician"):
			connection.execute(
				f"create table `tab{dt}` (parent text,parenttype text,parentfield text,employee text,employee_name text,visit_status text,visit_user text,visit_assigned int,departure_at text,site_start text,site_finish text,working_hours real,travel_time real,total_time real,reward real,incentive real,manually_corrected int,idx int)"
			)

		def sql(query, values=None, as_dict=False):
			query = query.replace("for update", "")
			query = (
				re.sub(r"%\((\w+)\)s", r":\1", query)
				if isinstance(values, dict)
				else query.replace("%s", "?")
			)
			result = connection.execute(query, values or ()).fetchall()
			return [Record(dict(row)) for row in result] if as_dict else result

		self.frappe.db.sql = Mock(side_effect=sql)
		return connection

	def insert_sql_visit(self, connection, report_type, name, docstatus, hours, reward, assigned=1):
		field, child, _, _ = self.workflow.report_config(report_type)
		connection.execute(
			f"insert into `tab{report_type}` values (?,?,?,?,?,?,?)",
			(
				name,
				"NOTE-1",
				docstatus,
				"2026-12-11 07:00:00",
				"Submitted" if docstatus == 1 else "Finished",
				"2026-12-11",
				"2026-12-11",
			),
		)
		connection.execute(
			f"insert into `tab{child}` values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
			(
				name,
				report_type,
				field,
				"EMP-1",
				"Technician One",
				"Finished",
				"tech1",
				assigned,
				"2026-12-11 08:00:00",
				"2026-12-11 09:00:00",
				f"2026-12-11 {9 + hours:02d}:00:00",
				hours,
				1,
				hours + 1,
				reward,
				reward,
				0,
				1,
			),
		)

	def test_real_sql_sums_only_submitted_reports_and_rewards_across_both_types(self):
		connection = self.install_sql_database()
		self.insert_sql_visit(connection, "Installation Report", "I-1", 1, 4, 100)
		self.insert_sql_visit(connection, "Installation Report", "I-2", 0, 2, 999)
		self.insert_sql_visit(connection, "Installation Report", "I-3", 2, 2, 888)
		self.insert_sql_visit(connection, "Inspection Report", "S-1", 1, 2, 50)
		self.insert_sql_visit(connection, "Inspection Report", "S-2", 0, 3, 777)
		self.assertEqual(
			self.workflow.note_totals("NOTE-1"),
			[{"employee": "EMP-1", "working_hours": 6, "travel_time": 2, "total_time": 8, "reward": 150}],
		)
		connection.execute("update `tabInstallation Report` set docstatus=2 where name='I-1'")
		self.assertEqual(self.workflow.note_totals("NOTE-1")[0]["reward"], 50)
		self.assertEqual(self.workflow.note_totals("NOTE-1")[0]["working_hours"], 2)

	def test_real_sql_combined_report_marks_submission_and_hides_removed_assignments(self):
		connection = self.install_sql_database()
		self.insert_sql_visit(connection, "Installation Report", "I-1", 0, 4, 100)
		self.insert_sql_visit(connection, "Inspection Report", "S-1", 1, 2, 50)
		self.insert_sql_visit(connection, "Inspection Report", "S-2", 1, 3, 70, assigned=0)
		self.frappe.session.user = "tech1"
		rows = self.workflow.technician_rows({"employee": "EMP-1"})
		self.assertEqual({r.report for r in rows}, {"I-1", "S-1"})
		self.assertEqual({r.submitted for r in rows}, {0, 1})
		approved = self.workflow.technician_rows({"report_type": "Inspection Report", "submitted": "1"})
		self.assertEqual(len(approved), 1)
		self.assertEqual(approved[0].reward, 50)

	def test_legacy_approved_rewards_remain_visible_without_inventing_visit_times(self):
		connection = self.install_sql_database()
		self.insert_sql_visit(connection, "Installation Report", "LEGACY-1", 1, 4, 100)
		connection.execute("update `tabInstallation Report` set ordered_at=null where name='LEGACY-1'")
		connection.execute(
			"update `tabPayroll Employee Detail` set visit_assigned=0, visit_user=null, visit_status=null, departure_at=null, site_start=null, site_finish=null,working_hours=0,travel_time=0,total_time=0 where parent='LEGACY-1'"
		)
		values = self.workflow.note_totals("NOTE-1")[0]
		self.assertEqual(values["reward"], 100)
		self.assertEqual(values["working_hours"], 0)
		rows = self.workflow.technician_rows({"submitted": "1"})
		self.assertEqual(len(rows), 1)
		self.assertTrue(rows[0].incomplete)
		self.assertIsNone(rows[0].working_hours)
		self.frappe.session.user = "tech1"
		self.assertEqual(self.workflow.technician_rows({}), [])

	def test_migration_preserves_corrections_and_backfills_inspection_employee_events(self):
		migration = self.load("_workflow_migration_test", APP / "workflow_migration.py")
		self.report.doctype = "Inspection Report"
		self.report.technicians = self.report.pop("installation_team")
		first = self.report.technicians[0]
		first.update(
			departure_at="2026-12-11 08:00:00",
			site_start="2026-12-11 09:00:00",
			site_finish="2026-12-11 13:00:00",
			manually_corrected=1,
		)
		logs = [
			Record(employee="EMP-1", event="departure", recorded_at="2026-12-11 21:00:00"),
			Record(employee=None, captured_by="tech2", event="departure", recorded_at="2026-12-11 08:00:00"),
			Record(employee="EMP-2", event="arrival", recorded_at="2026-12-11 09:00:00"),
			Record(employee="EMP-2", event="completion", recorded_at="2026-12-11 11:00:00"),
		]
		original = copy.deepcopy(logs)
		migration.backfill_team(self.report, logs, lambda user: "EMP-2")
		self.assertEqual(first.working_hours, 4)
		self.assertEqual(first.departure_at, "2026-12-11 08:00:00")
		self.assertEqual(self.report.technicians[1].working_hours, 2)
		self.assertEqual(self.report.technicians[1].visit_assigned, 1)
		self.assertEqual(logs, original)

	def test_migration_does_not_invent_missing_departure_time(self):
		migration = self.load("_workflow_migration_test", APP / "workflow_migration.py")
		logs = [Record(employee="EMP-1", event="arrival", recorded_at="2026-12-11 09:00:00")]
		migration.backfill_team(self.report, logs, lambda user: None)
		row = self.report.installation_team[0]
		self.assertIsNone(row.get("departure_at"))
		self.assertIsNone(row.get("working_hours"))
		self.assertEqual(row.manually_corrected, 1)
		self.assertEqual(logs[0].event, "arrival")

	def test_only_submit_and_cancel_sync_note_totals(self):
		spec = importlib.util.spec_from_file_location("_workflow_hooks_test", APP / "hooks.py")
		hooks = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(hooks)
		for dt in ("Installation Report", "Inspection Report"):
			self.assertEqual(
				hooks.doc_events[dt]["on_submit"], "c4sky.installation_workflow.sync_note_totals"
			)
			self.assertEqual(
				hooks.doc_events[dt]["on_cancel"], "c4sky.installation_workflow.sync_note_totals"
			)
			self.assertNotIn("on_update", hooks.doc_events[dt])
			self.assertIn(dt, hooks.has_permission)

	def test_migration_runner_is_once_only_and_waits_for_schema(self):
		migration = self.load("_workflow_migration_test", APP / "workflow_migration.py")
		self.frappe.db.exists = Mock(side_effect=[False, True])
		self.frappe.db.has_column = Mock(return_value=True)
		insert = Mock()
		original = self.frappe.get_doc.side_effect
		self.frappe.get_doc.side_effect = lambda *args, **kwargs: (
			Record(insert=insert)
			if isinstance(args[0], dict) and args[0].get("doctype") == "Patch Log"
			else original(*args, **kwargs)
		)
		migration.execute()
		migration.execute()
		insert.assert_called_once()
		self.frappe.db.exists = Mock(return_value=False)
		self.frappe.db.has_column.return_value = False
		migration.execute()
		insert.assert_called_once()

	def test_existing_ordered_inspection_migration_repairs_summary_and_access(self):
		migration = self.load("_workflow_migration_test", APP / "workflow_migration.py")
		self.report.doctype = "Inspection Report"
		self.report.status = "In Progress"
		self.report.creation = "2026-12-11 07:00:00"
		self.report.technicians = self.report.pop("installation_team")
		for row in self.report.technicians:
			row.doctype = "Inspection Technician"
			row.is_new = lambda: False
		self.note = Document(name="NOTE-1", installation_team_table=[])
		self.frappe.db.exists = Mock(return_value=False)
		self.frappe.db.has_column = Mock(return_value=True)
		self.frappe.delete_doc = Mock()
		self.logs = [
			Record(
				report_type="Inspection Report",
				report="REP-1",
				employee="EMP-1",
				captured_by="tech1",
				event="departure",
				recorded_at="2026-12-11 08:00:00",
			),
			Record(
				report_type="Inspection Report",
				report="REP-1",
				employee="EMP-1",
				captured_by="tech1",
				event="arrival",
				recorded_at="2026-12-11 09:00:00",
			),
		]
		original_all = self.frappe.get_all.side_effect

		def get_all(dt, **kwargs):
			if dt == "Inspection Report":
				return [Record(name="REP-1")]
			if dt == "DocShare":
				return [
					Record(name="STALE", user="tech3", everyone=0),
					Record(name="BROAD", user=None, everyone=1),
				]
			return original_all(dt, **kwargs)

		self.frappe.get_all.side_effect = get_all
		original_doc = self.frappe.get_doc.side_effect
		self.frappe.get_doc.side_effect = lambda *args, **kwargs: (
			Record(insert=Mock())
			if isinstance(args[0], dict) and args[0].get("doctype") == "Patch Log"
			else original_doc(*args, **kwargs)
		)
		migration.execute()
		self.assertEqual(self.report.technicians[0].travel_time, 1)
		# Incomplete and not-started rows must survive MariaDB NOT NULL numeric columns.
		for row in self.report.technicians:
			for field in (*self.workflow.DURATIONS, "visit_assigned", "manually_corrected"):
				self.assertIsNotNone(row.get(field), field)
		self.assertEqual(self.report.technicians[0].working_hours, 0)
		self.assertIsNone(self.report.technicians[0].get("site_finish"))
		self.assertEqual(self.report.technicians[0].visit_status, "In Progress")
		self.assertIn(("Inspection Report", "REP-1", "tech1"), self.shares)
		self.assertEqual(self.shares[("Inspection Report", "REP-1", "tech1")]["write"], 1)
		self.assertEqual(self.frappe.delete_doc.call_count, 2)


class TestTechnicianConfiguration(unittest.TestCase):
	def test_manager_permissions_and_read_only_summary_fields(self):
		perms = json.loads((APP / "fixtures/04_custom_docperm.json").read_text(encoding="utf-8"))
		manager = next(
			p for p in perms if p["parent"] == "Installation Report" and p["role"] == "Installation Manager"
		)
		self.assertTrue(manager["create"])
		user = next(
			p for p in perms if p["parent"] == "Installation Report" and p["role"] == "Installation User"
		)
		self.assertFalse(user["if_owner"])
		self.assertFalse(user["submit"])
		self.assertTrue(user["report"])
		fields = json.loads((APP / "fixtures/02_custom_field.json").read_text(encoding="utf-8"))
		for name in (
			"working_hours",
			"travel_time",
			"total_time",
			"site_start",
			"site_finish",
			"departure_at",
		):
			field = next(f for f in fields if f["dt"] == "Payroll Employee Detail" and f["fieldname"] == name)
			self.assertTrue(field["read_only"])
			self.assertTrue(field["allow_on_submit"])
		docs = json.loads((APP / "fixtures/01_doctype.json").read_text(encoding="utf-8"))
		audit = next(d for d in docs if d["name"] == "Installation Visit Correction")
		self.assertTrue(all(f["read_only"] for f in audit["fields"]))
		self.assertTrue(
			all(
				not p.get("write") and not p.get("create") and not p.get("delete")
				for p in audit["permissions"]
			)
		)


if __name__ == "__main__":
	unittest.main()
