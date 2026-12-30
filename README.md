# Garmin Dashboard

Explore a year of your own Garmin Connect data on your computer. The dashboard
shows running, activity, sleep, heart rate, stress, Body Battery and Garmin
fitness estimates. You can compare months, switch units and see how much data
each average represents.

## Run it on your computer

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/). It sets up Python and the project dependencies.
2. [Download the project ZIP](https://github.com/sujitsilas/python-garminconnect/archive/refs/heads/master.zip) and extract it into a permanent folder, or clone this repository.
3. Open Terminal or PowerShell **inside the extracted folder**, where you see `start.py`. Run

   ```sh
   uv run --locked start.py --install
   ```

4. In the browser, **sign in with your own Garmin Connect account**. If Garmin asks for verification, enter the code in the dashboard. The first sync can take several minutes. Leave the tab open. Select **Sync** to resume an interrupted download.
5. **Bookmark [Garmin Dashboard](http://127.0.0.1:8501/)** with **⌘D** on macOS or **Ctrl+D** on Windows and Linux. Name it “Garmin Dashboard”.

The bookmark points to this computer. `--install` starts the local server at
desktop login on macOS, Windows and Linux desktops that support XDG Autostart.
You can close the terminal. Keep the extracted folder and its environment in
place. Run the same command once per computer.

For a manual start without adding a login item, run `uv run --locked start.py`.
The bookmark needs the local server to be running. It cannot open a dashboard
on someone else's computer. When updating the code, restart the server to load
the new version. See [setup and troubleshooting](dashboard/README.md).

## Your account and data

- Use a trusted personal computer. Anyone who can access the local server on
  this computer while you're signed in can view your dashboard. Do not expose
  the port through a proxy, tunnel or public hosting service.
- The dashboard connects to Garmin through the independent
  [garminconnect Python client](https://pypi.org/project/garminconnect/0.3.23/).
  It saves a Garmin session and health data under `~/.garmin-dashboard/` in
  your home folder. Keep this directory private. The app does not save your
  Garmin password. Browser password managers are controlled by your browser.
- Use the account icon beside **Sync** to sign out, then sign in to switch
  accounts. Each Garmin profile has its own data. Sign-out keeps the local
  history and any saved OpenAI key. Close other open dashboard tabs when switching.
- **Astra insights** is optional. Preview the summary first. A report sends
  that summary and your question to OpenAI only when you request it. API usage
  is billed separately. On macOS, you can save a key in Keychain. Other systems
  support one-request entry.

## More options

See [the dashboard guide](dashboard/README.md) for the optional Mac app,
local refresh schedule, account privacy and troubleshooting. GitHub runs
offline checks on code changes. It never signs in or syncs your Garmin data.

For development, use `uv sync --locked`, `uv run --locked pytest`,
`uv run --locked ruff check .` and `uv run --locked ruff format --check .`.
The tests use simulated data and dedicated temporary directories.

This independent project is unaffiliated with Garmin. The original
[python-garminconnect](https://github.com/cyberjunky/python-garminconnect)
project is credited under the [MIT license](LICENSE).
