# Client Leads

Every 30 minutes GitHub Actions collects fresh posts where clients look for web design, development or SEO/AEO help (Bluesky, Hacker News, Freelancer.com, Remote OK, Jobicy, We Work Remotely, optionally SAM.gov) and appends them to `candidates.json`.

A Claude scheduled task reads `candidates.json` every hour, keeps the real client leads and shows them as a table.

## Settings

Edit `config.py`: search phrases and keywords.

Optional secret `SAM_API_KEY` (free key from sam.gov) adds US federal website RFPs once a day.

## Run by hand

Actions > Client Leads > Run workflow. Tick "dry run" to only see candidates in the log.
