Dev Mentor AI 🤖

An AI-powered Telegram programming mentor that helps developers practice coding, improve their skills, and build consistent learning habits.

Dev Mentor AI is a Telegram bot built with Python, Django, and aiogram. It provides personalized daily programming challenges, AI-assisted code reviews, learning advice, progress tracking, and GitHub repository explanations.

The goal is to make programming practice more consistent and meaningful by combining hands-on challenges with actionable feedback.

---

✨ Features

🎯 Personalized Daily Coding Challenges

- Generates daily programming challenges based on the user's profile.
- Adapts challenges to the user's preferred programming language, experience level, and learning goals.
- Provides a challenge title, description, and a three-stage hint flow: the saved hint first, followed by two progressive AI hints that avoid revealing the full solution. Rate limits remain in force; when AI output is invalid, an explicitly labelled local hint fallback is used.
- Saves daily challenges to prevent regenerating a different challenge for the same user and date.

🧠 AI-Powered Code Review

Users can submit a daily-challenge solution or use `/review` to review an independent code snippet or text file. Standalone reviews return a structured report with evidence-based findings, severity, recommendations, estimated complexity, and next learning steps. Submitted standalone source is not retained; only a SHA-256 digest and the report are stored. The bot does not execute submitted code.

- Code strengths
- Weaknesses and potential improvements
- Actionable suggestions
- A quality score
- Evidence-backed findings grouped by bug, security, reliability, readability, performance, testing, and design
- Estimated time/space complexity when the code provides enough context

The review is designed to help developers understand not only what could be improved, but also why. If the AI response is unavailable or invalid, a clearly labelled, limited local fallback is used; it does not claim to provide a full security or correctness audit.

📈 Learning Progress & Streak Tracking

- Records daily challenge attempts.
- Tracks completed challenges and consecutive-day streaks.
- Stores code review feedback and scores.
- Provides access to previous attempts and learning progress.

📊 Learning Analytics

Use `/analytics` or the **📊 تحلیل یادگیری** menu entry for a read-only overview assembled from existing learning records:

- Active learning days across the last 7 and 30 days, combining submissions, code reviews, assessments, spaced-repetition reviews, and completed learning milestones.
- Daily challenge completions and a comparison with the previous 7-day period.
- Accepted and rejected recorded submissions, with an acceptance rate based only on submission events stored by the bot.
- Evidence-backed skill mastery estimates, improving/declining trends, strongest skills, and current practice priorities.
- Due spaced-repetition reviews, active roadmap completion, and active project milestone progress.

The report does not create or alter learning records. Mastery values are estimates from recorded assessments and reviews, not certifications; submitted project evidence is not independently verified.

🧭 Personalized Learning Roadmaps

- Creates a persistent roadmap from curated Python and language-neutral developer templates.
- Uses the saved profile and user-confirmed known skills; users review those skills before generation.
- Uses the existing AI provider manager to adapt objectives and choose among template-approved optional stages. Prerequisites remain authoritative, and invalid or unavailable AI responses fall back to the trusted template.
- Tracks locked, available, in-progress, and completed stages. Users can inspect stages, start or complete them, and explicitly replace a roadmap while preserving compatible completed skills.
- Associates daily challenges with the current roadmap stage when one is available. An accepted solution can complete only that linked stage; Adaptive Difficulty continues to control challenge difficulty independently.
- Keeps roadmap tracking separate from "My Progress", which continues to show challenge history and streaks.

👨‍🏫 Personalized Programming Advice

The "/advice" command provides programming guidance tailored to the user's:

- Programming language
- Experience level
- Learning goals

Advice is intended to be concise, practical, and focused on helping developers improve.

🔍 GitHub Repository Explainer

Submit a public GitHub repository URL to receive an AI-generated explanation of the project.

The bot attempts to analyze repository information such as:

- Project purpose
- README documentation
- Repository structure
- Important files
- Technologies and concepts
- Potential areas for further exploration

This feature can help developers explore unfamiliar projects and understand open-source codebases more easily.

👤 User Profiles

Each user can maintain a learning profile containing:

- Preferred programming language
- Experience level
- Learning goals
- Telegram username
- Registration information

The profile helps personalize challenges and mentoring responses.

🔄 AI Provider Abstraction & Fallback

The AI integration is organized around a provider abstraction layer.

Currently implemented providers include:

- Google Gemini — AI-powered challenge generation, code review, mentoring, and repository explanations.
- Mock Provider — a fallback provider for development and situations where AI services are unavailable.

The provider manager supports configurable provider ordering, retry attempts, request timeouts, and fallback behavior.

---

🛠️ Tech Stack

Technology| Purpose
Python| Core programming language
Django| Application framework, ORM, database models, and management commands
aiogram| Asynchronous Telegram Bot API integration
SQLite| Local development database
Google Gemini API| AI-powered generation and analysis
asyncio| Asynchronous execution
asgiref| Integration between asynchronous bot logic and Django
python-dotenv| Environment variable management
Redis| Persistent FSM state for production deployments

---

🏗️ Architecture

The project follows a service-oriented structure that separates Telegram interaction, business logic, database operations, and AI integrations.

Telegram User
     │
     ▼
Telegram Bot (aiogram)
     │
     ▼
Handlers
     │
     ▼
Service Layer
     │
     ├── Challenge Service
     ├── Code Review Service
     ├── Advice Service
     └── GitHub Repository Analysis
     │
     ▼
AI Provider Layer
     │
     ├── Gemini Provider
     └── Mock Provider
     │
     ▼
Django ORM
     │
     ▼
SQLite Database

Main Components

- Handlers: Process Telegram commands, messages, and user interactions.
- Services: Implement challenge generation, code review, advice, repository analysis, progress tracking, and read-only learning analytics.
- Roadmap services: Validate curated skill graphs, personalize roadmaps through the shared AI provider manager, and track prerequisite-aware progress.
- AI Layer: Provides an abstraction for AI integrations and fallback behavior.
- Models: Store user profiles, daily challenges, challenge attempts, and code review feedback.
- FSM storage: Uses Redis in production to persist active Telegram conversations across bot restarts; MemoryStorage remains available for local DEBUG mode.
- Django Management Commands: Provide project management and bot execution entry points.

---

💬 User Workflow

1. Getting Started

The user starts the bot using "/start" and completes the onboarding process.

The bot collects information such as programming language, experience level, and learning goals to personalize the experience.

2. Daily Practice

The user requests a daily challenge.

The bot generates or retrieves the challenge associated with the current date and user profile.

3. Code Submission

After solving the challenge, the user submits their code through Telegram.

4. AI Feedback

The submitted solution is analyzed and the user receives feedback, including strengths, weaknesses, suggestions, and a score.

5. Progress Tracking

Challenge completion and review results are saved, allowing users to revisit their previous attempts and monitor their consistency.

6. Learning Roadmap

Use `/roadmap` or the Roadmap menu entry to confirm known skills and create a learning path. The current stage can guide the next daily challenge. Replacing a path requires confirmation; completed skills with matching stable catalog keys are carried forward when their prerequisites remain complete.

7. Spaced Repetition

Use `/review_skills` or the spaced-repetition menu entry to answer due skill questions and maintain your recall schedule.

8. Learning Analytics

Use `/analytics` to review activity consistency, challenge completions, recorded submission outcomes, skill estimates, due reviews, and roadmap/project progress.

---

📱 Bot Commands

Command| Description
"/start"| Start the bot and register
"/menu"| Display available commands
"/daily_challenge"| Get today's programming challenge
"/challenge_done"| Complete a challenge and submit code
"/my_attempts"| View previous attempts and streaks
"/roadmap"| Create, view, and update a personalized learning roadmap
"/advice"| Get personalized programming advice
"/profile"| View or update your learning profile
"/review"| Review an independent code snippet or text file
"/assess"| Take the adaptive Smart Skill Assessment
"/review_skills"| Review due skills using spaced repetition
"/skills"| View assessed strengths and practice needs
"/analytics"| View a combined learning analytics report
"/explain_github"| Analyze and explain a GitHub repository

---

🚀 Getting Started

Prerequisites

- Python 3.13
- A Telegram bot token from "@BotFather" (https://t.me/BotFather)
- A Google Gemini API key if you want to use AI-powered features
- Redis 7 or later for production deployments (`DEBUG=false`); local development can use in-memory FSM storage

1. Clone the Repository

git clone https://github.com/AmirRezaiyan/code-mentor-ai.git
cd code-mentor-ai

2. Create a Virtual Environment

Windows:

python -m venv .venv
.venv\Scripts\activate

Linux / macOS:

python3 -m venv .venv
source .venv/bin/activate

3. Install Dependencies

Install the project's pinned runtime dependencies:

python -m pip install -r requirements.txt

4. Configure Environment

Create a local ".env" file from the template.

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Linux / macOS:

```sh
cp .env.example .env
```

Copy the file only when you do not already have a configured ".env", so you do not overwrite local settings. Then edit the values as needed:

| Variable | Requirement and behavior |
| --- | --- |
| `BOT_TOKEN` | Required to start the Telegram bot. The placeholder does not connect to Telegram. |
| `SECRET_KEY` | Optional with `DEBUG=true`; blank uses the application's built-in development-only key. Required when `DEBUG` is false; use a unique, secure key outside local development. |
| `DEBUG` | Optional; defaults to `false`. Accepts `true`, `1`, `yes`, `on` or `false`, `0`, `no`, `off` (case-insensitive). Use `true` only for local development. |
| `ALLOWED_HOSTS` | Optional comma-separated hostnames; defaults to `localhost,127.0.0.1`. |
| `REDIS_URL` | Required when `DEBUG=false`; Redis URL used for persistent aiogram FSM state. Leave blank for local `DEBUG=true` development. |
| `FSM_STATE_TTL_SECONDS` | Optional positive integer; defaults to `604800` (7 days) for both FSM state and data records. |
| `DEBUG_ALLOWED_IDS` | Optional comma-separated Telegram user IDs allowed to use debug controls; empty by default. Invalid entries are ignored. |
| `GEMINI_API_KEY` | Optional unless you want Gemini AI calls. With the default non-strict AI configuration, the mock provider can be used as fallback. |
| `AI_PROVIDER_ORDER` | Optional comma-separated provider order (`gemini`, `mock`); defaults to `gemini`. |
| `AI_STRICT` | Optional; defaults to `0`. Only the exact value `1` disables the mock fallback. |
| `AI_RATE_LIMIT_PER_MINUTE` | Optional positive integer; defaults to `30` AI requests per user per fixed 60-second window, shared across challenges, reviews, advice, Roadmaps, debugging, and GitHub explanations. The counter is stored in the application database, so separate bot workers share the same limit. |
| `AI_REQUEST_TIMEOUT` | Optional positive integer number of seconds; defaults to `12`. |
| `AI_RETRY_MAX` | Optional non-negative integer retries per provider; defaults to `2`. Set to `0` to disable retries. |
| `GITHUB_EXPLAIN_COOLDOWN_SECONDS` | Optional positive integer per-user cooldown; defaults to `30` seconds. GitHub analysis does not require a GitHub token. |
| `SUBMISSION_CLAIM_TIMEOUT_SECONDS` | Optional positive integer reservation timeout; defaults to `300` seconds. |
| `ADAPTIVE_DIFFICULTY_WINDOW` | Recent evaluated challenges included in the performance average; defaults to `5`. |
| `ADAPTIVE_DIFFICULTY_MIN_EVALUATIONS` | Minimum recent evaluations needed before a level change; defaults to `3` and cannot exceed the window. |
| `ADAPTIVE_DIFFICULTY_INCREASE_THRESHOLD` | Average score at or above which difficulty increases one level; defaults to `0.8`. |
| `ADAPTIVE_DIFFICULTY_DECREASE_THRESHOLD` | Average score at or below which difficulty decreases one level; defaults to `0.35` and must be below the increase threshold. |
| `ADAPTIVE_DIFFICULTY_FAILURE_ATTEMPTS` | Rejected verifier submissions before an unsolved challenge counts as one failed evaluation; defaults to `3`. |
| `ADAPTIVE_DIFFICULTY_COOLDOWN_DAYS` | Minimum days between difficulty changes; defaults to `7`. Set to `0` to disable the cooldown. |
| `ADAPTIVE_DIFFICULTY_HISTORY_DAYS` | Ignore evaluations older than this many days; defaults to `30`. |

Adaptive performance scores are deterministic: a first-submission solve scores `1`, a solve after additional rejected submissions is weighted as `1 / submissions`, and an unresolved challenge scores `0` after the configured rejection count. The mean of the most recent evaluations is compared with the configured thresholds; each adjustment moves only one level between Easy, Medium, and Hard. New users begin at Medium. The local ".env" is ignored by Git and must never be committed. Keep real tokens and keys out of source control; ".env.example" contains placeholders only.

5. Start Redis for production

When `DEBUG=false`, configure `REDIS_URL` and start a Redis service before running the bot. For local Docker development, one option is:

```sh
docker run --name dev-mentor-redis -p 6379:6379 -d redis:7-alpine
```

Set `REDIS_URL=redis://localhost:6379/0` in the `.env` file. The bot checks the Redis connection during startup and refuses to poll if the configured FSM backend is unavailable. In local `DEBUG=true` mode, Redis is optional and MemoryStorage is used; conversation state is not preserved across restarts.

6. Apply Database Migrations

python manage.py migrate

7. Run the Telegram Bot

python manage.py runbot

Once the bot is running, open it in Telegram and send "/start".

---

🗄️ Data Models

The application currently uses Django models to manage the following data:

"BotUser"

Stores user information and learning preferences.

- Telegram ID
- Username
- Preferred programming language
- Experience level
- Learning goal
- Account timestamps

"DailyChallenge"

Stores daily challenges generated for users.

- Challenge title
- Description
- Hint
- Challenge key
- Challenge date
- Associated user

"ChallengeAttempt"

Tracks daily challenge completion.

- User
- Challenge date
- Challenge key
- Score
- AI feedback
- Attempt timestamp

"AIRequestBucket"

Stores the shared per-user AI request counters for fixed 60-second windows.

"CodeFeedback"

Stores code review results.

- User
- Associated challenge
- Review score
- Strengths
- Weaknesses
- Suggestions
- Creation timestamp

"LearningSkill", "BotUserSkill", "LearningRoadmap", and "RoadmapNode"

Store the canonical skill catalog, user-confirmed skills, versioned roadmap snapshots, prerequisite edges, and stage progress. Daily challenges may link to a roadmap node; existing challenges remain unlinked and valid.

`UserSkillProgress` also stores each skill's review interval, repetition count, ease factor, next due date, and last reviewed question. `SkillReviewRun` stores resumable spaced-repetition sessions separately from assessment history.

🧭 Roadmap Templates, AI, and Operations

Roadmap templates are maintained in `bot/roadmap_templates.py`. Template keys and skill keys are stable identifiers: increment a template version for path changes, and increment a skill revision (or use a new key) if its meaning changes. Completion carries over only when the stable key and revision match. The registry validates node uniqueness, skill references, prerequisites, difficulty values, and dependency cycles. Run `py -m unittest tests.unit.test_roadmap_templates -v` when editing templates.

AI personalization uses the existing `ProviderManager`. It may adapt objectives, difficulty recommendations, and the order of dependency-compatible stages; it cannot add unapproved skills or change prerequisite edges. Provider failures or invalid output are logged and use the curated template instead. The user's profile goal and confirmed known skills remain authoritative.

Roadmap migrations are additive. Apply them with `py manage.py migrate`; do not reset the database. Existing challenge and attempt history is not backfilled into roadmap progress. Adaptive Difficulty remains based on the existing challenge evaluation history and is not changed by roadmap stage transitions.

---

📂 Project Structure

```text
code-mentor-ai/
|-- bot/
|   |-- ai/
|   |   |-- base.py
|   |   |-- gemini.py
|   |   `-- providers.py
|   |-- handlers/
|   |   |-- advice.py
|   |   |-- challenge_done.py
|   |   |-- daily_challenge.py
|   |   |-- debug.py
|   |   |-- github_explain.py
|   |   |-- menu.py
|   |   |-- my_attempts.py
|   |   |-- onboarding.py
|   |   |-- profile.py
|   |   |-- start.py
|   |   `-- submission.py
|   |-- management/
|   |   `-- commands/
|   |       `-- runbot.py
|   |-- migrations/
|   |-- services/
|   |   |-- advice_data.py
|   |   |-- advice_service.py
|   |   |-- ai_code_review_prompt.py
|   |   |-- challenge_service.py
|   |   |-- code_review_service.py
|   |   |-- debug_service.py
|   |   |-- gemini_client.py
|   |   `-- github_explain_service.py
|   |-- utils/
|   |   |-- formatters.py
|   |   |-- security.py
|   |   `-- telegram_commands.py
|   |-- admin.py
|   |-- apps.py
|   |-- bot.py
|   |-- models.py
|   |-- states.py
|   |-- tests.py
|   `-- views.py
|-- config/
|   |-- asgi.py
|   |-- settings.py
|   |-- urls.py
|   `-- wsgi.py
|-- tests/
|   |-- integration/
|   |   `-- test_submission_concurrency.py
|   |-- unit/
|   |   |-- test_debug_handler.py
|   |   |-- test_github_explain_handler.py
|   |   |-- test_github_explain_service.py
|   |   |-- test_settings.py
|   |   `-- test_submission_handler.py
|   |-- support.py
|   `-- test_security_utils.py
|-- .env.example
|-- .gitignore
|-- manage.py
|-- README.md
`-- requirements.txt
```

---

🔐 Reliability & Error Handling

The application includes mechanisms intended to improve reliability:

- Retry attempts for AI requests.
- Configurable request timeouts.
- Fallback AI provider behavior.
- Local code review fallback when structured AI feedback cannot be processed.
- Database uniqueness constraints for daily user records.
- Transaction handling for race-sensitive challenge creation.
- Input handling for code submissions and repository URLs.

AI-generated feedback should be treated as guidance rather than a guarantee of correctness.

---

🎯 Project Goals

Dev Mentor AI aims to help developers:

- Build a consistent coding practice habit.
- Improve problem-solving skills through daily challenges.
- Understand their coding mistakes and improve code quality.
- Receive guidance tailored to their learning level.
- Explore real-world GitHub repositories.
- Track learning progress over time.

---

🗺️ Future Improvements

Potential future directions include:

- More AI provider integrations.
- Expanded challenge categories and difficulty levels.
- Longer-term goal tracking and exportable analytics reports.
- Achievement and leaderboard systems.
- Scheduled challenge delivery and reminders.
- Improved automated testing.
- Web-based learning dashboard.
- More advanced repository analysis.
- Deployment configuration and production-ready infrastructure. 

Built to make learning programming more consistent, interactive, and practical.

## Progress-Based Skill Feedback

Code reviews can now extract evidence-backed skill gaps from both accepted and rejected submissions. AI-provided skill names are normalized against the canonical catalog in `bot/skill_taxonomy.py`; unknown skills, malformed severity values, and low-confidence observations are ignored.

Skill observations are stored in `SkillAssessment` and aggregated into `UserSkillProgress` using confidence-weighted severity. The bot uses the highest-priority observed gaps as context for future daily challenge generation without overriding the user's Adaptive Difficulty level or active Learning Roadmap stage.

Users can inspect estimated mastery, practice needs, assessment counts, and trends with `/skills` or the **مهارت‌ها و نقاط ضعف** menu item. `/assess` starts the Smart Skill Assessment: a 12-question adaptive placement across data structures, algorithm complexity, OOP, error handling, testing, and security. Previous skill evidence determines which topics are assessed first and the starting difficulty; the second question for each skill becomes easier or harder based on the first answer. A curated three-level question bank keeps assessment content deterministic and does not require an additional AI request. Per-skill results are saved into the same skill-progress system and influence future challenge targeting. The migration cancels any in-progress Phase 1 six-question session because its saved question format is different; completed assessment history and skill observations remain intact. Users can immediately start a new Smart Skill Assessment. Scores are estimates based on short assessments and submitted code reviews, not formal certifications; a skill with no evidence is not treated as mastered or weak. Spaced repetition schedules each supported skill for review after 1, 3, or 6 days based on the aggregated weakness score from recent evidence. Use `/review_skills` or the **🔁 مرور مهارت‌ها** menu item to answer due retrieval questions. Correct answers expand intervals using an SM-2-inspired ease factor; incorrect answers reset the interval to one day. The review queue and answer state are persisted, so an active review can be resumed after a bot restart. New code-review or placement evidence resets that skill's review sequence while preserving its historical assessments. Existing skill-progress rows receive an initial review date through the additive migration; user and assessment history is not deleted.

## Project-Based Learning

Use `/projects` or **🧱 پروژه‌های عملی** to choose a curated project, and `/project` to review your saved project history. The history is paginated, and completed projects remain accessible. The initial catalog includes a language-neutral Task Management REST API, a Python CLI Task Manager, and a Django REST Inventory API.

Each project is stored as a versioned snapshot. Its milestones are ordered and include a concrete deliverable, acceptance criteria, and related skills. A learner starts the current milestone and sees milestone-specific guidance describing the expected output and useful evidence. The learner then chooses one of three evidence types: a repository/commit link (GitHub, GitLab, or Bitbucket), an HTTPS demo link, or a written explanation, code excerpt, or test-result summary. Links are checked for a supported URL structure before they are stored; the bot does not fetch or independently inspect the destination. Later milestones remain unavailable until earlier milestones are completed. A completed milestone allows its evidence to be replaced without changing its completion state or completion timestamp.

Evidence is learner-submitted progress data. It is not an automated code review, repository inspection, or proof that acceptance criteria have been independently verified. Do not submit passwords, API keys, tokens, private credentials, or other secrets as evidence.

The feature is additive: migrations `0027_project_based_learning` through `0031_project_evidence_types` create and refine the project workflow, enforce evidence/status consistency, index project history, and store the evidence type and milestone-specific guidance. Existing completed evidence is retained and backfilled as a text submission; user history is not reset. Templates are maintained in `bot/project_templates.py`; increment a template version when changing its project specification. Existing project snapshots are not rewritten when a template changes.
