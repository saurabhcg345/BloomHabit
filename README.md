# BloomHabit

BloomHabit is a multi-user habit tracker built with Python, Streamlit, SQLite, and Plotly. It provides private accounts, daily habit tracking, streaks, analytics, in-app reminders, profile settings, and personal data export.

## Features and modules

- `bloomhabit/auth.py` and `security.py`: registration, login, scrypt password hashing, and session identity helpers.
- `bloomhabit/database.py`: SQLite connections, foreign key enforcement, schema initialization, and idempotent migrations.
- `bloomhabit/habits.py` and `tracking.py`: user-owned habit CRUD, completion history, and streak calculations.
- `bloomhabit/analytics.py`: weekly, monthly, and historical progress summaries.
- `bloomhabit/reminders.py`: scheduled in-app reminders, interpreted in each user's preferred timezone. Reminders do not alert users while the app is closed.
- `bloomhabit/profile.py` and `preferences.py`: profile and password management, preferences, personal exports, and account deletion.
- `app.py` and `pages/`: Streamlit entry point and page UI.

## Requirements

- Python 3.10 or newer (Python 3.11+ recommended).
- Dependencies in `requirements.txt` (Streamlit, Plotly, and timezone data).

## Install and run locally

From the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

On macOS or Linux, activate with `source .venv/bin/activate` instead. The default database is `bloomhabit.db` in the project root. To use another path, set `BLOOMHABIT_DATABASE` before starting Streamlit. The application creates the schema and applies safe, repeatable migrations on startup.

## Database and user data

SQLite enforces foreign keys on every application connection. Account deletion cascades to preferences, habits, completion history, and reminder settings. The database file is excluded from Git by `.gitignore`.

SQLite is appropriate for local use and a single persistent application instance. Streamlit Community Cloud's local filesystem should be treated as ephemeral: a restart, rebuild, or redeployment can lose a locally stored SQLite file, and multiple app replicas do not share that file. Back up user data before redeploying. For production multi-user hosting that requires durable shared storage or multiple app instances, use a persistent managed database such as PostgreSQL and migrate the data layer before deployment. This release intentionally keeps SQLite and does not include that migration.

## Tests

Run the complete suite from the project directory:

```powershell
python -m unittest discover -s tests -v
```

Tests use temporary SQLite databases and do not need a production data file.

## Streamlit Community Cloud deployment

1. Push the application source to a private or public Git repository, excluding local databases, virtual environments, and secrets.
2. In Community Cloud, create an app from the repository and select `app.py` as the entry point.
3. Install dependencies from the checked-in `requirements.txt`.
4. Configure any deployment-specific settings through the platform's environment/secrets controls; do not commit credentials or `.streamlit/secrets.toml`.
5. Treat the default SQLite file as temporary on hosted Community Cloud. For durable multi-user production data, migrate to shared persistent database storage before relying on the deployment.

The app uses in-app reminders only. It does not send email, SMS, push, or background notifications.
