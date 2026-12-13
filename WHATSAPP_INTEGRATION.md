# WhatsApp integration — Step 1

WhatsApp Settings is a standard Single DocType in the C4Sky module, editable only
by System Managers. Common settings and survey preferences are independent of
the provider. WaPilot is the first supported adapter; future adapters are selected
in `c4sky.whatsapp.get_provider`. There is no Installation Note sending hook yet.

## Install and configure

On the bench server with the updated app installed:

```sh
bench --site YOUR_SITE migrate
bench build --app c4sky
bench --site YOUR_SITE clear-cache
```

1. As a System Manager, search for **WhatsApp Settings** in Desk.
2. Keep **Enabled** unchecked while configuring.
3. Select WaPilot and enter your API token directly in the Password field.
4. Save, then click **Fetch Instances**. This calls `GET /instances`.
5. Select the unique name belonging to the intended WaPilot account instance.
   WaPilot API v2 does not accept numeric database IDs such as `4026`.
6. Set QR or Official to match the actual account connection, and save.
   The documented discovery response does not identify connection type, so this
   choice must be verified in the WaPilot dashboard.
7. Click **Check Connection** to inspect the selected instance state and
   subscription status. This calls `GET /instances/{instance_uniquename}`.
8. Enable and save once configuration is complete. Enabled is reserved for future
   send operations; connection checks work while disabled.

Neither action sends messages or changes provider settings. The API token goes
only to the fixed WaPilot API v2 host in the `token` header. Redirects are disabled.
Responses shown to users contain connection metadata only; provider errors are
sanitized. Credentials and settings values must not be exported as fixtures.

Survey fields and the test number are configuration only at this stage. Automatic
sending remains locked off on both the form and server. No test-message button is
implemented yet. Message templates here are application text; an Official
connection may need a separately approved provider template.

## Next step proposal (requires approval)

Add expiring invitation tokens tied to an Installation Note, a customer form that
resolves its customer and Installation Note on the server, and duplicate-response
protection. Then separately approve background sending after successful submit,
outbound message tracking, and viewing results from the Installation Note.

For WaPilot sends, reuse a stable `Idempotency-Key` on retries and persist the
returned `message_id`. API acceptance means queued, not delivered. The supplied
PDF documents message and message.any webhooks without a signature contract;
they must not be assumed to provide authenticated delivery confirmation.
