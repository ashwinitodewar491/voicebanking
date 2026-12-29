# Voice bot load test

Each virtual user logs in, opens a real WebRTC voice session, waits for the welcome message, asks
spoken questions and times the replies. No browser is used.

## Setup (once)

From the repo root, in PowerShell:

```powershell
python -m venv load-test\.venv
load-test\.venv\Scripts\python -m pip install -r load-test\requirements.txt
```

Then create `.env` in the project root with the addresses, phone numbers and OTP. The Java tests use the same
file, and the main `README.md` lists the settings. Git ignores that file: never commit it.
An environment variable with the same name wins over the file. To keep the file somewhere else, put its full
path in the environment variable `VB_ENV_FILE`.

## Run

```powershell
load-test\.venv\Scripts\python load-test\voice_load_test.py --users 5 --duration 300 --ramp-up 30
```

Ctrl+C stops early and still writes the reports.

| Option | Default | Meaning |
|---|---|---|
| `--users` | 1 | Users talking to the bot at the same time |
| `--duration` | 60 | Seconds during which new questions are asked |
| `--ramp-up` | 10 | Seconds over which the users are started |
| `--turns` | 3 | Questions per session before reconnecting |
| `--think-time` | 2 | Pause between questions, in seconds |
| `--phones` | `VB_LOAD_PHONES` | Login numbers, **one per user**: comma-separated, or a text file with one per line |
| `--otp` | `VB_LOAD_OTP` | OTP used to log in |
| `--env` | stage | `stage`, `dev` or `prod`. Prod also needs `--allow-prod`; agree it with the dev/infra team first |
| `--questions` | `questions.txt` | File with one `kind \| question` per line, under `[language]` headings |
| `--languages` | en | `all`, or a list such as `hi,ta,bn` |
| `--output` | new folder in `target/voice-load` | Where to save the reports |
| `--debug` | off | Print every bot event |

`--help` lists the rest.

## Languages

`--languages all` uses the 9 the app offers under `/in`: English (`en`), Hindi (`hi`), Tamil (`ta`),
Kannada (`kn`), Telugu (`te`), Malayalam (`ml`), Bengali (`bn`), Marathi (`mr`) and Gujarati (`gu`).

Each session uses one language, and sessions take the languages in turn, so a run needs at least 9
sessions to cover them all. The summary then shows results per language. The script does not change the
language saved on the account.

## Things to know

- **Each user needs a different phone.** The bot allows one voice session per customer, and a second
  one disconnects the first. For more users, add registered test numbers to
  `VB_LOAD_PHONES`.
- **Don't use the same phones elsewhere during a run**, such as in the UI tests or the app, for the
  same reason.
- **Keep questions read-only.** Transfers change real balances in the test data.
- **Go up in steps:** 1, 3, 5, 10, 20 users. Tell the dev/infra team first, since every question uses
  the speech and AI services.

## Results

Printed at the end and saved in `target/voice-load/<date-time>/`. Each run first deletes the reports of earlier runs, so
only the latest is left. Copy a report elsewhere if you want to keep it.
The spoken questions are cached in `target/voice-load/audio` and kept.


- `report.html`: **start here.** Every misunderstood or wrong reply, with the phone number logged in, what
  was asked, what the bot heard, what was expected and what it returned
- `junit.xml`: the same results as test cases, for Jenkins
- `summary.txt`: totals, p50/p95 timings, errors
- `questions.csv`: every question, what the bot heard, its reply and the timings
- `sessions.csv`: every session, connect time and error

"Questions answered" means the bot replied. "Reply check" says whether the reply was right:

- **Correct**: the balance or transactions match the customer's real bank data
- **Misunderstood**: the bot translated the question into something else, such as "trades" for "transactions"
- **Wrong answer**: understood, but the reply does not match the bank data
- **No reply**: nothing usable came back in time
- **Check by hand**: cannot be decided automatically
- **Not checked**: the question has no kind, or the bank data could not be read

Loans can't be looked up, so those replies are only checked for a list of loans. The reports contain phone
numbers, balances and transactions, so take care who you share them with.

All reply times count from the moment the user stops speaking:

- **Speech to text**: the bot's transcript arrives
- **First bot voice**: the bot first speaks, often "one moment please"
- **Answer**: the real answer starts. This is the main number to track

The script holds the button for 1 second after speaking (`--trailing-silence`), so part of each reply
time is that wait. Keep it the same between runs you compare.

A "this PC fell behind" warning means the load machine is overloaded and the timings can't be trusted.

The script copies how the web app connects, so it may need updating if that changes.

## Run it from Jenkins

1. New Item > Pipeline > "Pipeline script from SCM", pick this repo and branch.
2. Set Script Path to `load-test/Jenkinsfile` and save.
3. Give the job the settings listed in the main `README.md`, in one of these ways:
   - keep a `.env` file on the server, outside the workspace, and set `VB_ENV_FILE` to its full path
     (Manage Jenkins > System > Global properties > Environment variables)
   - have your vault provide them as environment variables with the same names
4. Build once. The first build only has the default values; after it, "Build with Parameters" appears.

Set the users, duration, languages and environment there. The build page then shows "Voice Load Test
Report" and the test results. Misunderstood, wrong or missing replies make the build UNSTABLE; it is
FAILED if nothing was answered. The agent needs Windows, Python 3.12 and internet access, plus the JUnit
and HTML Publisher plugins.
