# Known issues

- Leads page: status "Converted" is not in `LeadStatus` (the backend has `won`), so choosing it is rejected.
- Leads page: the status filter is not sent to the API.
- Prospects CSV export ignores the search filter and does not neutralize cells starting with `=`, `+`, `-`, `@`.
- Prospects "Ignore" promises a blocklist entry but only sets the status.
- Prospects Reply: not tried against the real Threads API yet. The docs advise waiting about 30 s between creating and publishing a container; the client publishes at once.
- Prospects Reply: no check that the prospect was already contacted, and a timeout after publishing is saved as `rejected`, so a retry can post a duplicate.
- Secrets can still be printed by: a rejected Telegram bot token (python-telegram-bot puts it in the startup error), `hub_verify_token` in the webhook access log, `test_post.py` (last 20 characters of the token).
- 5xx alerts in `main.py` may send the request body to Telegram, for `/auth/login` that is the password (from reading the code, not reproduced).
