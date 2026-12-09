# Telegram publishing worker: private test only

This is a standalone proposal for the static Marketing Hub; it does not change the public site, enable any scheduler, or read the browser queue yet. Python 3.10+ with no external dependencies. It supports text, a single photo, or a Telegram album of up to 10 photos. It does not support video yet.

1. Copy `example.job.json` outside the checkout, to a private runtime folder. Set the **numeric channel ID**, a future ISO-8601 timestamp with a timezone, approved caption, and private relative photo paths (optional). Do not commit the job, its media, the ledger or credentials.
2. Run `python worker.py /private/job.json`. It is a dry run: no network calls or credential access. Review the exact text, ordered photos, destination and time. Copy the shown `sha256` into `approved_sha256` only after the owner approves that exact release.
3. In the test channel, grant a newly created bot only the necessary **Post Messages** permission. Set the new bot token and the same numeric target in the private runtime as `TELEGRAM_BOT_TOKEN` and `TELEGRAM_TEST_CHANNEL_ID`. Run `python worker.py /private/job.json --verify` to check the destination and that bot's rights without sending a message.
4. Once ready for a real **test** release, set `ENABLE_TELEGRAM_TEST_PUBLISH=1` only in the private runtime and run `python worker.py /private/job.json --live-test --ledger /private/delivery.sqlite3`. To schedule it, configure the private host's scheduler to run that same command once a minute, using the same persistent ledger and private runtime environment. The first invocation in the one-hour window can send; later invocations for that digest return the recorded result. Keep the schedule disabled until the destination, content, and time are approved.
5. `needs_review` means verify manually in Telegram before attempting anywhere else. Do not delete or reset a delivery record merely because a request timed out. A failed preflight (before the send attempt) is safe to troubleshoot; the send reservation prevents a repeat after any uncertain delivery.

Do not share the bot token in chat, browser storage, a command pasted into public logs, or GitHub. The exact text, photo bytes/order, numeric ID and schedule are bound to the approved digest. Telegram accepts an album's caption on its first photo. A production rollout needs private persistent hosting, account setup and separate platform adapters, including Instagram OAuth and VK authorization; none are configured by this proposal.

Run offline tests: `python -B -m unittest discover -s publisher -p 'test_*.py' -v`.

Official: [Telegram Bot API](https://core.telegram.org/bots/api#sendmediagroup), [channel rights](https://core.telegram.org/bots/api#chatmemberadministrator), [Instagram publishing](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing/).
