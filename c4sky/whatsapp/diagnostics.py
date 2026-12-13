"""Diagnostic metadata only: never retain exception text, source lines or locals."""

import re
from contextlib import contextmanager

from c4sky.whatsapp.errors import ProviderError


def _identifier(value, maximum=60):
	return re.sub(r"[^A-Za-z0-9_.-]", "_", value)[:maximum]


class DiagnosticFailure(Exception):
	def __init__(self, stage, error):
		self.stage = _identifier(stage)
		self.error_type = _identifier(type(error).__name__)
		self.code = f"{self.stage}__{self.error_type}"[:140]
		self.locations = []
		trace = error.__traceback__
		while trace:
			code = trace.tb_frame.f_code
			filename = code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
			self.locations.append(f"{_identifier(filename)}:{trace.tb_lineno}:{_identifier(code.co_name)}")
			trace = trace.tb_next
		self.locations = self.locations[-8:]
		super().__init__(self.code)


@contextmanager
def diagnostic_stage(name):
	try:
		yield
	except (ProviderError, DiagnosticFailure):
		raise
	except Exception as error:
		raise DiagnosticFailure(name, error) from None


def diagnostic_summary(message_name, failure):
	return (f"message={_identifier(message_name, 80)} stage={failure.stage} "
		f"exception={failure.error_type} locations={' > '.join(failure.locations)}")
