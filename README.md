# cBioPortal AI Curation Assistant

<table align="center">
  <tr>
    <td align="center">
      <img src="docs/GSoC-Horizontal.svg" alt="Google Summer of Code" height="44">
      &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
      <img src="docs/cBioportalLogo2024.png" alt="cBioPortal" height="44">
      <br><br>
      <b>Google Summer of Code 2026</b>
      <br>
      This project was developed during Google Summer of Code 2026 with
      <a href="https://www.cbioportal.org/">cBioPortal</a>.
      <br><br>
      <a href="GSOC_2026_FINAL_SUBMISSION.md"><b>Read the GSoC 2026 Final Submission</b></a>
    </td>
  </tr>
</table>

## Overview

cBioPortal AI Curation Assistant is an AI-assisted system for curating cancer genomics studies into cBioPortal-compatible datasets.

It uses an agent-based workflow powered by Hermes together with specialized curation skills, cBioPortal validation, and Genome Nexus mutation annotation.

The assistant can be used through:

- the Hermes terminal UI (TUI)
- Slack

The Docker environment includes:

- Hermes Agent
- cBioPortal curation assistant and bundled skills
- cBioPortal validator
- Genome Nexus mutation annotation service
- persistent Hermes configuration
- shared study storage

## Requirements

Install:

* Git
* Docker
* Docker Compose

Check that Docker is available:

```bash
docker --version
docker compose version
```

## Quick start

### 1. Clone the repository

```bash
git clone <repository-url>
cd cbio-ai-curation-assistant
```

### 2. Create the environment file

```bash
cp .env.example .env
```

Open `.env` and configure an LLM provider.

Model identifiers are provider-specific and change over time. Replace the placeholders below with an identifier currently available from your provider.

Useful references:

* [Hermes AI provider guide](https://github.com/NousResearch/hermes-agent/blob/v2026.7.7.2/website/docs/integrations/providers.md)
* [OpenAI model catalog](https://developers.openai.com/api/docs/models)
* [Anthropic model overview](https://platform.claude.com/docs/en/about-claude/models/overview)

### Custom / OpenAI-compatible provider

```env
HERMES_LLM_PROVIDER=custom
HERMES_LLM_MODEL=your-provider-model-id
HERMES_LLM_BASE_URL=https://your-provider.example.com/v1
HERMES_LLM_KEY=your-custom-model-key
HERMES_LLM_API_MODE=codex_responses
```

### OpenAI

```env
HERMES_LLM_PROVIDER=openai-api
HERMES_LLM_MODEL=your-openai-model-id
HERMES_LLM_BASE_URL=https://api.openai.com/v1
HERMES_LLM_API_MODE=codex_responses
HERMES_LLM_KEY=

OPENAI_API_KEY=sk-...
```

### Anthropic

```env
HERMES_LLM_PROVIDER=anthropic
HERMES_LLM_MODEL=your-anthropic-model-id
HERMES_LLM_BASE_URL=https://api.anthropic.com
HERMES_LLM_API_MODE=anthropic_messages
HERMES_LLM_KEY=

ANTHROPIC_API_KEY=sk-ant-...
```

Set `HERMES_LLM_MODEL` to an identifier listed by the selected provider.

Provider-specific credentials such as `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are required when using the corresponding native Hermes provider.

### 3. Build and start

Build the Docker images:

```bash
docker compose build
```

Start the services:

```bash
docker compose up -d
```

Check their status:

```bash
docker compose ps
```

Both Hermes and Genome Nexus should be running. Genome Nexus should report a healthy status.

## Use the Hermes TUI

Start the terminal interface:

```bash
docker compose exec hermes hermes --tui
```

You can now interact directly with the curation assistant.

For example:

```text
Curate study PMC4048021 for cBioPortal.
```

Study files are stored under:

```text
./studies/
```

The directory is shared with the containers, so generated cBioPortal files remain available on the host.

## Use Hermes from Slack

Slack support is optional.

### 1. Create the Slack app

Open:

https://api.slack.com/apps

Then:

1. Select **Create New App**
2. Select **From an app manifest**
3. Choose your Slack workspace
4. Paste the contents of `slack-manifest.json`
5. Create the app

The provided manifest already contains the Slack scopes and event subscriptions required by Hermes.

Hermes Slack documentation:

https://github.com/NousResearch/hermes-agent/blob/v2026.7.7.2/website/docs/user-guide/messaging/slack.md

### 2. Create the App-Level Token

In the Slack app, open:

**Basic Information → App-Level Tokens**

Create a token with:

```text
connections:write
```

Copy the generated token:

```text
xapp-...
```

Socket Mode should already be enabled by the provided manifest.

### 3. Install the app

Open:

**OAuth & Permissions → Install to Workspace**

Install the app and copy the **Bot User OAuth Token**:

```text
xoxb-...
```

Keep this token together with the App-Level Token created in the previous step.

> **Important:** In some cases, the first Slack app installation may not apply all the OAuth scopes defined in `slack-manifest.json`.
>
> After starting Hermes, check the Hermes logs as described below. If Slack reports a `missing_scope` error, reinstall the app from **OAuth & Permissions → Reinstall to Workspace**.

You should also reinstall the app whenever Slack OAuth scopes are added or changed.

### 4. Configure Slack in `.env`

Add the Slack tokens:

```env
SLACK_APP_TOKEN=xapp-...
SLACK_BOT_TOKEN=xoxb-...
```

Optionally restrict access to specific Slack users.

Find your Slack Member ID from:

**Profile → More (...) → Copy member ID**

Then add:

```env
SLACK_ALLOWED_USERS=UXXXXXXXXXX
```

For multiple users:

```env
SLACK_ALLOWED_USERS=UXXXXXXXXXX,UYYYYYYYYYY
```

If left empty, Hermes can use its pairing mechanism to authorize users.

### 5. Recreate Hermes

After changing `.env`, recreate the Hermes container:

```bash
docker compose up -d --force-recreate hermes
```

A Docker rebuild is not required when only environment variables change.

### 6. Check the Hermes logs

After configuring Slack, check the Hermes logs:

```bash
docker compose logs -f --tail=100 hermes
```

A successful Slack startup should show:

```text
⚡️ Bolt app is running!
```

However, seeing this message does not necessarily mean that every Slack permission has been applied correctly.

Check the surrounding logs for errors such as:

```text
missing_scope
```

For example, Slack may report something similar to:

```text
The server responded with:
{'ok': False, 'error': 'missing_scope', ...}
```

If `missing_scope` appears, open the Slack app and go to:

**OAuth & Permissions → Bot Token Scopes**

Verify that the scopes defined in the current `slack-manifest.json` are present.

Then select:

**OAuth & Permissions → Reinstall to Workspace**

After reinstalling the app:

1. Copy the current **Bot User OAuth Token** (`xoxb-...`)
2. Update `SLACK_BOT_TOKEN` in `.env` if the token changed
3. Recreate Hermes:

```bash
docker compose up -d --force-recreate hermes
```

4. Check the logs again:

```bash
docker compose logs -f --tail=100 hermes
```

The `missing_scope` warning should no longer appear.

### 7. Pair your Slack account

If Hermes replies with a pairing code such as:

```text
Here's your pairing code: ABCD1234
```

approve it from the terminal:

```bash
docker compose exec hermes \
  hermes pairing approve slack ABCD1234
```

Then send the Slack message again.

Pairing information is stored in the persistent Hermes volume, so it normally does not need to be repeated when restarting or recreating the container.

### 8. Use Hermes in Slack

You can now mention or interact with Hermes according to the Slack configuration.

If Hermes responds to messages and the logs contain no Slack permission errors, the Slack integration is ready to use.

## Changing LLM provider

The LLM provider can be changed directly from `.env`.

For example, to switch from Anthropic to OpenAI:

```env
HERMES_LLM_PROVIDER=openai-api
HERMES_LLM_MODEL=your-openai-model-id
HERMES_LLM_BASE_URL=https://api.openai.com/v1
HERMES_LLM_API_MODE=codex_responses
HERMES_LLM_KEY=

OPENAI_API_KEY=sk-...
```

Then recreate Hermes:

```bash
docker compose up -d --force-recreate hermes
```

A Docker rebuild is not required.

In the Docker deployment, `.env` is the source of truth for:

* model provider
* model identifier
* base URL
* API mode

These values are reapplied when the Hermes container starts, so manual changes to the corresponding `model.*` settings inside the persistent Hermes configuration are replaced on restart.

The persistent Hermes volume does **not** need to be deleted when changing providers.

You can verify that the new configuration was applied by checking the logs:

```bash
docker compose logs --tail=100 hermes
```

For example, the bootstrap may report:

```text
[cbio-bootstrap] Configuring provider=openai-api
[cbio-bootstrap] Configuring model=your-openai-model-id
```

Then test the new provider from the TUI:

```bash
docker compose exec hermes hermes --tui
```

Slack can continue using the existing configuration and pairing after the container is recreated.

## Useful commands

### Check container status

```bash
docker compose ps
```

### Follow Hermes logs

```bash
docker compose logs -f hermes
```

### Show the last 100 Hermes log lines

```bash
docker compose logs --tail=100 hermes
```

### Follow Genome Nexus logs

```bash
docker compose logs -f genome-nexus
```

### Restart Hermes after changing `.env`

```bash
docker compose up -d --force-recreate hermes
```

### Open the Hermes TUI

```bash
docker compose exec hermes hermes --tui
```

### Open a shell inside the Hermes container

```bash
docker compose exec hermes bash
```

### Stop the deployment

```bash
docker compose down
```

### Stop the deployment and remove persistent Docker volumes

```bash
docker compose down -v
```

> **Warning:** `docker compose down -v` removes persistent Hermes state, including configuration and pairing information. It is normally not needed for regular restarts, `.env` changes, or LLM provider changes.

## Storage

The deployment keeps Hermes runtime state and cBioPortal study data separate.

### Hermes state

```text
/opt/data
```

contains Hermes runtime and persistent state.

This data is stored in a Docker volume and survives normal container recreation.

### Study data

```text
/opt/studies
```

contains cBioPortal study workspaces and generated curation artifacts.

On the host, studies are stored by default in:

```text
./studies
```

The directory is bind-mounted into the containers so study files remain directly accessible from the host.

The host location can be changed with:

```env
CBIO_STUDIES_DIR=/path/to/studies
```

## File permissions

Hermes and the Genome Nexus sidecar use the host UID/GID when writing shared study files.

The defaults are:

```text
UID 1000
GID 1000
```

If your Linux user uses different values, check them with:

```bash
id -u
id -g
```

and configure:

```env
CBIO_HOST_UID=1000
CBIO_HOST_GID=1000
```

Then recreate the affected containers if necessary.

## Troubleshooting

### Hermes does not pick up changes from `.env`

Recreate the Hermes container:

```bash
docker compose up -d --force-recreate hermes
```

A rebuild is not necessary when only `.env` values change.

Check the bootstrap output:

```bash
docker compose logs --tail=100 hermes
```

You should see the configured provider and model being applied during container startup.

### Slack does not work after the first installation

First check the Hermes logs:

```bash
docker compose logs -f --tail=100 hermes
```

Look specifically for:

```text
missing_scope
```

Hermes may still show:

```text
⚡️ Bolt app is running!
```

even when individual Slack API requests are failing because of missing permissions.

If `missing_scope` appears:

1. Open the Slack app
2. Go to **OAuth & Permissions → Bot Token Scopes**
3. Verify that the scopes from `slack-manifest.json` are present
4. Select **Reinstall to Workspace**
5. Copy the current `xoxb-...` Bot User OAuth Token
6. Update `SLACK_BOT_TOKEN` in `.env` if necessary
7. Recreate Hermes:

```bash
docker compose up -d --force-recreate hermes
```

Then inspect the logs again:

```bash
docker compose logs -f --tail=100 hermes
```

If stale OAuth permissions caused the problem, the `missing_scope` warning should disappear.

### Slack reports `missing_scope`

Make sure the app is using the scopes from the current `slack-manifest.json`.

Open:

**OAuth & Permissions → Bot Token Scopes**

Then select:

**Reinstall to Workspace**

Copy the current `xoxb-...` token into `.env` if it changed and recreate Hermes:

```bash
docker compose up -d --force-recreate hermes
```

Check the logs:

```bash
docker compose logs -f --tail=100 hermes
```

### Slack is connected but the user is denied

Either configure the user explicitly:

```env
SLACK_ALLOWED_USERS=UXXXXXXXXXX
```

or approve the pairing code returned by Hermes:

```bash
docker compose exec hermes \
  hermes pairing approve slack <PAIRING_CODE>
```

Then send the Slack message again.

### Genome Nexus does not start

Check the service status:

```bash
docker compose ps
```

Then inspect the Genome Nexus logs:

```bash
docker compose logs genome-nexus
```

Hermes waits for the Genome Nexus health check before starting.

### Inspect the resolved Docker configuration

Run:

```bash
docker compose config
```

This is useful for checking:

* environment-variable substitutions
* paths
* UID/GID values
* service configuration
* mounted directories

Be careful when sharing this output, as resolved configuration may contain environment values that should remain private.
