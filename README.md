# Client Leads

Every 30 minutes the script collects fresh client posts (Reddit, Bluesky, Hacker News, Remote OK, Jobicy, We Work Remotely), lets Claude Haiku keep only real clients that need web design or development, and posts them to Slack. Once a day it posts a report on which sources work.

## Secrets (Settings > Secrets and variables > Actions)

- `ANTHROPIC_API_KEY` - key from console.anthropic.com
- `SLACK_WEBHOOK_URL` - Slack incoming webhook for the leads channel
- `BSKY_HANDLE`, `BSKY_APP_PASSWORD` - optional, only if Bluesky search needs login

## Settings

Edit `config.py`: minimum score, subreddits, Bluesky phrases, keywords.

## Run by hand

Actions > Client Leads > Run workflow. Tick "dry run" to only see candidates in the log.
