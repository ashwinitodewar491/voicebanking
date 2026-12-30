# Voice Banking — Quick Reference

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Java (Eclipse Temurin) | 21 | Set `JAVA_HOME` to JDK 21 path |
| Maven | 3.8+ | `mvn -version` to verify |
| Git | Any | For source checkout |
| `edge-tts`, `ffmpeg` | Any | On PATH, for voice tests (`pip install edge-tts`) |
| Python | 3.11+ | Load test only, see `load-test/README.md` |
| `.env` | — | In the project root, with the settings listed in README.md → Environments. Never commit it |

---

## Running Tests Locally

### Run all tests
```bash
mvn clean test
```

### Run by group
```bash
# Smoke only — quick check (32 methods: some from every API and UI class)
mvn clean test -DtestGroups=smoke

# Full regression — all 9 APIs (60 test methods) + all UI classes except UI12
mvn clean test -DtestGroups=regression

# All API tests
mvn clean test -DtestGroups=api

# All UI tests (UI1-UI15) — note: -Dtest=SomeClass below bypasses testng.xml/groups entirely
mvn clean test -DtestGroups=ui

# Voice balance/transaction-history/loan-inquiry bot-response regression suites (UI7, UI8, UI9)
mvn clean test -DtestGroups=botverification

# Voice transfer-money bot-response regression suite (UI10)
mvn clean test -DtestGroups=botverificationTransferMoney

# Multilingual voice queries (UI12, plus some UI13 and UI15) — UI12 is NOT in -DtestGroups=regression
mvn clean test -DtestGroups=multilingual

# Voice-print security checks (UI13, UI14, UI15)
mvn clean test -DtestGroups=security

# Error and rejection cases (API + UI13, UI15)
mvn clean test -DtestGroups=negative
```

### Voice bot load test
```powershell
load-test\.venv\Scripts\python load-test\voice_load_test.py --env stage --users 5 --duration 150 --languages "en,hi"
```
Setup and options: `load-test/README.md`. Each run deletes the previous run's reports. Don't run it at the same time as the UI tests.

### Run a UI test headed (visible browser)
```bash
# CI defaults to headless=true — override locally to watch the browser
mvn clean test -Dtest=UI7_BalanceInquiryTest -Dheadless=false
```

### Run against a specific environment
```bash
# Stage
mvn clean test -DtestGroups=smoke -Denv=stage

# Prod (also the default when -Denv is omitted)
mvn clean test -DtestGroups=smoke -Denv=prod
```

### Run a single test class
```bash
mvn test -Dtest=API1_GetAccountListTest
mvn test -Dtest=API6_TransferMoneyTest
mvn test -Dtest=UI7_BalanceInquiryTest
mvn test -Dtest=UI9_LoanInquiryTest -Dheadless=false -Denv=stage -DtestGroups=smoke
```

> Note: `-Dtest=SomeClass` makes Surefire build its own ad-hoc suite instead of reading
> `testng.xml` — so `TestListener` (registered there via a suite-level `<listener>` tag) would
> silently never run for any `-Dtest=` invocation, and with it `SessionEndedTracker`/
> `NoResponseTracker`/the Extent report. `BaseVoiceTest` now also carries `@Listeners(TestListener.class)`
> directly on the class specifically to make `-Dtest=` runs work correctly too — if a similar gap
> ever resurfaces (e.g. target/extent-report/ missing after a `-Dtest=` run), check for a listener
> that's only declared in testng.xml.

### Skip tests during build
```bash
mvn clean install -DskipTests
```

---

## Jenkins Pipeline

### Manual trigger (from Jenkins UI)
1. Open the automation job → **Build with Parameters**
2. Set `ENV` = `stage` or `prod`
3. Set `SUITE` = `smoke` or `regression`
4. Click **Build**

### What each combination runs

| ENV | SUITE | What runs |
|---|---|---|
| stage | smoke | Some tests from every API and UI class (32 methods) — quick check |
| stage | regression | All 9 APIs + all UI classes except UI12 (see note below) |
| prod | smoke | Same as stage smoke, against prod |
| prod | regression | All 9 APIs + all UI classes except UI12 (see note below) |

Jenkins `SUITE` currently offers `smoke`/`regression` only. To run just `botverification`, `botverificationTransferMoney`, `multilingual`, or `ui` via CI, trigger manually with e.g. `mvn clean test -DtestGroups=botverification` (or add it as a Jenkins `SUITE` choice — see Jenkinsfile).

`UI12_MultilingualVoiceQueryTest`'s `@Test` methods carry `ui`/`smoke`/`multilingual`/`localeSwitchCheck` groups, not `regression` — so it's part of `testng.xml` but `-DtestGroups=regression` skips it. Run it with `-DtestGroups=multilingual` (or `ui`, or a plain `mvn clean test` with no group filter, which runs everything in `testng.xml` regardless of group).

### Settings Jenkins needs
URLs and phone numbers come from `.env` (settings are listed in README.md) or from environment variables, and are selected via `-Denv`. On Jenkins, set `VB_ENV_FILE` to the full path of a `.env` file on the server, or have the vault provide the settings as environment variables.

---

## Test Coverage Summary

| API | Test Class | Groups | Test Count |
|---|---|---|---|
| API | Test Class | Test Count | Of which smoke | Of which negative |
|---|---|---|---|---|
| 1 — Account List | API1_GetAccountListTest | 5 | 2 | 3 |
| 2 — Customer Info | API2_GetCustomerInfoTest | 5 | 2 | 3 |
| 3 — Account Balance | API3_GetAccountBalanceTest | 6 | 2 | 4 |
| 4 — Beneficiaries | API4_GetBeneficiariesListTest | 6 | 1 | 3 |
| 5 — Transactions | API5_GetTransactionsListTest | 10 | 1 | 4 |
| 6 — Transfer Money | API6_TransferMoneyTest | 7 | 1 | 6 |
| 8 — Loan Statement | API8_GetLoanStatementTest | 9 | 1 | 4 |
| 9 — Loan Overdue | API9_GetLoanOverdueDetailsTest | 5 | 1 | 3 |
| 10 — Loan Summary | API10_GetLoanSummaryListTest | 7 | 1 | 3 |

Every API test is in `regression` and `api` (except `API1.testValidateAccountDetails`, which has no `api` group yet).

**Smoke total: 12 methods | Regression total: 60 methods**

---

## UI / Voice Test Coverage Summary

| Class | Groups | Covers |
|---|---|---|
| UI1_WelcomePageTest | ui, regression | Phone entry, OTP trigger |
| UI2_LoginTest | ui, regression | Login flow |
| UI3_OtpTest | ui, regression | OTP verification |
| UI4_LanguageTest | ui, regression | Language selection |
| UI5_VoiceRegistrationTest | ui, regression | Voice registration screen |
| UI6_HomePageTest | ui, regression | Home screen elements, one mocked voice query |
| UI7_BalanceInquiryTest | ui, regression, botverification | 44 real voice balance queries via fake-mic WAV, incl. account disambiguation with retry; shared browser session across rows |
| UI8_TransactionHistoryTest | ui, regression, botverification | 36 voice transaction-history queries (some marked `SkipException`-skipped, known not working — see class for the current list) + known-account rows; fresh login per row deliberately (a shared-session filter-state leak was observed live) |
| UI9_LoanInquiryTest | ui, regression, botverification | 76 voice loan-inquiry queries, incl. which-loan disambiguation and a "what would you like to know" detail-category walk (EMI/tenure/interest/outstanding/next-EMI-due/loan-amount) in one conversation; shared browser session across rows |
| UI10_TransferMoneyTest | ui, regression, botverificationTransferMoney | Voice money-transfer queries |
| UI11_VoiceRegistrationAuthTest | ui, regression, smoke | Registered-voice vs. mismatched-voice balance-query authorization |
| UI12_MultilingualVoiceQueryTest | ui, smoke, multilingual, localeSwitchCheck (not regression) | Hindi and Bengali voice queries |
| UI13_VoiceRegistrationNaturalVariationTest | ui, regression, smoke, negative, security, botverification, multilingual | Same voice with pitch, pace, volume and audio effects changed: which variations still pass |
| UI14_VoicePrintCrossAccountTest | ui, regression, smoke, security | One customer's voice must not unlock another customer's balance |
| UI15_VoicePrintTransferAuthTest | ui, regression, smoke, negative, security, multilingual | Whether voice auth guards starting a transfer (customer with no beneficiary, so no money moves) |

UI7–UI9 also each have one `sanity` test, used by the GitHub Actions run.

**UI/voice total: 15 test classes, 71 test methods**

---

## Project Structure

```
voicebanking/
├── src/test/java/com/voicebanking/
│   ├── DataText/
│   │   ├── Constants.java          # Test data (IDs, expected values); phone numbers come from .env
│   │   ├── Endpoints.java          # API endpoint paths; API and UI addresses come from .env
│   │   ├── VoiceQueries.java, MultilingualVoiceQueries.java # Spoken query text for voice tests
│   │   └── BotResponsePatterns.java # Regex patterns for bot responses
│   ├── utils/
│   │   ├── EnvConfig.java          # Reads settings from environment variables, then .env
│   │   ├── APIClient.java          # HTTP client for API tests
│   │   ├── GroundTruthApi.java     # API values UI tests compare the bot's answers with
│   │   ├── VoiceEnrollment.java, tts/ # Voice registration steps; voice variations and audio effects
│   │   ├── TtsUtil.java            # Generates/deletes WAV files for fake-mic voice input
│   │   ├── SessionEndedTracker.java # Counts + timestamps "Session Ended" recoveries across a run
│   │   └── NoResponseTracker.java  # Counts + timestamps blank/stuck-Processing bot responses across a run
│   ├── pages/
│   │   ├── BaseApiPage.java        # @BeforeMethod setUp() — creates APIClient
│   │   ├── BasePage.java           # Shared Playwright browser setup for non-voice UI tests
│   │   └── HomePage.java, WelcomePage.java, OtpPage.java, LanguagePage.java, VoiceRegistrationPage.java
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
│       ├── base/BaseVoiceTest.java # Chromium + fake-mic lifecycle, shared runVoiceQuery() flow, video recording
│       ├── UI1_WelcomePageTest.java ... UI6_HomePageTest.java
│       ├── UI7_BalanceInquiryTest.java        # 44-query voice balance-inquiry regression suite
│       ├── UI8_TransactionHistoryTest.java    # Voice transaction-history regression suite
│       ├── UI9_LoanInquiryTest.java           # Voice loan-inquiry regression suite
│       ├── UI10_TransferMoneyTest.java        # Voice transfer-money regression suite
│       ├── UI11_VoiceRegistrationAuthTest.java # Registered-voice vs. mismatched-voice auth check
│       ├── UI12_MultilingualVoiceQueryTest.java # Hindi and Bengali voice queries
│       └── UI13_... UI14_... UI15_...           # Voice-print security checks
├── load-test/                      # Voice bot load test (Python) + its own Jenkinsfile
├── .env                            # Your URLs and phone numbers (git-ignored)
├── testng.xml                      # Suite definition (all API + UI classes)
├── Jenkinsfile                     # CI pipeline (ENV + SUITE params)
├── pom.xml                         # Maven config (Java 21, TestNG, Playwright)
├── skills.md                       # AI skills — rules for both API and UI/voice test generation
├── TEST_PLAN.md                    # Full test plan + roadmap (API + UI)
├── QUICK_REFERENCE.md              # This file
├── README.md                       # Getting started
├── MICROPHONE_TESTING_GUIDE.md     # Voice/microphone reference
└── BDD_FRAMEWORKS_GUIDE.md         # BDD options reference (API + UI)
```

---

## API Endpoints

| API | Method | Endpoint | Key Request Fields |
|---|---|---|---|
| 1 — Account List | POST | `/api/v1/accounts/list` | `customerId` |
| 2 — Customer Info | POST | `/api/v1/customers/info` | `customerId` |
| 3 — Account Balance | POST | `/api/v1/accounts/balance` | `accountId`, `customerId`, `accountType` |
| 4 — Beneficiaries | POST | `/api/v1/beneficiaries/list` | `customerId`, `accountId` |
| 5 — Transactions | POST | `/api/v1/transactions/list` | `accountId`, `toDate`, `page`, `size` |
| 6 — Transfer | POST | `/api/v1/transactions/transfer` | `customerId`, `fromAccountId`, `beneficiaryId`, `amount` |
| 8 — Loan Statement | POST | `/api/v1/loans/statement` | `accountId`, `fromDate`, `toDate`, `page`, `size` |
| 9 — Loan Overdue | POST | `/api/v1/loans/overdue` | `accountId` |
| 10 — Loan Summary | POST | `/api/v1/loans/summary` | `customerId` |

---

## Test Data

Customer IDs, account IDs and expected values are in `DataText/Constants.java`. Phone numbers are in `.env`:

| Setting | Customer |
|---|---|
| `VB_CUSTOMER_A_PHONE` | Savings and current accounts, two loans. Used unregistered by the voice query suites |
| `VB_CUSTOMER_B_PHONE` | Savings only, no loans. Used by the voice-print tests |
| `VB_CUSTOMER_C_PHONE` | Savings only. Used by the voice-print tests |

---

## Test Results & Reports

### How the reports work

Two self-contained HTML reports generate automatically on every `mvn clean test` run — no server needed, open either in any browser, attach to an email.

| Report | Generated by | Output |
|---|---|---|
| Extent Report | `TestListener` (TestNG listener, runs inside the test JVM) | `target/extent-report/index.html` |
| Dashboard Report | `DashboardGenerator` (`exec-maven-plugin`, bound to Maven's `test` phase, runs after Surefire) | `target/dashboard-report/index.html` |

The dashboard report parses `target/surefire-reports`, groups results by module (API class group, e.g. "Accounts"), and inlines the `ScreenshotUtil` screenshot for each failed test directly into the HTML (base64 data URI) — searchable results table included.

Maven Surefire runs with `testFailureIgnore=true`, so `mvn clean test` always exits `0`, even with test failures — this is required so the dashboard-generation step (which runs after Surefire) isn't skipped when the suite has failures. Check the report contents, not the Maven exit code, to see if a run passed.

### View reports locally
```bash
# Run tests — both reports generate automatically
mvn clean test -DtestGroups=smoke

# Open Extent report (Windows)
start target\extent-report\index.html

# Open dashboard report (Windows)
start target\dashboard-report\index.html
```

The Extent report shows:
- Pass / Fail / Skip counts with a visual timeline
- Full stack trace for every failure
- Test categories (smoke / regression / api) as filterable tags
- System info: environment, suite, API URL, Java version

The dashboard report shows:
- Pass rate donut chart + per-module breakdown
- Searchable/filterable results table (by module, class, test name, category)
- Inlined failure screenshots and stack traces, expandable per row

### Jenkins reports

After each pipeline run:
- **Test trend graph** — JUnit plugin, visible on the job's main page
- **Artifacts** — both `extent-report/index.html` and `dashboard-report/index.html` downloadable from the build page's "Build Artifacts" section
- **"Test Report" link** — Extent HTML viewable in Jenkins (requires HTML Publisher plugin)
- **"Dashboard" link** — dashboard HTML viewable in Jenkins (requires HTML Publisher plugin)
- Build result is **UNSTABLE** (not FAILURE) when tests fail, since `testFailureIgnore=true` makes the `mvn` step itself always succeed — the `junit` step reading `target/surefire-reports/*.xml` is what flags failures to Jenkins

---

## Jenkins Setup Checklist (DevOps)

### Plugins required
| Plugin | Purpose |
|---|---|
| **HTML Publisher** | Publishes `target/extent-report/index.html` and `target/dashboard-report/index.html` as clickable Jenkins build links |

Install at: **Manage Jenkins → Plugins → Available plugins** → search `HTML Publisher`

### Jenkins Global Environment Variables
| Variable | Value |
|---|---|
| `VB_ENV_FILE` | Full path of a `.env` file on the server, with the settings listed in README.md. Or have the vault provide each setting as an environment variable |

---

## Common Issues

| Issue | Cause | Fix |
|---|---|---|
| `VB_... is not set. Add it to .env` | `.env` missing, or a setting not in it | Create `.env` in the project root with the settings in README.md → Environments, or set `VB_ENV_FILE` |
| `Connection refused` | API server not running | Start the server or check the URL |
| `apiClient is null / NPE` | `@BeforeMethod` not running during group filter | Ensure `@BeforeMethod(alwaysRun = true)` in BaseApiPage |
| `Cannot run program "sh"` | Jenkins on Windows using Linux shell command | Jenkinsfile uses `bat`, not `sh` |
| `No test report files found` | Tests did not run (compile or setup error) | Fix the prior error; surefire XML only appears on successful run |
| Jenkins build shows UNSTABLE, not FAILURE, when tests fail | `testFailureIgnore=true` in `pom.xml` makes the `mvn` step exit 0 even with test failures — needed so `DashboardGenerator` still runs after a failing suite | Expected behavior; check the `junit` step / Extent / dashboard report for the actual pass/fail counts, not the build color alone |
| `target/dashboard-report/index.html` missing after a run | `exec-maven-plugin` execution not found (older `pom.xml`, or `mvn` invoked with `-DskipTests`) | Confirm `pom.xml` has the `generate-dashboard-report` execution bound to the `test` phase; `-DskipTests` skips it since Surefire never runs |
| `invalid target release: 21` | VS Code terminal has old JAVA_HOME | Set `$env:JAVA_HOME` to JDK 21 path or restart VS Code |
| `No tests found` | Test class doesn't end with "Test" | Rename: `API1Test.java` ✅, `API1.java` ❌ |
| UI test opens a real browser on CI | `headless` system property not set, or hardcoded `setHeadless(false)` | `BaseVoiceTest`/`BasePage` default `headless` to `true` — pass `-Dheadless=false` only when running locally |
| Disambiguation follow-up ("savings"/"current") not recognized, bot re-asks | Fake-audio-capture loops the previously loaded WAV in memory; overwritten file isn't always picked up in time | `BaseVoiceTest` retries the follow-up up to 3 times with increasing pre-wait — this is expected occasionally, not a product bug |
| Bot response phrasing not detected as a disambiguation prompt | `isAccountDisambiguation()` doesn't match a new bot phrasing | Add the new phrasing to `isAccountDisambiguation()` in `BaseVoiceTest.java` |
| "Home page should remain visible after voice query" fails right after a "Session Ended" screenshot | The reconnect click was targeting the wrong element — `[data-testid='listening-hold-to-speak-btn']` isn't present during "Session Ended"; the actual reconnect control is `[data-testid='listening-reconnect-btn']` ("Hold to reconnect"), only relabeling back to the ordinary button once truly reconnected | Fixed in `HomePage.recoverFromSessionEndedIfPresent()` — if this resurfaces, confirm the reconnect button's `data-testid` hasn't changed again |
| Bot answered with a generic greeting/menu prompt instead of the actual query | The bot occasionally answers the very first query right after a reconnect with its own session-start greeting instead of processing it | `BaseVoiceTest`'s re-ask loop (`isGenericGreeting`, up to `MAX_REASK_ATTEMPTS`) re-asks the same query; if a *new* greeting/menu phrasing shows up unhandled, widen the `GENERIC_GREETING` pattern |
| `target/session-ended-count.txt` / `target/no-response-count.txt` missing or always 0 after a run that clearly hit one | `TestListener` (which writes both via `SessionEndedTracker`/`NoResponseTracker`) was only registered via testng.xml's suite-level `<listener>` tag, which Surefire skips for any `-Dtest=` invocation | `BaseVoiceTest` now also carries `@Listeners(TestListener.class)` directly — should self-heal; if it recurs, check for a listener declared only in testng.xml |

---

## Adding a New API Test

1. Create `src/test/java/com/voicebanking/tests/api/APIxx_DescriptionTest.java`
2. Extend `BaseApiPage`
3. Add test methods with appropriate groups:
   ```java
   @Test(groups = {"smoke", "regression", "api"}, description = "...")
   public void testXxx() throws Exception { ... }
   ```
4. Add the class to `testng.xml`:
   ```xml
   <class name="com.voicebanking.tests.api.APIxx_DescriptionTest"/>
   ```
5. Run: `mvn test -Dtest=APIxx_DescriptionTest`

---

## Adding a New Voice Query (e.g. to UI7_BalanceInquiryTest)

1. Add the phrase to `VoiceQueries.java`.
2. Add a 5-tuple row to the `@DataProvider`:
   ```java
   {"Query Name", VoiceQueries.English.YOUR_QUERY,
           new String[]{"keyword1", "keyword2"}, BotResponsePatterns.Balance.ANY, "savings"}
   ```
   `disambiguationAccount` (5th field) is `"savings"`/`"current"` for ambiguous queries, `null` when the query already names an account. Alternate `"savings"`/`"current"` across new ambiguous rows for balanced coverage.
3. Run: `mvn test -Dtest=UI7_BalanceInquiryTest -Dheadless=false` to watch it locally first.

## Adding a New Non-Voice UI Test

1. Create `src/test/java/com/voicebanking/tests/ui/UIxx_DescriptionTest.java`
2. Extend `BasePage` (not `BaseVoiceTest` — that's for voice-driven flows only)
3. Add test methods with `groups = {"ui", "regression"}`
4. Add the class to `testng.xml` (see `.claude/skills/register-new-test-class/SKILL.md`)
5. Run: `mvn test -Dtest=UIxx_DescriptionTest`
