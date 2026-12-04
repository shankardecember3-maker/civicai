# Put CivicAI on a phone

CivicAI is an installable mobile app (a PWA). Two free pieces work together:

1. **Streamlit Community Cloud** runs the app (Python, database, Gemini).
2. **GitHub Pages** hosts a small app shell (`docs/` folder) that opens the app full-screen with the CivicAI name and icon, so it behaves like an app on the home screen.

Both read from your GitHub repo, so every `git push` updates them.

## 1. Run the app online (Streamlit Community Cloud)

1. Push the latest code to GitHub (`git add .`, `git commit -m "mobile"`, `git push`).
2. Go to https://share.streamlit.io and sign in with GitHub.
3. Click **Create app** and pick your `civicai` repo, branch `main`, main file `app.py`.
4. Open **Advanced settings**:
   - Python version: choose **3.12** (or the newest one offered below 3.14).
   - Secrets: paste these two lines, with your real key:
     ```
     GEMINI_API_KEY = "paste-your-key-here"
     DEMO_MODE = "1"
     ```
5. Click **Deploy**. After a minute or two you get an address like `https://something.streamlit.app`. Copy it.

The key lives only in Streamlit's secrets box. It is never in GitHub.

## 2. Host the app shell (GitHub Pages)

1. Open `docs/config.js` and replace the placeholder with your Streamlit address:
   ```js
   window.CIVICAI_APP_URL = "https://something.streamlit.app";
   ```
2. `git add .`, `git commit -m "set app url"`, `git push`.
3. On GitHub open your repo, then **Settings -> Pages**. Under **Build and deployment** choose **Deploy from a branch**, branch `main`, folder **/docs**, and Save.
4. After about two minutes your shell is live at `https://YOUR-USERNAME.github.io/civicai/`.

## 3. Install it on a phone

- **Android (Chrome):** open the GitHub Pages address, tap the three-dot menu, then **Install app** (or **Add to Home screen**).
- **iPhone (Safari):** open the address, tap **Share**, then **Add to Home Screen**.

The CivicAI icon appears on the home screen and opens full-screen with no browser bar.

## Staying signed in

When someone logs in with "Keep me signed in on this phone" ticked (it is on by default), the phone stores a random token. The app signs them straight back in the next time it opens, even if they have not used it for a while. Details:

- The token lasts 30 days from the last visit and is renewed each time the app is used (`REMEMBER_DAYS` changes this).
- Only a hash of the token is stored on the server, never the token itself.
- **Log out** removes it. Changing the password signs out every other phone. Disabling an account stops its tokens working.

## Things to know (be honest with judges)

- **Free-tier data is temporary.** Streamlit Community Cloud can restart the app, and when it does the database and uploaded photos reset to the demo data. That is fine for a demo, but real use needs a proper database and file storage.
- **Sleeping app.** After a day or so of no visits the free app sleeps. The first open shows a "wake up" button and takes about a minute. Open it once before you present.
- **Real app-store app.** This is an installable web app, not a Play Store or App Store listing. If you need an `.apk` file, https://www.pwabuilder.com can package the GitHub Pages address as an Android app.

## If something goes wrong

| Problem | Try this |
|---|---|
| Shell page says "Setup needed" | `docs/config.js` still has the placeholder. Edit, push, wait a minute, refresh. |
| Shell shows a blank page or never loads | Open the Streamlit address directly. If it works there, wait for GitHub Pages to finish deploying and refresh. |
| Photo upload fails inside the installed app | Open the Streamlit address in the browser instead (the shell offers this link when loading is slow). Tell us, there is a setting we can change. |
| Old version still showing on the phone | Close the app fully and reopen it. If it persists, remove it and install again. |
| App asks for login every time | Make sure "Keep me signed in on this phone" is ticked and the phone is not in private browsing. |
