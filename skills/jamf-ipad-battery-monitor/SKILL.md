\---

name: jamf-ipad-battery-monitor

description: Guide and build a secure, low-cost school iPad charging cart battery monitoring system using Jamf Pro (read-only), GitHub Actions, GitHub Pages, and a Google Apps Script scheduled trigger. Use when a user asks to set up, deploy, troubleshoot, maintain, or hand over an iPad battery monitoring dashboard for Jamf Pro managed devices in schools, including offline mock validation, GitHub PAT least-privilege setup, pre-public security scanning, and scheduled synchronization.

\---



\# Jamf iPad Battery Monitor



A practical, security-first workflow for school IT coordinators (資訊組長) to build and maintain an automated iPad charging cart battery dashboard using Jamf Pro read-only sync, GitHub Actions, GitHub Pages, and a Google Apps Script (GAS) 15-minute trigger.



\## When to Use



\- Building or deploying a school iPad charging cart battery monitoring webpage connected to Jamf Pro.

\- Separating offline mock testing (`1.0.0-mock`) from live read-only Jamf data (`1.0.0-live`) without leaking sensitive device identifiers.

\- Setting up GitHub Actions, GitHub Pages, Repository Secrets, Fine-grained PATs, and GAS time-driven triggers.

\- Troubleshooting common deployment blockers (PAT scopes, private-to-public Pages limits, stale browser cache, OAuth localhost callback errors, or leftover draft badges).

\- Performing security checks before making a repository public or handing over maintenance checklists.



\## Architecture Overview



Use this serverless, free-tier-friendly architecture:



1\. \*\*Frontend (`public/`)\*\*: Static HTML/CSS/JS dashboard supporting dual modes (`1.0.0-mock` for offline verification and `1.0.0-live` for real snapshots).

2\. \*\*Backend Sync (`server/`)\*\*: Python script reading Jamf Pro via read-only credentials, normalizing and de-identifying device data (cart/group labels and anonymous IDs instead of real serial numbers, UDIDs, or student names), and supporting an exclusion list for retired devices.

3\. \*\*Automation (`.github/workflows/monitor.yml`)\*\*: GitHub Actions fetches Jamf data using GitHub Secrets and deploys updated static files to GitHub Pages.

4\. \*\*Scheduler (`gas/Code.gs`)\*\*: Google Apps Script runs every 15 minutes to dispatch the GitHub Actions workflow via API, keeping updates predictable without relying on GitHub cron delays.



\## Step-by-Step Workflow



\### 1. Plan Scope and Security Boundaries



\- Confirm Jamf Pro Site scope (verify whether devices belong to a single default Site or multiple Sites to avoid cross-school data exposure).

\- Confirm device grouping (e.g., student charging carts vs. admin devices) and identify any retired or ungrouped devices.

\- Plan for \*\*least privilege\*\*:

&#x20; - Prefer a dedicated read-only Jamf Pro API Role \& Client (OAuth 2.0) over an admin account when possible.

&#x20; - Never commit URLs, credentials, serial numbers, UDIDs, MAC addresses, or real device names into source code or public Issues.



\### 2. Build and Verify Offline First



\- Create a mock schema (`1.0.0-mock`) and complete UI acceptance testing locally before touching live Jamf data.

\- Build automated offline validation scripts (testing schema rules, alert thresholds, inspection lists, and blocking unapproved external CDN/font URLs).

\- Keep `1.0.0-live` and `1.0.0-mock` UI text cleanly separated so draft labels (e.g., mock notices or test counts) automatically switch to production wording in live mode.

\- \*\*Verify\*\*: Run all offline validation scripts and confirm every check passes before live integration.



\### 3. Integrate Jamf Pro Read-Only Sync



\- Implement read-only API fetching (supporting OAuth 2.0 Client Credentials first, with Basic Auth fallback if a dedicated API client is not yet available).

\- Exclude retired devices dynamically via an environment variable or Secret (such as `JAMF\_EXCLUDE\_IDS`), never hard-coded in the repository.

\- When testing locally on Windows, store temporary credentials with PowerShell DPAPI (`Export-Clixml`) under `%LOCALAPPDATA%` rather than plaintext files.

\- \*\*Verify\*\*: Confirm reconciled device counts match Jamf Pro groups and exported JSON contains only de-identified fields.



\### 4. Pre-Public Security Scan (Before Enabling Free GitHub Pages)



GitHub Pages on free accounts requires a \*\*Public\*\* repository. Before switching visibility from Private to Public:



1\. \*\*Scan GitHub Issues\*\* (remove `is:open` to include closed issues): search for `jamfcloud`, `password`, `github\_pat`, `ghp\_`, `serial`, `udid`, `mac`, and any admin usernames or retired device serial prefixes.

2\. \*\*Scan full Git history\*\* (all commits, not just working tree): report only match counts, filenames, and commit hashes without printing secret values.

3\. If sensitive data is found in history, do \*\*not\*\* flip the repo to Public. Keep the old repo Private and create a brand-new Public repository containing only clean current code.

4\. \*\*Verify\*\*: All sensitive keyword hits across Issues and Git history are `0`.



\### 5. Configure GitHub Secrets, Pages, and First Sync



1\. Go to \*\*Settings > Secrets and variables > Actions\*\* and add:

&#x20;  - `JAMF\_URL` (no trailing slash `/`)

&#x20;  - `JAMF\_USER` and `JAMF\_PASSWORD` (or `JAMF\_CLIENT\_ID` and `JAMF\_CLIENT\_SECRET` for OAuth)

&#x20;  - Optional: `JAMF\_EXCLUDE\_IDS`

2\. Go to \*\*Settings > General > Danger Zone\*\* to switch repository visibility to \*\*Public\*\* (after Step 4 passes).

3\. Go to \*\*Settings > Pages > Build and deployment\*\*, set \*\*Source\*\* to \*\*GitHub Actions\*\*.

4\. Go to \*\*Actions\*\*, click the specific workflow name in the left sidebar (not `All workflows`), click \*\*Run workflow\*\* on `main`.

5\. \*\*Verify\*\*: Wait for a green checkmark, open the live GitHub Pages URL, and confirm snapshot timestamps and de-identified counts render properly.



\### 6. Set Up Google Apps Script 15-Minute Trigger



1\. Create a \*\*separate\*\* Fine-grained PAT dedicated only to GAS:

&#x20;  - Repository access: only the monitor repository.

&#x20;  - Permissions: only \*\*Actions: Read and write\*\*.

2\. Create a new project at `script.google.com` and paste `gas/Code.gs`.

3\. Under \*\*Project Settings > Script Properties\*\*, add:

&#x20;  - `GITHUB\_REPO`: `<owner>/<repo>`

&#x20;  - `GITHUB\_TOKEN`: the dedicated GAS `github\_pat\_` token

&#x20;  - Click \*\*Save script properties\*\*.

4\. Run `setup15MinTrigger` once and complete Google authorization.

5\. \*\*Verify\*\*: Run `triggerMonitorWorkflow` manually once and confirm a new `workflow\_dispatch` run appears in GitHub Actions. Check the \*\*Triggers\*\* (alarm icon) tab to confirm the 15-minute time-driven trigger exists.



\### 7. Attribution and Post-Launch Cleanup



\- Add clear source attribution credits (with `target="\_blank" rel="noopener noreferrer"`) in both `README.md` and the webpage footer. Protect the credit element with its own ID so live JS status updates do not overwrite it.

\- Whitelist only the approved attribution URLs in any offline external-URL validator script.

\- Revoke or reduce extra PAT permissions: set `Workflows` back to `No access` on the code-push PAT once `.github/workflows/monitor.yml` is stable, and delete unused tokens. Never modify the active GAS token.

\- Delete temporary local credential XML files under `%LOCALAPPDATA%` once cloud sync runs reliably.

\- Record the expiration date of the GAS PAT in a calendar (set a reminder one week early) to prevent silent schedule stops.



\## Gotchas



\- \*\*PAT missing `workflow` scope\*\*: Pushing changes to `.github/workflows/\*.yml` fails unless the Fine-grained PAT includes `Workflows: Read and write`. Remove that permission again after the push.

\- \*\*Can't find `Run workflow` button\*\*: Clicking \*\*Actions\*\* opens `All workflows`, which hides the dispatch button. Click the specific workflow name in the left sidebar first.

\- \*\*Can't find `Build and deployment` in Pages\*\*: Private repositories on free GitHub plans hide Pages deployment options. Switch to Public only after the pre-public leak scan passes.

\- \*\*Draft badge still visible after JS sets `hidden = true`\*\*: CSS rules like `display: inline-flex` or `display: inline-block` override the HTML `hidden` attribute. Add `.stage-badge\[hidden] { display: none !important; }` to fix it cleanly.

\- \*\*Browser shows old page after green checkmark\*\*: Always verify whether the latest commit was pushed (`git push origin main`), then test with `Ctrl + F5` or an incognito window to bypass stale CSS/JS cache.

\- \*\*OAuth `127.0.0.1` connection refused during `git push`\*\*: Keep the PowerShell window open until browser authorization finishes. If blocked by local firewall/antivirus, set `$env:GCM\_GITHUB\_AUTHMODES="device"` before running `git push origin main`.

\- \*\*Retired devices skewing cart counts\*\*: Prefer asking the reseller to unmanage retired devices in Jamf Pro; use `JAMF\_EXCLUDE\_IDS` in GitHub Secrets only as a temporary filter.

\- \*\*Do not use school admin accounts long-term\*\*: Transition to a dedicated read-only Jamf Pro API Client whenever the reseller or district office can issue one.



