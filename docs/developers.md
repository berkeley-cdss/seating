# For Developers

This guide is for developers and maintainers: how to run the app locally, the services it uses, and how
it's tested and deployed.

## Local Setup

### 1. Clone the repository

```bash
git clone git@github.com:berkeley-cdss/seating.git
cd seating
```

### 2. Create a virtual environment

CI and the deployed app use Python 3.14.

```bash
python3 -m venv venv
source venv/bin/activate      # on Windows: venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

### 4. Set environment variables

Copy `.env.sample` to `.env`. It lists every variable, with what each is for, and is already set up for
development: SQLite, a fake Canvas (`MOCK_CANVAS=true`) and sample Cal1Card photos (`MOCK_C1C=true`). So
you need none of the external services below to start.

### 5. Create the database

```bash
flask resetdb
```

This creates a SQLite database, applies every migration and seeds it with sample data. Run it again
whenever you want to start over. To change the schema, see [Database Migrations](migrations.md).

### 6. Run the server

```bash
flask run
```

Open [localhost:5000](http://localhost:5000). With mock Canvas, logging in lets you pick a fake user (a
staff member or a student).

### 7. Try it out

Open a course offering, create an exam, and use this
[demo Google Sheet](https://docs.google.com/spreadsheets/d/1h9d4mQf3k3UtewxF6Dn-cTNxApAV6A6HUY8lXuHeBEY/edit?usp=sharing)
to import rooms and students and assign seats. The [course staff guide](course-staff.md) walks through
the steps.

## External Services

### Canvas (bCourses): sign-in and rosters

The app signs users in with Canvas OAuth, and reads their courses, roles and rosters through the Canvas
API. Set `CANVAS_SERVER_URL`, `CANVAS_CLIENT_ID` and `CANVAS_CLIENT_SECRET`, and `MOCK_CANVAS=false`.

Developer keys are issued by the campus LTI team (bcourseshelp AT berkeley DOT edu). Only faculty and
staff should ask to change the keys in place for bCourses and test bCourses.

| Environment | Canvas |
| --- | --- |
| Production and staging | bCourses |
| PR previews | test bCourses, [ucberkeley.test.instructure.com](https://ucberkeley.test.instructure.com/) |
| Local development | [ucberkeleysandbox.instructure.com](https://ucberkeleysandbox.instructure.com/): ask the maintainers on Slack for access. You'll be an admin there, so you can create developer keys and make your own courses. The sandbox must not hold real student data. |

Test bCourses is a separate copy of bCourses, which Instructure overwrites with bCourses' data once
a month ([on the third Saturday](https://community.instructure.com/en/kb/articles/664262)). So a course,
enrollment or role changed in bCourses since then doesn't show on a preview. To try something with
one, change it in test bCourses, which doesn't affect bCourses and lasts until the next overwrite,
then sign in to the preview again. Test bCourses has real student data, so treat it as you would
bCourses.

### Google Sheets: importing rooms and students

The app reads Google Sheets to import rooms (from the standard room sheet or a staff member's own sheet)
and students. A sheet stays private: staff share it with the app's service account as a **Viewer**, and
`GCP_SA_EMAIL` shows that address on the import pages.

`GCP_SA_CRED_TYPE` says how the app signs in:

| `GCP_SA_CRED_TYPE` | Signs in as | Also set | Use for |
| --- | --- | --- | --- |
| `runtime` | the account the app runs as: on Cloud Run, the service's own service account | nothing | deployments |
| `file` | a service account key file | `GCP_SA_CRED_FILE` | local development |
| `env` | a service account key, base64-encoded | `GCP_SA_CRED_VALUE` | hosts where a file is awkward |

Deployments use `runtime`, so there is no key to store, leak or rotate. Staging and PR previews run as
`seating-run@staging-cdss-web-apps.iam.gserviceaccount.com`, and production as
`seating-app@production-cdss-web-apps.iam.gserviceaccount.com`.
The Sheets API must be enabled in the account's project.

For local development:

1. In a GCP project you control, [create a service account](https://cloud.google.com/iam/docs/service-accounts-create)
   (it needs no roles), enable the Sheets API, and download a JSON key for the account.
2. Save it in the repository root as `gcp-service-account-credentials.json`, which `.gitignore` already
   lists. **Never commit a key.**
3. Set `GCP_SA_CRED_TYPE=file` and `GCP_SA_CRED_FILE=gcp-service-account-credentials.json`.
4. Share the sheets you test with with the account's email, as a Viewer.

The tests mock the Sheets client, so they don't need any of this.

### Email: SMTP

The app emails students their seats over SMTP, using STARTTLS and a login. Deployments send through the
campus relay:

| Variable | Value |
| --- | --- |
| `EMAIL_SERVER` | `bcop.berkeley.edu` |
| `EMAIL_PORT` | `587` |
| `EMAIL_USERNAME` | `svc-bcop-seamless-learning` |
| `EMAIL_SENDER` | `seamless-learning@berkeley.edu`, the From address of every email |
| `EMAIL_PASSWORD` | in GCP Secret Manager, as `seating-email-password` |

Locally, you can point these at any SMTP account you have, such as a bMail or Gmail account with an app
password. **Be careful not to email real students from a local setup**: use the email page's "send a
test" to send yourself one student's email.

### Cal1Card photos (optional)

Seat pages show students' Cal1Card photos to staff, and to a student on their own seat's page. They
come from the C1C API (`C1C_API_DOMAIN`, `C1C_API_USERNAME`, `C1C_API_PASSWORD`). Outside production,
`MOCK_C1C=true` uses sample photos instead.

### Sentry (optional)

Staging, PR previews and production report errors to Sentry when `SENTRY_DSN` is set;
development and testing never report. Each error is tagged with an environment (`production`,
`staging`, or `preview` for PR previews) and a release: the tag for production, the PR's commit for
previews, and `SENTRY_RELEASE` or else the Cloud Run revision for staging. The production and preview
workflows read the DSN from the repository's `SENTRY_DSN` Actions variable; staging, which Cloud
Build deploys, needs `SENTRY_DSN` set on the `seating-staging` service. All errors are sent; 1
request in 5 is traced for performance (`server/sentry.py`).

Reports have only the error's type and traceback, the log message as written in the code, and the
request's method and address, since anything else can hold access tokens or students' details. For
the error's message, search Cloud Logging for the report's event ID: the error is logged next to it.
Log errors with `%s` placeholders, not f-strings, whose values would be sent.

### Codecov (optional)

The test workflow uploads coverage for the unit and end-to-end tests to Codecov, using the
`CODECOV_TOKEN` repository secret. `codecov.yml` waits for both uploads before reporting on a PR.

## CLI Commands

```bash
flask initdb          # create the tables (applies every migration)
flask dropdb          # drop every table
flask seeddb          # seed sample data
flask resetdb         # drop, init and seed
flask cleanroomprefs  # remove deleted rooms from students' room preferences (--dry-run to preview)
flask lint            # lint
flask unit            # unit tests
flask e2e             # end-to-end tests
flask a11y            # accessibility tests
flask test            # unit, e2e and a11y tests
flask audit           # security audit of dependencies
```

For `flask db migrate` and `flask db upgrade`, see [Database Migrations](migrations.md).

## Testing

The tests use `pytest`, with `pytest-cov` for coverage, `responses` to stub HTTP calls, fixture files in
`tests/fixtures` to seed the database, and Selenium with headless Chrome for the end-to-end and
accessibility tests.

- **Canvas sign-in.** With mock Canvas on, the app registers its own `/dev_login/` routes as the OAuth2
  provider in place of Canvas: `/dev_login/` lets you pick a fake user, and `/dev_login/oauth2/auth/`
  and `/dev_login/oauth2/token/` act as the authorize and token endpoints. The whole OAuth2 flow still
  runs through Authlib, with users from `server/services/canvas/fake_data/fake_users.json`.
- **Canvas API.** The app calls Canvas through the `canvasapi` library, so it isn't stubbed with
  `responses` either. With mock Canvas on, `server/services/canvas` returns a fake client
  (`fake_canvas.py`) in place of `canvasapi.Canvas`, which reads courses, enrollments and users from
  `server/services/canvas/fake_data/`.
- **When mock Canvas is on.** By default in development, and always in testing. Never in staging or
  production, and never when `FLASK_ENV=production`. Set `MOCK_CANVAS=false` to point a development
  server at real Canvas.
- **Email.** `tests/unit/test_email.py` sends through a local SMTP server (`aiosmtpd`) and checks what
  arrives.
- **Accessibility.** See [Web Accessibility](a11y.md).

## CI

GitHub Actions runs linting, the tests, the accessibility tests, CodeQL and a dependency audit on every
push and pull request (`.github/workflows`).

## Deployment

The app runs on Google Cloud Run. Each pull request gets a preview, every push to `main` deploys to
staging, and a `v*` tag deploys to production. See [Deploying](deploying.md) and
[Database Migrations](migrations.md).
