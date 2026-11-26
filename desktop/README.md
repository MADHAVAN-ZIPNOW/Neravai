# Lawyer AI desktop app (Windows)

Electron shell that loads the existing Lawyer AI web app (same login, voice mode, cache) and adds safe access to folders on this PC.

## Run
```
cd desktop
npm install
npm test          # file-access safety tests
npm start         # opens the app (default http://localhost:5173)
```
Point it at another server with `LAWYER_AI_URL=https://your-host npm start`, or set `appUrl` in `app-config.json`
(packaged apps also read `%APPDATA%/Lawyer AI/config.json`).

## Build the Windows installer
```
npm run dist      # dist/Lawyer AI Setup 0.1.0.exe
```
Set `appUrl` in `app-config.json` to the real server address BEFORE building.

## File access
- The user adds folders with a folder picker. Only files inside added folders can be listed, searched or read.
- Allowed types: pdf, docx, doc, txt, rtf, odt, png, jpg, tif. Maximum 25 MB.
- "Ask AI to find" sends only file NAMES, folders and dates to the server (`POST /api/desktop/rank-files`), never contents.
- A chosen file goes through the same attachment flow as the paperclip button.

## Known limitation
Voice INPUT uses the browser's speech recognition, which Electron does not include. Voice replies (speech output) work;
spoken input needs a server-side speech-to-text (a separate task).
