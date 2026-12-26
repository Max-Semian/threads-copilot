# Known issues

- Prospects, Reply button: never sends. `send_reply` in `api/outreach.py` calls `asyncio.run()` inside the running event loop, returns 502 and saves a false `rejected` attempt.
- Leads page: status "Converted" is not in `LeadStatus` (the backend has `won`), so choosing it is rejected.
- Leads page: the status filter is not sent to the API.
- Prospects CSV export ignores the search filter and does not neutralize cells starting with `=`, `+`, `-`, `@`.
- Prospects "Ignore" promises a blocklist entry but only sets the status.
