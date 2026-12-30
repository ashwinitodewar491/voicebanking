# Voice Banking — Automation Suite

API, UI/voice and load test automation for the Voice Banking platform.  
**Current coverage: 9 APIs (60 test methods) + 15 UI/voice test classes (71 test methods), stage and prod (dev for UI only), plus a load test for the voice bot ([load-test/README.md](load-test/README.md)).**

> Before the first run, create `.env` in the project root (see [Environments](#environments)). Without it, tests stop with a message naming the missing setting.

---

## Quick Start

```bash
# Run all tests — defaults to prod URL
mvn clean test

# Run smoke suite against prod
mvn clean test -DtestGroups=smoke -Denv=prod

# Run smoke suite against stage
mvn clean test -DtestGroups=smoke -Denv=stage

# Run full regression against stage
mvn clean test -DtestGroups=regression -Denv=stage

# Run all UI tests
mvn clean test -DtestGroups=ui

# Run just the voice balance-inquiry regression suite (44 queries)
mvn clean test -DtestGroups=botverification

# Run just the voice transfer-money regression suite
mvn clean test -DtestGroups=botverificationTransferMoney

# Run a UI test headed (visible browser) instead of the CI default (headless)
mvn clean test -Dtest=UI7_BalanceInquiryTest -Dheadless=false

# Run against stage, headed, one class, one group
mvn clean test -Dtest=UI9_LoanInquiryTest -Dheadless=false -Denv=stage -DtestGroups=smoke
```

> `-Dtest=SomeClass` bypasses `testng.xml` entirely (Surefire builds its own ad-hoc suite), so a
> plain `mvn clean test` with no `-Dtest` is the only way to run everything in `testng.xml`,
> including `UI12_MultilingualVoiceQueryTest` — its own `@Test` groups don't include
> `regression`, only `ui`/`smoke`/`multilingual`/`localeSwitchCheck`, so `-DtestGroups=regression` alone skips it.

---

## Technology Stack

| Component | Technology | Version |
|---|---|---|
| Language | Java (Eclipse Temurin) | 21 |
| Build | Maven | 3.8+ |
| Test Framework | TestNG | 7.11 |
| HTTP Client (API tests) | Java `java.net.http.HttpClient`, via `APIClient` | 21 built-in |
| Browser (UI tests) | Playwright for Java, Chromium | 1.50 |
| Speech for voice tests | `edge-tts` + `ffmpeg` | — |
| JSON Parsing | Jackson Databind | 2.16.0 |
| Reports | Extent Reports + own dashboard (`src/main/java/.../report`) | 5.1 |
| Voice load test | Python 3, `aiortc`, `edge-tts` | see `load-test/requirements.txt` |
| CI/CD | Jenkins Declarative Pipeline, GitHub Actions | — |

---

## Code Flow

```mermaid
flowchart TD
    A[Backend Deploy\nor Frontend Deploy] --> B[Trigger Jenkins Job]
    B --> C["Parameters:\nENV = prod | stage\nSUITE = smoke | regression"]
    C --> D[Checkout code from SCM]
    D --> E["mvn clean test\n-DtestGroups=SUITE -Denv=ENV"]
    E --> F["Endpoints.getBaseUrl()\nreads -Denv system property\nreturns prod or stage URL"]
    F --> G["Maven Surefire Plugin\nreads testng.xml\nfilters by groups property"]
    G --> H["TestNG Runner\ndiscovers annotated test methods"]
    H --> I["BaseApiPage\n@BeforeMethod alwaysRun=true\nnew APIClient(Endpoints.getBaseUrl())"]
    I --> J{Group Selected}
    J -->|smoke| K["12 API tests\n+ a quick subset of every UI class"]
    J -->|regression| L["60 API tests\n+ UI tests"]
    J -->|api| L
    K --> M["APIClient\njava.net.http.HttpClient\nHTTP POST to API server"]
    L --> M
    M --> N["API Server\nstaging or prod"]
    N --> O[JSON Response]
    O --> P["TestNG Assertions\nstatus · statusCode · data fields\nbusiness rules"]
    P --> Q["target/surefire-reports/*.xml"]
    Q --> Q2["DashboardGenerator\nexec-maven-plugin, bound to test phase\nruns even after failures (testFailureIgnore=true)"]
    Q2 --> Q3["target/dashboard-report/index.html"]
    Q --> R["Jenkins JUnit Plugin\nPublish test results"]
    R --> S{Result}
    S -->|Pass| T[Build SUCCESS]
    S -->|Fail| U[Build UNSTABLE + echo log]
```

---

## Test Groups

Counts are test methods; a data-driven method runs once per row.

| Group | Tests | Purpose |
|---|---|---|
| `smoke` | 32: at least one from every API class and every UI class | Quick check after any deploy |
| `sanity` | 3: one each from UI7, UI8, UI9 | Smallest voice check (GitHub Actions only) |
| `regression` | 121: all API tests + all UI classes except UI12 | Full regression |
| `api` | 59: all API tests except `API1.testValidateAccountDetails`, which is missing the group | All API tests |
| `ui` | 70: UI1–UI15, except UI12's locale-switch check | All UI tests |
| `negative` | 40: API error cases + UI13, UI15 | Invalid input and rejection cases |
| `security` | 5: UI13, UI14, UI15 | Voice-print authorization |
| `botverification` | 23: UI7, UI8, UI9 + UI13 | Voice/bot-response suites |
| `botverificationTransferMoney` | 2: UI10 | Transfer-money voice suite |
| `multilingual` | 6: UI12, UI13, UI15 | Non-English voice queries |
| `localeSwitchCheck` | 1: UI12 | Temporary check of language switching |

---

## Environments

URLs and phone numbers are not kept in the repo. Create a file named `.env` in the project root with one `NAME=value` per line; git ignores it, so never commit it. An environment variable with the same name wins over the file.

| Setting | What it is |
|---|---|
| `VB_STAGE_API_URL`, `VB_PROD_API_URL` | Banking API addresses |
| `VB_STAGE_UI_URL`, `VB_DEV_UI_URL`, `VB_PROD_UI_URL` | Web app addresses |
| `VB_CUSTOMER_A_PHONE` | Test customer with savings and current accounts |
| `VB_CUSTOMER_B_PHONE`, `VB_CUSTOMER_C_PHONE` | Test customers with savings only |
| `VB_PROD_VOICE_URL` | Load test only: prod voice address |
| `VB_LOAD_PHONES` | Load test only: login numbers, comma-separated, at least one per user |
| `VB_LOAD_OTP` | Load test only: OTP used to log in |

| Environment | API address | UI address | How selected |
|---|---|---|---|
| `prod` | `VB_PROD_API_URL` | `VB_PROD_UI_URL` | `-Denv=prod`, or no flag at all |
| `stage` | `VB_STAGE_API_URL` | `VB_STAGE_UI_URL` | `-Denv=stage` |
| `dev` | none, uses prod | `VB_DEV_UI_URL` | `-Denv=dev` |

With no `-Denv`, tests run against **prod**. Pass `-Denv=stage` for anything that changes data, such as UI10's transfers.

---

## Project Structure

```
voicebanking/
├── src/test/java/com/voicebanking/
│   ├── DataText/
│   │   ├── Constants.java          # Test data, expected values; phone numbers come from .env
│   │   ├── Endpoints.java          # API paths; picks API and UI addresses from .env by -Denv
│   │   ├── VoiceQueries.java       # Spoken query text for voice tests (English)
│   │   ├── MultilingualVoiceQueries.java # Hindi and Bengali queries for UI12
│   │   └── BotResponsePatterns.java # Regex patterns for bot responses (Balance, Transactions, Loans)
│   ├── listeners/TestListener.java # Extent report, trackers
│   ├── utils/
│   │   ├── EnvConfig.java          # Reads settings from environment variables, then .env
│   │   ├── APIClient.java          # HTTP client for API tests
│   │   ├── GroundTruthApi.java     # API values that UI tests compare the bot's answer with
│   │   ├── TtsUtil.java, tts/      # Generates WAV files for fake-mic voice input, voice variations, audio effects
│   │   ├── VoiceEnrollment.java    # Walks the voice registration steps
│   │   ├── ScreenshotUtil.java     # Failure screenshots for the reports
│   │   ├── SessionEndedTracker.java # Counts + timestamps "Session Ended" recoveries across a run
│   │   ├── NoResponseTracker.java  # Counts + timestamps blank/stuck-Processing bot responses across a run
│   │   └── WelcomeMessageTracker.java # Counts missing welcome messages after a language switch
│   ├── pages/
│   │   ├── BaseApiPage.java        # @BeforeMethod — creates APIClient
│   │   ├── BasePage.java           # Shared Playwright browser setup for non-voice UI tests
│   │   ├── HomePage.java, WelcomePage.java, OtpPage.java, LanguagePage.java, VoiceRegistrationPage.java
│   ├── tests/api/
│   │   ├── API1_GetAccountListTest.java
│   │   ├── API2_GetCustomerInfoTest.java
│   │   ├── API3_GetAccountBalanceTest.java
│   │   ├── API4_GetBeneficiariesListTest.java
│   │   ├── API5_GetTransactionsListTest.java
│   │   ├── API6_TransferMoneyTest.java
│   │   ├── API8_GetLoanStatementTest.java
│   │   ├── API9_GetLoanOverdueDetailsTest.java
│   │   └── API10_GetLoanSummaryListTest.java
│   └── tests/ui/
│       ├── base/BaseVoiceTest.java # Chromium + fake-mic lifecycle, shared runVoiceQuery() flow
│       ├── UI1_WelcomePageTest.java
│       ├── UI2_LoginTest.java
│       ├── UI3_OtpTest.java
│       ├── UI4_LanguageTest.java
│       ├── UI5_VoiceRegistrationTest.java
│       ├── UI6_HomePageTest.java
│       ├── UI7_BalanceInquiryTest.java        # 44-query voice balance-inquiry regression suite
│       ├── UI8_TransactionHistoryTest.java    # Voice transaction-history regression suite
│       ├── UI9_LoanInquiryTest.java           # Voice loan-inquiry regression suite (shared session)
│       ├── UI10_TransferMoneyTest.java        # Voice transfer-money regression suite
│       ├── UI11_VoiceRegistrationAuthTest.java # Registered-voice vs. mismatched-voice auth check
│       ├── UI12_MultilingualVoiceQueryTest.java # Hindi and Bengali voice queries
│       ├── UI13_VoiceRegistrationNaturalVariationTest.java # How much the same voice can vary and still pass
│       ├── UI14_VoicePrintCrossAccountTest.java # One customer's voice must not unlock another's account
│       └── UI15_VoicePrintTransferAuthTest.java # Whether voice auth guards starting a transfer
├── src/main/java/com/voicebanking/report/ # Dashboard report generator
├── load-test/                      # Voice bot load test (Python), see load-test/README.md
├── .github/workflows/              # GitHub Actions: manual runs + daily stage smoke
├── .env                            # Your URLs and phone numbers (git-ignored, never committed)
├── testng.xml                      # Suite — all API + UI classes
├── Jenkinsfile                     # CI pipeline
├── pom.xml                         # Maven config
├── skills.md                       # AI skills — tool-agnostic rules for API AND UI/voice test generation
├── TEST_PLAN.md                    # Full test plan + roadmap (API + UI)
├── QUICK_REFERENCE.md              # Commands cheat sheet (API + UI)
├── MICROPHONE_TESTING_GUIDE.md     # Voice/microphone reference
└── BDD_FRAMEWORKS_GUIDE.md         # BDD options reference (API + UI)
```

---

## API Coverage

| API | Endpoint | Groups | Auto |
|---|---|---|---|
| 1 — Account List | POST `/api/v1/accounts/list` | smoke, regression, api | ✅ |
| 2 — Customer Info | POST `/api/v1/customers/info` | smoke, regression, api | ✅ |
| 3 — Account Balance | POST `/api/v1/accounts/balance` | smoke, regression, api | ✅ |
| 4 — Beneficiaries | POST `/api/v1/beneficiaries/list` | regression, api | ✅ |
| 5 — Transactions | POST `/api/v1/transactions/list` | regression, api | ✅ |
| 6 — Transfer Money | POST `/api/v1/transactions/transfer` | smoke, regression, api | ✅ |
| 7 — (out of scope) | — | — | — |
| 8 — Loan Statement | POST `/api/v1/loans/statement` | regression, api | ✅ |
| 9 — Loan Overdue | POST `/api/v1/loans/overdue` | regression, api | ✅ |
| 10 — Loan Summary | POST `/api/v1/loans/summary` | regression, api | ✅ |
| 11–13 — (out of scope) | — | — | — |

---

## UI / Voice Coverage

| Screen | Test Class | Groups | Auto |
|---|---|---|---|
| Welcome / phone entry | UI1_WelcomePageTest | ui, regression | ✅ |
| Login | UI2_LoginTest | ui, regression | ✅ |
| OTP | UI3_OtpTest | ui, regression | ✅ |
| Language selection | UI4_LanguageTest | ui, regression | ✅ |
| Voice registration | UI5_VoiceRegistrationTest | ui, regression | ✅ |
| Home screen | UI6_HomePageTest | ui, regression | ✅ |
| Voice balance inquiry (44 queries) | UI7_BalanceInquiryTest | ui, regression, botverification | ✅ |
| Voice transaction history | UI8_TransactionHistoryTest | ui, regression, botverification | ✅ |
| Voice loan inquiry (76 queries) | UI9_LoanInquiryTest | ui, regression, botverification | ✅ |
| Voice money transfer | UI10_TransferMoneyTest | ui, regression, botverificationTransferMoney | ✅ |
| Voice-auth (registered vs. mismatched voice) | UI11_VoiceRegistrationAuthTest | ui, regression, smoke | ✅ |
| Multilingual voice queries (Hindi, Bengali) | UI12_MultilingualVoiceQueryTest | ui, smoke, multilingual, localeSwitchCheck (not `regression` — run explicitly) | ✅ |
| Voice variation tolerance (pitch, pace, volume, effects) | UI13_VoiceRegistrationNaturalVariationTest | ui, regression, smoke, negative, security, botverification, multilingual | ✅ |
| Voice print is per account | UI14_VoicePrintCrossAccountTest | ui, regression, smoke, security | ✅ |
| Voice auth before a transfer | UI15_VoicePrintTransferAuthTest | ui, regression, smoke, negative, security, multilingual | ✅ |
| Beneficiary add / edit UI flow | — | — | 🔜 planned |

UI7–UI10 (and UI11's auth check) drive real speech via Chromium's `--use-file-for-fake-audio-capture` (a generated WAV per query), asserting the bot's response against regex patterns in `BotResponsePatterns` (`Balance`, `Transactions`, `Loans`). Shared machinery lives in `BaseVoiceTest`: session-drop reconnect + re-ask retries (`recoverFromSessionEndedIfPresent`, `MAX_REASK_ATTEMPTS`), account/loan disambiguation follow-ups, and — for UI7 and UI9 — a shared browser session across all rows in the class (`useSharedSession()`) instead of a fresh login per row, to cut regression runtime. UI8 deliberately stays on fresh-login-per-row after a shared-session filter-state leak was observed live. See [TEST_PLAN.md](TEST_PLAN.md) → Section 4 for details.

---

## Jenkins Pipeline

The `Jenkinsfile` in the repo root defines the pipeline.

**Parameters:**

| Parameter | Options | Default |
|---|---|---|
| `ENV` | `prod`, `stage` | `prod` |
| `SUITE` | `smoke`, `regression` | — |

**Jenkins needs the settings listed under [Environments](#environments)**, in one of these ways:

- keep a `.env` file on the server, outside the workspace, and set `VB_ENV_FILE` to its full path (Manage Jenkins > System > Global properties > Environment variables)
- have your vault provide them as environment variables with the same names

GitHub Actions reads them from repository secrets with the same names (Settings > Secrets and variables > Actions).

**Auto-trigger** — dev teams call this after deployment:
```bash
curl -X POST "http://JENKINS_URL/job/voicebanking-automation/buildWithParameters" \
  --user "username:api_token" \
  --data "token=voicebanking-trigger&ENV=stage&SUITE=smoke"
```

---

## Test Results

Results in `target/surefire-reports/`, `target/extent-report/index.html`, and `target/dashboard-report/index.html`.

```bash
# Run tests — Extent report and dashboard report both auto-generate
mvn clean test -Denv=stage

# Open Extent report (Windows)
start target\extent-report\index.html

# Open dashboard report (Windows)
start target\dashboard-report\index.html
```

The dashboard report (`DashboardGenerator`, bound to the Maven `test` phase via `exec-maven-plugin`) parses `target/surefire-reports`, matches each failed test to its `ScreenshotUtil` screenshot, and writes one self-contained `index.html` — module pass-rate breakdown, a searchable results table, and inlined failure screenshots, no `screenshots/` folder needed alongside it. It also surfaces two environment-stability signals that don't show up as ordinary failures (a session drop or a stuck response that a retry successfully recovered from still never fails the test): a "Session Drops" / "Bot No-Response" stat card plus a timestamped detail list for each, read from `target/session-ended-*.txt` / `target/no-response-*.txt` (written by `SessionEndedTracker`/`NoResponseTracker`, which only actually run when `TestListener` is registered — see the `@Listeners(TestListener.class)` note on `BaseVoiceTest`).

Voice test runs also record video via Playwright (`target/videos/*.webm`) — one continuous clip per browser context, so a `useSharedSession()` class (UI7, UI9) produces one video covering the whole run rather than one clip per row. Local only; `target/` is gitignored.

Maven Surefire runs with `testFailureIgnore=true`, so `mvn clean test` always completes (exit 0) even when tests fail — this is what lets the dashboard step run after a failing suite instead of the build stopping at Surefire. Whether a run had failures is read from the report contents (or the `junit` step in Jenkins), not the Maven exit code.

Jenkins publishes both reports as downloadable artifacts and as build-page links — **"Test Report"** (Extent) and **"Dashboard"** (dashboard report) — requires the HTML Publisher plugin.

---

## Voice Bot Load Test

`load-test/` holds a Python script that puts load on the voice bot itself, not the REST APIs. Each virtual user logs in, opens a real WebRTC voice session like the web app does, speaks questions in any of the 9 languages, and times every step. Afterwards it checks each reply against the customer's bank data and writes `report.html` and `junit.xml`. It has its own Jenkinsfile.

```powershell
load-test\.venv\Scripts\python load-test\voice_load_test.py --env stage --users 5 --duration 150 --languages "en,hi"
```

Setup, options and how to read the report: [load-test/README.md](load-test/README.md). Don't run it at the same time as the UI tests: they log in with the same numbers, and the bot allows one voice session per customer.

---

## Future: UI Automation Beyond Current Coverage

Login, OTP, language, voice registration, home screen, voice balance inquiry, voice transaction history, voice loan inquiry, voice money transfer, voice-auth, and multilingual voice queries are already automated (see UI/Voice Coverage above). Still planned:
- Beneficiary add / edit UI flow
- Cross-browser UI runs

See [TEST_PLAN.md](TEST_PLAN.md) → Section 4 for the full UI roadmap.

---

## Documentation

| File | Purpose |
|---|---|
| [README.md](README.md) | This file — start here |
| [skills.md](skills.md) | AI skills — tool-agnostic rules for API AND UI/voice test generation |
| [TEST_PLAN.md](TEST_PLAN.md) | Full test plan, strategy, roadmap (API + UI) |
| [QUICK_REFERENCE.md](QUICK_REFERENCE.md) | Commands cheat sheet, common issues (API + UI) |
| [load-test/README.md](load-test/README.md) | Voice bot load test: setup, options, report |
| [MICROPHONE_TESTING_GUIDE.md](MICROPHONE_TESTING_GUIDE.md) | Voice/microphone reference. Only the "Actual Implementation" section describes this project; the rest are general examples |
| [BDD_FRAMEWORKS_GUIDE.md](BDD_FRAMEWORKS_GUIDE.md) | BDD options for future consideration. Not adopted: the project uses TestNG, not JUnit |

---

**Status**: API automation complete ✅ | UI automation in progress 🔄 (Welcome/Login/OTP/Language/VoiceRegistration/Home + voice Balance/Transaction-History/Loan-Inquiry/Transfer/Auth/Multilingual/voice-print security done; Beneficiary UI flow + cross-browser runs planned) | Voice load test ✅  
**Java**: 21 | **Framework**: TestNG | **CI**: Jenkins, GitHub Actions
