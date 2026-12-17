# Job Scout (Agent 1)

Every morning at 7:00 AM IST, Job Scout:

1. Reads new jobs from about 50 company career pages (Greenhouse, Lever, Ashby) and from Remotive, Remote OK, Himalayas and Arbetsförmedlingen (Sweden).
2. Keeps only Senior / Lead / AI / Forward Deployed PM roles posted in the last 7 days.
3. Labels each job **Open to India**, **Visa sponsorship** or **Unclear**, and drops jobs you can't take (US only, local language required, no sponsorship).
4. Scores each job 0–10 against your profile (free keyword scoring).
5. Saves every kept job to your Google Sheet and sends the top 10 (score 7+) to your phone on Telegram.

It never applies or messages anyone. It only finds and reports.

Total cost: free (GitHub, Google Sheets and Telegram free tiers).

---

## One-time setup (about 45 minutes)

### Step 1: Put the code on GitHub

1. Sign in at [github.com](https://github.com) (create a free account if needed).
2. Click **New repository**. Name it `job-scout`, choose **Private**, and click **Create repository**.
3. Click **uploading an existing file**, then drag in everything from the unzipped `job-scout` folder.
   - The `.github` folder is hidden on Mac and Windows. If it doesn't upload, click **Add file → Create new file**, type the name `.github/workflows/daily.yml`, paste in the contents of that file, and commit.
4. Click **Commit changes**.

### Step 2: Create your Telegram bot (for phone alerts)

1. Install Telegram on your phone and open a chat with **@BotFather**.
2. Send `/newbot`, choose a name (e.g. "Anuptha Job Scout") and a username ending in `bot`.
3. BotFather replies with a **token** like `123456:ABC...`. Save it. This is `TELEGRAM_BOT_TOKEN`.
4. Open a chat with your new bot and send it any message, e.g. "hi".
5. In a browser, open `https://api.telegram.org/bot<YOUR TOKEN>/getUpdates` (put your token in place of `<YOUR TOKEN>`).
6. Find `"chat":{"id":` followed by a number. That number is `TELEGRAM_CHAT_ID`.

### Step 3: Create the Google Sheet

1. Create a new Google Sheet named **Job Scout**. Copy the long ID from its URL:
   `https://docs.google.com/spreadsheets/d/`**`THIS-PART`**`/edit`. This is `SHEET_ID`.
2. Go to [console.cloud.google.com](https://console.cloud.google.com) and create a new project (e.g. "job-scout"). No billing is needed.
3. In the search bar, find **Google Sheets API** and click **Enable**.
4. Go to **IAM & Admin → Service Accounts → Create service account**. Name it `job-scout` and click **Done**.
5. Open the service account, go to **Keys → Add key → Create new key → JSON**. A file downloads. Its full text is `GOOGLE_SERVICE_ACCOUNT_JSON`. Keep this file private.
6. Copy the service account's email (ends in `iam.gserviceaccount.com`). In your Google Sheet, click **Share**, paste that email, and give it **Editor** access.

### Step 4: Add the four secrets to GitHub

In your repository: **Settings → Secrets and variables → Actions → New repository secret**. Add:

| Name | Value |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | the token from BotFather |
| `TELEGRAM_CHAT_ID` | the number from getUpdates |
| `SHEET_ID` | the ID from the sheet URL |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | the whole contents of the JSON key file |

### Step 5: Check the company list (first run)

1. Go to the **Actions** tab. If asked, click **I understand my workflows, go ahead and enable them**.
2. Click **Job Scout daily run → Run workflow**, choose **check-companies**, and click **Run workflow**.
3. In a minute or two you'll get a Telegram message listing any companies that failed.
4. For each failing company, find its correct address:
   - Open the company's careers page and click any job.
   - If the link looks like `boards.greenhouse.io/NAME` or `job-boards.greenhouse.io/NAME`, then ats = `greenhouse`, slug = `NAME`.
   - `jobs.lever.co/NAME` means ats = `lever`. Use `jobs.eu.lever.co/NAME` with region = `eu`.
   - `jobs.ashbyhq.com/NAME` means ats = `ashby`.
   - Anything else (Workday, Teamtailor, the company's own site) can't be read for free yet, so delete that row.
5. Edit `config/companies.csv` on GitHub (click the file, then the pencil icon), fix or delete the row, and commit.

The company list was put together without access to the live sites, so expect a few slugs to need fixing.

### Step 6: The daily run

From now on it runs every morning at 7:00 AM IST. To run it right away: **Actions → Job Scout daily run → Run workflow → daily-run**.

---

## Agent 2: outreach (daily at 3:15 PM IST)

1. **7:00 AM**: Agent 1 adds new jobs to the Jobs tab and sends the shortlist to Telegram.
2. **By 3 PM**: set the **Status** of jobs you like to **Interested**.
3. **3:15 PM**: Agent 2 finds up to 3 people per job (named in the posting, hiring managers, recruiters),
   writes a **separate draft for each person** (LinkedIn note under 300 characters, email if they published one,
   and a follow-up), saves them in the **Outreach** tab and sends each to Telegram with
   **✅ Approve · ✏️ Change · ❌ Skip**. Drafts usually arrive well before 5 PM.
4. **On your phone** (handled by the script in your sheet, see `apps-script/Code.gs`):
   - **✏️ Change**: reply with what to change ("shorter", "mention Halodoc"); Gemini rewrites it and sends it back.
     Start a reply with `note:` or `email:` to set the exact text yourself.
   - **✅ Approve**: the email is sent from your Gmail; for LinkedIn you get the profile link and the note to paste.
   - **❌ Skip**: nothing is sent.

Nothing is ever sent without your ✅. LinkedIn invites are sent by you (automation gets LinkedIn accounts banned).

## Changing what it looks for

Edit `config/settings.yaml` on GitHub:

- `min_score`: the shortlist threshold (default 7).
- `max_age_days`: how recent jobs must be (default 7).
- `title_must_match` / `title_exclude`: which job titles count.
- `india_ok_words`, `sponsor_words`, `not_eligible_words`, `target_countries`: the eligibility rules.
- `strong_keywords`, `good_keywords`, `gap_keywords`: what raises or lowers the fit score.
- `sources`: set any source to `false` to turn it off.

To add a company, add a row to `config/companies.csv`.

## The sheet

One row per job, newest run at the bottom. The columns `Recruiter / hiring manager`, `Recruiter LinkedIn search`, `Contact email` and `Draft note` are for Agent 2 (next phase). `Status` and `My notes` are yours to edit.

## Running it on your own computer (optional)

```bash
pip install -r requirements.txt
python -m pytest -q                 # offline tests with sample data
python -m scout.main --no-notify    # real run; saves to data/jobs.csv if no Google secrets are set
```

## Rules it follows

- Reads only public job feeds, one request per second per site, and keeps the original link and source name on every job.
- Never scrapes LinkedIn and never contacts anyone.
- Keep this repository **private**. Never paste keys into code files, only into GitHub Secrets.
