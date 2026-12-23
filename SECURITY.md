# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Report them privately through
[GitHub's private vulnerability reporting](https://github.com/CodeCaroS/unsaid/security/advisories/new).

Include what you found, how to reproduce it, and which version or commit you used. You will get an answer
as soon as possible, usually within a week.

## Supported versions

Only the latest release on `main` gets security fixes.

## Threat model in short

unsaid is meant to run on your own computer, for you. Its defences are aimed at:

- **websites you visit** that try to talk to the UI on `localhost` (cross-site requests, DNS rebinding),
- **links you paste** that point at your own machine or network (server-side request forgery),
- **files and captions** that contain markup (cross-site scripting in the result view),
- **media files that are something else**: playlists and lists that make FFmpeg open other files or addresses, and images that fill the memory once decoded,
- **password guessing**, when the UI is open to a network: after 10 wrong passwords in a minute, only browsers that were already signed in get an answer,
- **a compromised dependency or parser** inside the container (non-root, read-only file system, no capabilities).
- **hostile PDFs** (a crash, hang or memory blow-up in the PDF engine): PDFs are read in a separate process with a time and memory limit, without JavaScript, forms or attachments. Hidden text in a PDF's text layer is kept as text, it is not a defence against prompt injection.

The phone inbox (`POST /api/inbox`) is off unless `UNSAID_INBOX_TOKEN` is set. Its token can only add links,
which then go through the same network checks as every other link. Anyone who has the token can fill your queue,
so keep it out of shared screenshots and make a new one if a phone is lost.

The web UI has no user accounts. If you expose it beyond `localhost`, set `UNSAID_PASSWORD` and put an
HTTPS reverse proxy in front of it. See the Security section of the [README](README.md#security).
