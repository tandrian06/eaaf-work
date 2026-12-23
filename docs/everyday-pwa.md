# EAAF Everyday on mobile

Everyday can be installed from its HTTPS website as a progressive web app.
It uses the same Cognito sign-in, permissions and PostgreSQL data as the web
portal. Installation does not grant AWS access to the device.

On iPhone or iPad, open the portal in Safari, select **Share**, then
**Add to Home Screen**. On Android and supported desktop browsers, use
**App settings → Install Everyday** or the browser's install menu.

Open **App settings** to see the server application version and check for
updates. When a new service worker is available, choose **Download and install
update** to activate it and reload the page. The browser manages the update
download. The application version is maintained in `eaaf_work/app.py`.

The app requires an internet connection to sign in and access personal data.
Its service worker caches only a generic offline notice and public icons.
It does not cache account pages, API responses, credentials or conversations.

The AWS CLI profile used by operators is separate from application sign-in.
The `eaaf-everyday` profile assumes the `EAAFEverydayOperator` role for
3,600 seconds using `eaaf-sandbox-builder` as its source. AWS limits
this chained session to one hour. The CLI refreshes role credentials as
needed while the source session remains valid. If the source
session expires, sign in as the IAM user `eaaf-sandbox-builder` with
`aws login --remote --profile eaaf-sandbox-builder --region eu-north-1`.
Verify the role with `aws sts get-caller-identity --profile eaaf-everyday --query Arn --output text`.
The role has the existing K3s host deployment and EKS foundation read policies.
Never place AWS credentials in the PWA or in Git.
