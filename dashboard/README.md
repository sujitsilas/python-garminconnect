# Dashboard guide

Start with the [installation and sign-in steps](../README.md). The dashboard
uses [http://127.0.0.1:8501/](http://127.0.0.1:8501/) on your own computer.
You can bookmark it in Chrome, Safari, Firefox or Edge.

## Read your trends

The default view shows **365 calendar days**, including today. Use the controls
at the top to choose a shorter period or switch between miles and kilometres.
Select a trend in **Overview** to change the main chart.

- The comparison uses the most recent 28 complete days and the 28 days before
  them. The 30-day view uses two 14-day periods. Today's partial data stays out
  of both comparisons.
- Averages use recorded readings. Check the day and night counts before
  comparing months. Boundary weeks and months include only the selected dates.
- **Running** includes every run in the totals. The two pace charts hide runs
  under 500 m by default. A switch lets you include them.
- Personal records span all time. Race predictions are Garmin's latest estimates.
  Sleep appears when Garmin has readings for the selected period.

## Optional Astra insights

Open **✦ Astra insights** and expand **Preview the exact metrics**. This shows
the numeric summary for your selected dates, with recent comparisons, monthly
trends, recognized records and any available Garmin estimates. The summary
excludes names, device IDs, routes and GPS coordinates.

On macOS, choose **Save on this Mac**, enter your [OpenAI API key](https://platform.openai.com/api-keys)
in the masked field and click **Save to Keychain**. The app and browser share
a separate entry per Garmin profile in your macOS login Keychain. The entry is named **Garmin Dashboard · OpenAI**.
You can choose **Use once** if you prefer to skip saving. No key is bundled
with the app, written to a project file or included in the local Garmin cache.
Windows and Linux use the one-request field.

Use **Manage saved key** to replace it or select **Remove saved key** and
confirm removal. This removes the local copy. Revoke a key in your OpenAI
account if you also want to deactivate it there.

Add an optional question and select **Send to OpenAI and generate insights**
to send the summary and your question to [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra).
API usage is billed separately. The dashboard retrieves the saved key for
that request and keeps the report in the current session. Saving a key,
opening the dashboard and syncing Garmin never trigger an OpenAI request.

Response storage is disabled. OpenAI's standard abuse-monitoring logs can retain
content for up to 30 days. See [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).
The rest of the dashboard works without an OpenAI account.

## Mac app and daily sync

The browser dashboard works without installing a native app. To build the
optional Mac window on macOS 14 or later, install Xcode Command Line Tools
and run the following in the project folder.

```sh
uv run --locked bash scripts/install-dashboard-app.sh
```

Open **Garmin Dashboard** in Spotlight or in your Applications folder. Press
⌘B to open the dashboard in your browser or ⌘R to reload. The window and browser
use the same local service. A copy of the app alone needs the original service
and project on that Mac.

Select **Sync** for a manual refresh. To also sync at 6 am local time on a Mac,
run `uv run --locked start.py --daily-sync`. This registers a separate user
LaunchAgent. It skips syncs when signed out. A daily sync never runs Astra.

## Local files and privacy

The active profile, cached metrics and Garmin session are under
`~/.garmin-dashboard/` in your home folder. New installations begin signed out.
The server selects a profile only after a successful Garmin login. It checks
the signed-in account before refreshing and keeps profiles in separate folders.
A new snapshot replaces the last complete dashboard only after a successful sync.
Historical daily downloads are reused for later refreshes.

Signing out removes the dashboard-managed Garmin session and leaves the data
on your computer. A previously linked external Garmin session stays under
the control of its original application. Remove any saved Astra key from
**Manage saved key** before signing out if you want it removed as well.

## Troubleshooting

- **Bookmark unavailable** — Run `uv run --locked start.py` in the project
  directory. After moving it, run the installer again. A different service on
  port 8501 needs to be stopped before this dashboard can use that address.
- **Sign-in expired** — Use the account button next to **Sync**, sign out and
  sign in again. Complete any outstanding consent prompts in Garmin Connect.
- **Sync interrupted or rate-limited** — Let any active sync finish. If Garmin
  asks you to wait, try **Sync** later. The last successful view remains available.
- **Stop automatic startup** — Use Login Items on macOS, Startup Apps on
  Windows, or your Linux desktop's startup settings. The Mac LaunchAgents are
  `com.garmin.dashboard.server` and the optional `com.garmin.dashboard.refresh`.
- **Logs** — Server and scheduled sync logs are under `~/.garmin-dashboard/`.
  Keep them private. Share only a redacted error summary when requesting help.
