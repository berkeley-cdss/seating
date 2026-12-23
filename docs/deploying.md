# Deploying

The app runs on Google Cloud Run from the `Dockerfile`: one non-root gunicorn worker with threads, with a health check at `/health/`.

- **PR previews:** each pull request from a branch in this repository is deployed as a preview on the staging project (`.github/workflows/pr-staging.yml`), and the preview's URL is commented on the PR. Previews share the staging database and never run migrations; see [Migrations and PR Previews](migrations.md#migrations-and-pr-previews).
  Previews are built as `seating-build@staging-cdss-web-apps.iam.gserviceaccount.com`, which has only `roles/run.builder` (read the uploaded source, push the image, write build logs), rather than the default compute account, which has Editor on the project. The deployer (`seating-gh-actions-deployer`) has Service Account User on `seating-build` and `seating-run` only, not on the project, so it can't act as any other account. These were granted once by hand. Remove the project-wide binding (the last command) only once `main`'s `pr-staging.yml` builds as `seating-build`: a preview built by an older copy of the workflow, including a re-run of an old job, builds as the default compute account and fails with `iam.serviceAccounts.actAs` denied. Merge `main` into such a branch to fix its preview.

  ```
  gcloud iam service-accounts create seating-build --project=staging-cdss-web-apps --display-name="seating preview builds"
  gcloud projects add-iam-policy-binding staging-cdss-web-apps --member=serviceAccount:seating-build@staging-cdss-web-apps.iam.gserviceaccount.com --role=roles/run.builder --condition=None
  for sa in seating-build seating-run; do
    gcloud iam service-accounts add-iam-policy-binding $sa@staging-cdss-web-apps.iam.gserviceaccount.com --project=staging-cdss-web-apps --member=serviceAccount:seating-gh-actions-deployer@staging-cdss-web-apps.iam.gserviceaccount.com --role=roles/iam.serviceAccountUser
  done
  gcloud projects remove-iam-policy-binding staging-cdss-web-apps --member=serviceAccount:seating-gh-actions-deployer@staging-cdss-web-apps.iam.gserviceaccount.com --role=roles/iam.serviceAccountUser --condition=None
  ```
- **Staging:** every push to `main` is built and deployed to `seating-staging` by a Cloud Build trigger in `staging-cdss-web-apps`. Each image is tagged with its commit SHA.
  The trigger only changes the service's image, so staging's environment variables are set on the service by hand and kept from one deploy to the next. Among them is `SENTRY_DSN`; without it, staging doesn't report to Sentry. The production and preview workflows take it from the repository's `SENTRY_DSN` Actions variable. To set it on staging:
  ```bash
  gcloud run services update seating-staging --project=staging-cdss-web-apps --region=us-west1 --update-env-vars=SENTRY_DSN=<the DSN>
  ```
- **Production:** see below.

## Production

Pushing a `v*` tag, or publishing a GitHub Release that creates one, runs `.github/workflows/deploy-production.yml`. It waits for a reviewer's approval in the `production` environment. The first time a commit is released, it copies staging's image of that commit, with the same digest, into the `seating` repository in `production-cdss-web-apps`. It then deploys that image to the `seating` service, so production runs exactly what staging ran. Tag a commit on `main` that staging has built. A pushed tag runs migrations when the new revision starts.

To roll back, run the workflow from an older tag ("Run workflow", then choose the tag). It deploys production's own copy of that image, so it works even after staging has deleted old images. A manual run doesn't run migrations: the older code keeps working on the newer database (see [Database Migrations](migrations.md)), and couldn't migrate it anyway.

**Don't deploy a new release by hand.** Run the workflow manually only to roll back or to redeploy what's already running. A release whose migrations the database doesn't have yet would start without migrating, and the schema check (`server/schema_check.py`) would return 503 for every page and `/health/` until someone migrated. So a manual run first compares the tag with the commit production's running revision was deployed from, and refuses the tag if it adds migrations that commit doesn't have. A tag's push run can miss its deploy: it may be rejected, or cancelled while waiting (GitHub keeps one waiting run, so a third tag cancels the second's run). To deploy that tag, re-run its push run from the Actions tab ("Re-run all jobs"): a re-run counts as a push, so it runs migrations.

**Don't roll back by re-running an older tag's push run.** For the same reason, that re-run counts as a push, so the older code runs `flask db upgrade` on a database with migrations it doesn't know. Alembic fails ("Can't locate revision"), the new revision never starts, and production stays where it was. Roll back with "Run workflow" instead.

A rollback runs the workflow as it was in the tag you choose, not as it is on `main`. Since that file sets the service's whole configuration, rolling back also restores that tag's scaling flags, environment variables and secrets, and an older tag may lack checks added since (such as the migration check above). Tags from before the workflow existed can't be run at all. After a rollback, compare the tag's workflow with `main`'s, and fix anything production still needs in a new release.

**Don't roll back to v1.0.1 or earlier.** Those tags set `SERVER_BASE_URL` to the `run.app` URL, but don't reopen it: they have no `--ingress` flag, so the service keeps its current setting (see [Load Balancer](#load-balancer)). The site would look fine at `seating.berkeley.edu`, but every link in the emails it sends would return 404.

Reject a deploy you won't approve before tagging again: a run waiting for approval holds up later ones.

Production uses the `seating` database on `production-cdss-web-apps-1`, which oh and sections share. The service runs as `seating-app@production-cdss-web-apps.iam.gserviceaccount.com`, and connects to the database as that account with IAM auth (`CLOUD_SQL_INSTANCE`, `DB_USER`, `DB_NAME`), so no database password is stored. `seating-app` can create tables in the database's `public` schema, and owns the tables it creates through migrations. It reads Google Sheets as that account too, and gets its secrets (`seating-*`) from Secret Manager in `production-cdss-web-apps`. `0001_baseline` creates any tables that are missing, so the first deploy's `flask db upgrade` builds an empty database.

All of production's outbound traffic goes through the `cdss-web-apps-vpc` network (subnet `cloud-run-us-west1`), whose Cloud NAT gives it the fixed IP that C1C allows, so photos load without a proxy. Staging and PR previews don't go through it, so their C1C requests fail and photos show the placeholder. To deploy into that subnet, the deployer needs `roles/compute.networkUser` on it (see below).

### One-Time Setup

The workflow can't grant itself access, so these were done once, by hand. Production doesn't deploy, or can't be opened, without any one of them. sections and oh have the same setup under their own names. Redo a step only for a new project, account, secret or service.

1. **GitHub sends the repository's immutable subject.** Google Cloud only lets the deployer be used by `repo:berkeley-cdss@54645544/seating@689092783:environment:production`, which names the org and repository by ID, so a repository later created under the same name can't use it. GitHub sends that form only once this repository setting is on; otherwise it sends `repo:berkeley-cdss/seating:...`, and the first `gcloud` command fails with `iam.serviceAccounts.getAccessToken` denied.

   ```
   gh api -X PUT repos/berkeley-cdss/seating/actions/oidc/customization/sub -F use_default=true -F use_immutable_subject=true
   ```
2. **Only the `production` environment can sign in as the deployer.**

   ```
   gcloud iam service-accounts add-iam-policy-binding seating-gh-actions-deployer@production-cdss-web-apps.iam.gserviceaccount.com --project=production-cdss-web-apps --role=roles/iam.workloadIdentityUser --member=principal://iam.googleapis.com/projects/272077945922/locations/global/workloadIdentityPools/github/subject/repo:berkeley-cdss@54645544/seating@689092783:environment:production
   ```
3. **The deployer can deploy the service, as `seating-app`, into the subnet.**

   ```
   gcloud projects add-iam-policy-binding production-cdss-web-apps --member=serviceAccount:seating-gh-actions-deployer@production-cdss-web-apps.iam.gserviceaccount.com --role=roles/run.developer --condition=None
   gcloud iam service-accounts add-iam-policy-binding seating-app@production-cdss-web-apps.iam.gserviceaccount.com --project=production-cdss-web-apps --member=serviceAccount:seating-gh-actions-deployer@production-cdss-web-apps.iam.gserviceaccount.com --role=roles/iam.serviceAccountUser
   gcloud compute networks subnets add-iam-policy-binding cloud-run-us-west1 --region=us-west1 --project=production-cdss-web-apps --member=serviceAccount:seating-gh-actions-deployer@production-cdss-web-apps.iam.gserviceaccount.com --role=roles/compute.networkUser
   ```
4. **`seating-app` can reach the database and read its secrets.** Without a secret, the deploy fails with "Permission denied on secret". Grant each new secret the workflow adds to `secrets` the same way.

   ```
   for role in roles/cloudsql.client roles/cloudsql.instanceUser; do
     gcloud projects add-iam-policy-binding production-cdss-web-apps --member=serviceAccount:seating-app@production-cdss-web-apps.iam.gserviceaccount.com --role=$role --condition=None
   done
   for secret in seating-secret-key seating-canvas-client-id seating-canvas-client-secret seating-c1c-api-username seating-c1c-api-password seating-email-password; do
     gcloud secrets add-iam-policy-binding $secret --project=production-cdss-web-apps --member=serviceAccount:seating-app@production-cdss-web-apps.iam.gserviceaccount.com --role=roles/secretmanager.secretAccessor
   done
   ```
5. **Anyone can open the service.** The first deploy creates the `seating` service private, so every visitor gets 403 until this is run, after that deploy:

   ```
   gcloud run services add-iam-policy-binding seating --region=us-west1 --project=production-cdss-web-apps --member=allUsers --role=roles/run.invoker
   ```

## Load Balancer

Production is reached at `seating.berkeley.edu` through the `cdss-web-apps` external Application Load Balancer in `production-cdss-web-apps`, shared with oh (`oh.berkeley.edu`) and sections (`sections.berkeley.edu`). Its URL map sends each host to its service's serverless network endpoint group (`seating-neg` here). The workflow's `--ingress=internal-and-cloud-load-balancing` lets the internet reach the service only through the load balancer, so the `run.app` URL returns 404 from outside. It also admits internal traffic: a workload in the project, such as a service on `cdss-web-apps-vpc`, can still call the `run.app` URL directly.

The load balancer itself was made by hand, once, for all three apps: the address `cdss-web-apps-ip`, the URL map `cdss-web-apps-url-map` (any other host is redirected to `sections.berkeley.edu`), the proxies `cdss-web-apps-https-proxy` and `cdss-web-apps-http-proxy` (whose URL map `cdss-web-apps-http-redirect` sends every request to HTTPS), their forwarding rules, and the certificate map `cdss-web-apps-cert-map`. These commands make this app's part:

```
P=production-cdss-web-apps
gcloud compute network-endpoint-groups create seating-neg --region=us-west1 --network-endpoint-type=serverless --cloud-run-service=seating --project=$P
gcloud compute backend-services create seating-backend --global --load-balancing-scheme=EXTERNAL_MANAGED --protocol=HTTP --project=$P
gcloud compute backend-services add-backend seating-backend --global --network-endpoint-group=seating-neg --network-endpoint-group-region=us-west1 --project=$P
gcloud compute url-maps add-path-matcher cdss-web-apps-url-map --path-matcher-name=seating --default-service=seating-backend --new-hosts=seating.berkeley.edu --global --project=$P
gcloud certificate-manager dns-authorizations create seating-dns-auth --domain=seating.berkeley.edu --project=$P
gcloud certificate-manager certificates create seating-cert --domains=seating.berkeley.edu --dns-authorizations=seating-dns-auth --project=$P
gcloud certificate-manager maps entries create seating-entry --map=cdss-web-apps-cert-map --hostname=seating.berkeley.edu --certificates=seating-cert --project=$P
```

Campus DNS for `berkeley.edu` holds two records for `seating.berkeley.edu`, and both need to stay:

- **`seating.berkeley.edu`**, an A record to the load balancer's address (`cdss-web-apps-ip`).
- **`_acme-challenge.seating.berkeley.edu`**, a CNAME that lets Google issue and renew the certificate, `seating-cert`. Without it, the site keeps working until the certificate expires, then browsers show security warnings. To see the value it should have, run `gcloud certificate-manager dns-authorizations describe seating-dns-auth --project=production-cdss-web-apps`.

`gcloud certificate-manager certificates describe seating-cert --project=production-cdss-web-apps` shows the certificate `ACTIVE` once both resolve; until then, HTTPS to the host fails.

Links in emails use the workflow's `SERVER_BASE_URL`, `https://seating.berkeley.edu/`. The load balancer sends `X-Forwarded-Proto`, which `ProxyFix` trusts, just as Cloud Run's own does. Nothing in seating uses the client's address, so the `X-Forwarded-For` entry the load balancer adds changes nothing, and seating has no `TRUSTED_PROXY_HOPS` setting as oh and sections do.

## Production Scaling

The workflow's `flags` set production's scaling. Change them there, not in the Cloud Run console, because each deploy applies them again. Removing a flag doesn't reset it, because Cloud Run keeps settings a deploy doesn't mention. To undo one, set its new value (say `--min-instances=0`).

- **Min instances 1:** one instance stays warm, so nobody waits for a cold start.
- **Concurrency 8:** the image runs one gunicorn worker with 8 threads, so an instance handles 8 requests at a time. More would queue inside the instance instead of making Cloud Run start another one.
- **Max instances 3:** each instance holds up to 8 database connections, so seating uses at most 24: one per thread, since a request uses one at a time. `config.py` caps the pool at that (`pool_size` is `GUNICORN_THREADS`, no overflow), so more threads or `WEB_CONCURRENCY` workers raise it. `production-cdss-web-apps-1` allows 200 (`max_connections`), shared with oh (up to 90) and sections (up to 80), which leaves about 30, less the few Postgres reserves for itself, so a fourth instance (32) wouldn't fit. While a deploy shifts traffic, the old revision's instances keep their connections, so a deploy can briefly need twice as many. Avoid releasing while exams are being seated.
