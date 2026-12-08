# №1 Marketing Hub · public demo

Public, static adaptation of the existing Marketing Studio publishing queue. Run a local static server from this folder, e.g. `python -m http.server 8000`, and open http://localhost:8000. No dependencies or credentials. Edits are saved to browser local storage; backup/import use JSON.

Demo only: no publication, no user accounts, no production storage. The supplied video is a synthetic test clip. Do not paste credentials, unpublished footage or personal data into the demo.

## Production path
1. Approved source clips and timestamped transcript → Windows CapCut editable timeline → 9:16 MP4 and separate SRT, with three different captions.
2. Human approves content and channel destination before a scheduled release.
3. Instagram: professional account OAuth and Reels container publishing. Telegram: bot with publish permission; a private queue triggers Bot API sendVideo at the chosen time. YouTube: channel OAuth; private first upload, optional SRT, explicit publishAt.
4. Real tokens, source footage and schedule belong in a private backend; no browser or repository secrets.

References: [CapCut](https://www.capcut.com/mcp/chatgpt), [Meta](https://developers.facebook.com/documentation/instagram-platform/content-publishing), [Telegram](https://core.telegram.org/bots/api#sendvideo), [YouTube](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert).
