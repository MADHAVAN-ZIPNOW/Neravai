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

## Project folder (the AI works in a folder)
- "Project or folder" under the message box picks the folder. Messages then go to `POST /api/chat/project-agent`, where Claude has four tools
  (list_files, read_file, write_file, edit_file) that the server only RELAYS to this app; the work happens here (`src/project-tools.js`).
- Looking (list/read) is automatic inside the chosen folder. Changing a file always asks first: Allow once / Always allow (until the app is
  reloaded or the folder changes) / Deny. The old version is copied to `%APPDATA%/Lawyer AI/backups` before any change.
- Text files (.txt .md .csv .json .html .xml) and Word files (.docx, up to 10 MB). For a .docx the server reads/edits the file with python-docx
  (one exact edit inside one paragraph, formatting kept; new .docx only from plain text, an existing one is never replaced); this app saves it
  only if the file did not change meanwhile, after the user allows it. Old .doc files are not supported. A .pdf can only be read (the server extracts its text page by page; scanned or garbled-font pages are read by OCR, English + Tamil, up to 8 pages per request, with a confidence mark). Paths cannot leave the folder (symlinks and `..` are refused); hidden folders are skipped.

- Pictures (.png .jpg .tif) can be read: the server reads them by OCR, like a scanned PDF. `search_files` finds files by the words inside them
  (file names, text files and Word files; PDF and picture contents are not searched, only their names). While OCR runs the chat shows
  "Reading page 3 of 8 with OCR…".
- Find a file anywhere on this PC (`find_on_computer`): when the user does not know where a file is, Claude asks permission (popup), then
  `src/find-files.js` searches file NAMES in Downloads, Desktop, Documents, OneDrive and every fixed drive (never Windows, Program Files,
  ProgramData, AppData, the recycle bin, hidden folders or links; 30 s limit). The app shows the matches with their folder and a preview
  (PDF, picture, text, Word text), and the user presses "This is the file". Only then can Claude read or edit that ONE file (the other files
  next to it stay closed); the chosen file shows as a chip under the message box. Confirmations are forgotten when the app restarts.
- Web: in the project chat Claude can search and open web pages, but each one first shows the exact search words or address in a popup
  (Allow once / Always allow / Deny); nothing is sent without the answer.

## Known limitation
Voice INPUT uses the browser's speech recognition, which Electron does not include. Voice replies (speech output) work;
spoken input needs a server-side speech-to-text (a separate task).
