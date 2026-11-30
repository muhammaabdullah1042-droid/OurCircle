# OurCircle

A private, invite-only social space for four friends. Built with Flask, SQLite, HTML, CSS and a little JavaScript.

## Included

- Exactly four accounts maximum (the creator plus up to three friends)
- Invite-code registration (each invite code works once)
- Password hashing and session-based login
- Social feed with captions and image/video uploads
- Likes and comments
- Shared group chat with message refresh
- Member directory and editable profile
- Responsive premium dark interface

## Important limitations

- This is a small private-friends project, not a replacement for WhatsApp or a hardened social network.
- Group messages are **not end-to-end encrypted**. All members can read the shared group chat.
- Uploaded files and messages are visible to all four members.
- There are no private one-to-one messages, password reset emails, voice/video calls, or push notifications yet.
- Use only content you own or have permission to share. Do not try to access private Instagram or other third-party content.
- For a real deployment, use a persistent disk or managed database/storage. Render's free web service filesystem is temporary; data and uploads can disappear on restart/redeploy. The included `render.yaml` uses a paid Starter service with a persistent disk.
- Keep your `SECRET_KEY`, creator password and invite codes private. Never commit `.env` or secrets to GitHub.

## Run locally

Requires Python 3.10 or newer.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Set environment variables before the first run:

```bash
# Linux/macOS
export SECRET_KEY="a-long-random-secret-value"
export CREATOR_USERNAME="abdullah"
export CREATOR_NAME="Muhammad Abdullah"
export CREATOR_PASSWORD="choose-a-unique-password"
export INVITE_CODES="private-code-for-friend-1,private-code-for-friend-2,private-code-for-friend-3"
export COOKIE_SECURE="false"  # local HTTP only; keep true on HTTPS hosting
python app.py
```

On Windows PowerShell, use `$env:NAME="value"` instead of `export NAME="value"`.

Open `http://127.0.0.1:5000`.

The creator account is initialized only when `CREATOR_PASSWORD` is set on first startup and no creator account with that username exists. Create three strong, different invite codes and share one privately with each friend. Each code can be used once.

## Deploy to Render

1. Upload this project to a **private GitHub repository**.
2. In Render, choose **New + → Blueprint** and connect that repository.
3. Render reads `render.yaml`. The included configuration selects a Starter web service and attaches a 1 GB persistent disk; this is a paid setup.
4. In the Render service environment settings, enter:
   - `CREATOR_PASSWORD`: a unique password of at least 10 characters.
   - `INVITE_CODES`: three different, hard-to-guess codes separated by commas.
5. Deploy. Open the generated Render URL and sign in with username `abdullah` and the creator password.
6. Send each friend one invite code and the website URL.

If you choose Render's free service instead, remove the `plan` and `disk` sections from `render.yaml` and set `DATA_DIR` to a writable folder such as `/opt/render/project/src/data`; **that is for testing only**, because the free filesystem is not persistent.

## Security checklist

- Use a long unique creator password and unique invite codes.
- Keep the GitHub repository private.
- Do not publish secrets in screenshots or chat.
- Do not upload sensitive documents or anything you would not want all three friends to see.
- Back up the persistent data directory regularly.
- Add HTTPS through your hosting provider; do not disable it.
