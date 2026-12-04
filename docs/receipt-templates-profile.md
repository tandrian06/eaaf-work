# Receipt templates, signatures and filenames

## Ready-to-use wording

**My Rentals → Rentals & receipts → Receipt template library** offers three
generic French wording templates: Standard, Concise and Letter style. **Use this
template** copies its wording/signature-area setting into the landlord form for
review. **Save landlord & template** applies it to future documents in that
workspace. Existing PDFs are never regenerated. No model call or file import is
needed. These templates concern full monthly payments; they are not an electronic
signature service or country-specific legal validation.

Workspace owners can propose their own generic wording. The proposal form copies
the current draft but requires removing all real names, addresses, amounts, dates
and signatures, including from the title/description. Only text and a blank-area
flag are submitted; the original imported file and saved personal signature are
never copied. Required placeholders are checked, but anonymity requires human
review: the application does not guarantee automated removal of all personal data.

Proposals are private to the owner and Work administrators until an administrator
reads the entire proposal and explicitly confirms it contains no personal data.
Published versions are immutable and visible to all signed-in My Rentals users.
An administrator can reject a pending version or withdraw a published one.
Previously copied workspace wording and already issued PDFs remain unchanged.
No private imported template is automatically published during deployment.

## My profile and reusable personal signatures

**My profile**, available from Home and every application header, is independent
of rental workspaces and is available to any signed-in Work user. Import a PNG/JPEG
or draw a signature using mouse, pen or touch, then explicitly save it. The server
checks a 500-KB input limit and 2-million-pixel limit, strips metadata, crops blank
margins and normalizes to PNG. SVG, empty or unreadable images are rejected.

**Use my saved signature on receipts I generate** is off until the user explicitly
enables it when saving the image or preference. The workspace template's signature
area must also be enabled. Otherwise the PDF includes a blank space (or no area
when disabled). Only the actor issuing the document can supply their own saved
image; the workspace owner's image is never borrowed for another member. Members
can see a signature in an issued shared PDF, but cannot fetch another user's raw
profile asset. Profile image APIs use the current session owner, not a supplied
user ID. Assets are `no-store`, never exposed through public static files or sent
to a model. Images are stored in Work's existing encrypted PostgreSQL database.

This is a signature image, not a certified electronic signature. The PDF snapshot
records the issuer's signature reference/kind, while the actual rendered PDF is
saved unchanged. Replacing, disabling or deleting the saved image affects future
generation only. Older issued PDFs keep their embedded image. The personal profile
asset can later support other applications through their own explicit-use flows.

## Downloads

Issued PDF filenames include the saved apartment label, rental month and a short
receipt ID, for example `quittance-appartement-1er-etage-2026-11-ab12cd34.pdf`.
Labels are normalized to safe ASCII slugs; path separators and header controls
are removed. The browser uses the server's filename rather than overriding it
with a generic name. A renamed rental does not alter an old receipt's label.

The additive storage comprises `work_receipt_template_proposals`,
`work_user_signatures` and the profile signature-area flag. Existing application
keys, memberships, conversations, income facts and PDF bytes are unchanged.
CI checks publication gates, private proposal visibility, input limits, profile
ownership, issuer selection, immutable saved PDFs and safe filenames. Validate
rendering of blank and signed synthetic PDFs on AWS before user acceptance.
