# Private installation surveys — Step 2

## Deploy and test

Update the app on the bench server, then run:

```sh
bench --site YOUR_SITE migrate
bench build --app c4sky
bench --site YOUR_SITE clear-cache
```

Restart production web workers using your deployment's usual process so the new
Python hooks are loaded. The site must be reachable by customers over HTTPS.

1. As an Installation Manager or System Manager, open a **submitted** test
   Installation Note that has a customer.
2. Select **Customer Feedback → Create Survey Link**. Copy the complete link,
   including its `#token=...` fragment. This does not send a WhatsApp message.
3. Open the link in a private browser window without logging in. Confirm the
   customer and Installation Note shown are correct. Arabic is selected by
   default. Switch to English and back using **العربية | English**.
4. Choose 1–5 stars for each of the seven ratings, then answer the defects and
   future-service questions. Improvement suggestions and comments are optional.
   Unanswered ratings are highlighted on submit. The customer form does not ask
   for Completed By or Department; existing report fields and historic values
   are preserved.
   Switch language after entering answers: stars, selections and typed text must
   stay unchanged. Arabic reads right-to-left; English reads left-to-right.
5. Submit once and confirm the thank-you message. Reopen the link: it should show
   that feedback has already been received, without displaying the answers.
6. Back on the Installation Note, select **Customer Feedback → View Customer
   Feedback**. Confirm the ratings and comments match the response.
7. Confirm the stored Customer Satisfaction Report links to the correct customer
   and Installation Note. The response is saved as a draft, matching the existing
   Web Form behavior; this step does not submit the ERP document.

This test records a real response against the selected test note. Completed
invitations cannot be regenerated through the UI, so use a separate test note
for another complete run.

Language and star-control updates require only the updated files, an asset build,
and cache clearing; no new database migration is required if Step 2 is already
installed. Refresh the browser with Ctrl + Shift + R after deployment.

## Behavior

- Both languages translate questions, choice labels, star descriptions, page
  status and form validation messages. Stored choice values remain the same in
  either language. The switch is local to this page and does not change the ERP
  account language or make additional API requests.
- One invitation record per Installation Note; one completed response per invitation.
- An active link is reused when Create Survey Link is clicked again. An unused
  expired link is replaced, invalidating the previous token. The default expiry
  is 14 days, configured in WhatsApp Settings.
- Cancelling the Installation Note or changing its customer invalidates its link.
- The token uses 256 bits of randomness. Lookup uses its SHA-256 hash; recovering
  an active link for authorized managers uses Frappe encryption with the site's
  encryption key. The encrypted token is stored on the locked invitation row.
- Customer and Installation Note are set on the server. Customers cannot select
  other records or submit arbitrary document fields.
- The token lives in the URL fragment, not the initial page URL query. Survey
  endpoints receive it in POST bodies and have IP-based rate limits. Treat links
  as private bearer credentials: anyone holding a valid link can answer it.
- Submissions lock the note then the invitation row. The response and invitation
  update share the same Frappe POST transaction; simultaneous submissions cannot
  create two invitation responses. No manual commit occurs between writes.
- Customer pages do not expose previous answers. Manager result requests enforce
  both manager role and read permission for the source Installation Note.
- The existing generic `customer-satisfaction` Web Form remains published, but
  submissions without normal report-create permissions now require the private
  invitation endpoint. Old public form links cannot bypass invitation checks.
- Existing internal report entry and existing report permissions remain available.
- No provider API is called. WhatsApp Enabled does not control this independent
  survey workflow, and automatic WhatsApp sending remains unavailable.

## Next proposal — requires approval

After Installation Note submission commits, create/reuse the invitation and enqueue
a WhatsApp message to the note's mobile number. Normalize the number, record the
message attempt and WaPilot message ID, and use a stable idempotency key for retry.
Provider failures must leave the Installation Note submitted and visibly flag
the send failure. API queue acceptance must be shown separately from final send
status. Exact tracking, retry rules and message text must be approved before
implementation.
