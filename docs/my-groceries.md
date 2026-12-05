# My Groceries: quick shared shopping list

Open **My Groceries → Shopping list**. Type a product, for example “Toilet paper” or “2 packs of pasta”, then **Add** (or Enter). It is saved immediately on the server. No category, price or date is required. This first version needs a network connection; a failed add leaves the input in place for retry.

Use **Bought** to move an item to the collapsed **Bought** section. **Buy again** returns it to **To buy**. Adding an already pending product does not duplicate it (case and whitespace ignored); adding a bought product puts it back on the list. Retrying an earlier successful request cannot undo a subsequent purchase. **Remove** asks for confirmation; simultaneous stale changes are rejected using revisions.

Under **Members & sharing**, invite a person’s verified email. After signing in with access to My Groceries, they accept and select the shared workspace. No email or Cognito account is created. Invitations expire after seven days. Only the owner manages sharing; members can add, mark bought and remove all products. Membership is separate from other applications. The list refreshes when returning to the app and every 20 seconds while visible and not editing; **Refresh** is also available.

The **Conversations** tab remains available but cannot read or modify the shopping list. Live prices, retailer comparison and ordering are not connected. Marking something bought does not create an expense or order.

## Storage and authorization

Requires OIDC sign-in and the existing My Groceries permission (`work-marketing`, or admin). Additive `work_grocery_*` tables use the existing Work PostgreSQL database. A reusable shared-workspace component supplies independent membership, verified-email invitations and serialized owner/membership checks. CSRF protects mutations; list responses are no-store. There are up to 1,000 active products per space. No new cloud resources or permissions are required. Tests run only in GitHub CI and AWS.
