"""Keep ERPNext validations, allowing inspection notes without item rows."""

from erpnext.selling.doctype.installation_note.installation_note import InstallationNote


class C4SkyInstallationNote(InstallationNote):
	def check_item_table(self):
		if self.get("order_type") != "معاينة":
			return super().check_item_table()
