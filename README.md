# ChangeWatch Local v2
A local Windows website-monitoring dashboard, independent of the hosted ChangeWatch.
No account, cloud database, API key, or paid service needed. Internet access is
required for actual website checks.

## Run on Windows (Python 3.12 or newer)
1. Extract the entire ZIP into a permanent writable folder, e.g. Documents\ChangeWatch.
2. If Python is not installed, install it from https://www.python.org/downloads/
   and enable the Python launcher / PATH option.
3. Double-click **START.bat**. It creates a local virtual environment, installs
   the included Python wheels offline, and opens the browser at
   http://127.0.0.1:8765.
4. Leave the command window open while using the dashboard. Ctrl+C stops it.

From a terminal on macOS/Linux, use:
```
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links wheels -r requirements.txt
.venv/bin/python server.py
```

## Updating from version 1
Close the existing ChangeWatch command window and stop any scheduled check.
Back up the existing data folder. Extract the ZIP and copy the contents of
its ChangeWatch_Local folder into your existing ChangeWatch folder (replace
the code files when prompted). Do not delete or replace the existing data/
or .venv/ folders. The database migration adds the loading-method column
without changing saved values or history. Restart START.bat.

## Browser rendering (JavaScript-loaded pages)
1. Run START.bat once if this is a fresh installation, then stop it.
2. Double-click INSTALL_BROWSER.bat to install the Playwright package
   (Internet required; it uses your installed Chrome or Microsoft Edge).
   If Chrome/Edge cannot launch, run:
   `.venv\Scripts\python.exe -m playwright install chromium`
3. Start START.bat. When adding a tracker, choose
   **Browser rendering (JavaScript)** under Page loading method.
4. Enter the exact CSS selector. Browser mode waits for it and renders the
   page with JavaScript in a fresh isolated browser, without login credentials.
   Preview before saving. For existing HTML-mode failed trackers, create a
   replacement browser-mode tracker and remove the failed tracker only if
   you no longer need its history.

Example: Flipkart Microsoft Rewards
- URL: https://rewards.bing.com/redeem/sku/000885000034
- Type: Product price (numeric points)
- CSS selector: main p.text-pageHeader
- Loading method: Browser rendering (JavaScript)
The selector matched one element on the public rendered page when inspected.
It returned 19,320 points, not rupees. Direct checks on your PC may differ.

Browser mode does not sign in, solve CAPTCHAs, or bypass site controls.
Sites that restrict access or require interactive actions may still fail.
Browser mode is slower than Fast HTML and requires a specific CSS selector.
The daily task uses the saved loading method.

## Use
- Add a name, public HTTPS URL, and a tracker type.
- Price: leave selector blank for structured product prices, or inspect the
  exact price element in DevTools and specify its CSS selector (e.g. #price).
- Phrase: e.g. Out of stock; optional selector scopes the search. The result
  is phrase present/not found, not a guarantee that inventory exists.
- Text: provide a CSS selector such as .availability or #notice. It must match
  exactly one element. CSS selectors use BeautifulSoup/Soup Sieve.
- Preview checks the extraction without changing saved values. Save, then
  click Check now for the baseline. Check all websites refreshes all trackers.
- Changed compares with the previous successful reading, No change means
  equal, and Check failed means we could not confidently read the page.
  The last successful reading survives errors. Last change remains visible
  even if a subsequent check is unchanged. History retains up to 90 checks
  per tracker; up to 15 trackers can be saved.
- Fast HTML reads server-returned HTML. Browser mode supports many JavaScript pages. Login, CAPTCHA, blocked or ambiguous pages may still fail. No circumvention or checkout actions.

## Daily check at 8 AM
After starting once, open Windows Task Scheduler (taskschd.msc):
1. Create Basic Task, name: ChangeWatch Daily.
2. Choose Daily, time 08:00, then Start a program.
3. Browse to the extracted folder and choose CHECK_DAILY.bat.
4. Finish. Optionally open Properties > Settings and enable
   "Run task as soon as possible after a scheduled start is missed."
5. Right-click the task, Run to verify. Open data\daily.log and the dashboard.

The task is not installed automatically. Your PC must be awake, connected to
the Internet and able to run the task. The browser and the dashboard server
may be closed: the batch file checks and updates the same SQLite database.
On macOS/Linux run .venv/bin/python /absolute/path/server.py --check with a daily
cron job. Manual Windows checks: double-click CHECK_DAILY.bat.

## Saved data & backup
Tracker setup, checks and last successful results are stored in
`data/changewatch.sqlite3` inside the extracted project folder; closing the
browser or restarting the computer does not lose them. The local system and
hosted app have separate databases. Stop the server and any scheduled checks
before copying/backing up the whole data folder. Do not commit your data folder
to GitHub. Use the included .gitignore. This ZIP contains no user data.

## Source / technologies
- index.html: HTML5, CSS3, vanilla JavaScript (dashboard)
- server.py: Python HTTP server, urllib, SQLite; BeautifulSoup/Soup Sieve for HTML/CSS selectors; optional Playwright for JavaScript rendering
- schema.sql: SQLite database structure
- START.bat, CHECK_DAILY.bat, INSTALL_BROWSER.bat: launch, scheduled checks and browser support
- requirements.txt / wheels: pinned dependencies and offline installers
- tests.py: deterministic extraction and database regression tests

This is designed for use only on your own computer, listens on 127.0.0.1
and is not a public hosting server. Do not expose it on a LAN or Internet.
