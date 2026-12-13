class ProviderError(Exception):
	"""A sanitized provider error suitable for the message log."""

	def __init__(self, code, retryable=False):
		super().__init__(code)
		self.code = code
		self.retryable = retryable
