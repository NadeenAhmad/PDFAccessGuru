# Session script: P0x

About 60 minutes (at most 85). Read the **Say** parts as written. Fill in the notes sheet at the end of this file as you go.

**Rules:** don't explain the tool, and don't help during the tasks. Exception: if they are stuck for about 2 minutes or want to give up, first ask "What would you look for now?". If that is not enough, point to the area of the screen. Write down the time and the hint; the task then counts as "completed with help".

## Before the call

- Study key needed? On openrouter.ai, go to Settings → Keys → Create key. Name: `study1-P0x`; credit limit: 1 EUR.
- Have ready: this file, a stopwatch, `task-A-workshop-handout.pdf` and their link: [LINK]
- Keep the recording off.

## 1. Welcome and consent (5 min)

> **Say:** "Thank you for taking part. In the next hour you will try a tool that makes PDF files accessible. We are testing the tool, not you; if something is unclear, that is exactly what we want to find out. You can stop at any time."

- Paste their link in the chat: [LINK]. They tick the consent boxes.
- Ask whether they said yes to recording. Start the recording only if they did.

## 2. Background (3 min)

- They fill in part A in the same form.

## 3. Install (5–10 min, timed separately)

> **Say:** "Please share your screen. We will now install PDFAccessGuru together."

- Paste the line for their system in the chat. They copy **only this one line** (not the text of the install file), paste it and press Enter.
  - **Mac** (Terminal):
    `curl -LsSf https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.sh | sh`
  - **Windows** (Command Prompt or PowerShell, opened the normal way, **not** "Run as administrator"):
    `powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/NadeenAhmad/PDFAccessGuru/main/code/PDFAccessGuru/installers/install.ps1 | iex"`
- Wait for **"Done. PDFAccessGuru 1.1.9 is installed."** (1–3 min).
  - **It stops with an error:** it names the step that failed. They run the same line once more; if it fails again, use plan B.
  - **It says it was installed for another account** (administrator): close that window, open a normal one, and run the line again.
- They open PDFAccessGuru from the **desktop icon** or the Start menu (Windows), or from the Applications folder in their home folder (Mac).
  - **Windows search doesn't find it yet:** they paste the last line the installer printed; it opens the app.
- The first start shows **"First step: download the helper programs"** at the top: they click **Download them now** (about 1 min). The start button turns on by itself when it is done; if it stays grey, they reload the page. The tour opens; don't explain it. Note whether they go through it or skip it.
- Note the start and end times, problems and hints.
- **Still failing after 10 minutes:** use plan B. Share your screen with PDFAccessGuru open and give them remote control. They send you the Task B file.
- **Installed before the call:** note it. If the app shows **Update now**, they click it (it updates to 1.1.9 in a few seconds). Then go to step 4.

## 4. AI choice (2 min, not timed)

> **Say:** "The tool can write descriptions of pictures with an AI. With an online AI, the pictures and text of the file are sent to that company. With the AI on your computer, or with simple rules, nothing leaves your computer."

- **Study key:** paste it in the chat; don't read it aloud. In the app they click **Choose who writes the descriptions** → **An online AI like ChatGPT** → **Your API key** → **Save API key**.
- **Local AI:** only if Ollama is already installed; the app finds it by itself.

## 5. Think aloud (1 min)

> **Say:** "While you work, please say what you are thinking: what you are looking for, what you expect, what surprises you. If you go quiet, I may remind you. I will not answer questions about the tool during the tasks, because we want to see how it works without help, but you can ask anyway; it helps us."

## 6. Task A: the example handout (at most 20 min)

- Send `task-A-workshop-handout.pdf` in the chat.

> **Say:** "This is a handout a colleague made for a workshop. It will be sent to everyone in your organisation, including people who use a screen reader or a magnifier. Please use PDFAccessGuru to make it accessible, so that you would be happy to send it out. Tell me when you are done."

- Start the stopwatch when they start working in the app. Stop it when they say they are done, or at 20 min.
- Don't mention the tour button, the review page or the report.

## 7. Task B: their own file (at most 20 min)

> **Say:** "Now please do the same with one of your own PDF files. Before you start, please decide which AI to use for this file. Remember that an online AI sends the content of the file to that company. Tell me when you are done."

- Time it the same way as Task A.
- If they agreed to let you keep their files:

> **Say:** "Could you please send me the two new PDF files after the session?"

## 8. Questionnaires (5 min)

> **Say:** "Please fill in two short questionnaires about the tool as a whole."

- Paste the same link again: [LINK]. They stop sharing their screen while they answer.

## 9. Interview (15 min)

Ask the questions in order. Follow up on what they say, and skip anything they already answered. Ask about moments you noted: "When you …, what did you expect?"

1. How would you describe your experience with PDFAccessGuru to a colleague? What was easiest, and what was hardest or most confusing?
2. How sure are you that the files, especially your own, are now accessible? Did you know what the tool changed?
3. What did you think of the picture descriptions the AI wrote? Would you send them out as they are?
4. How did you decide which AI to use? Would your organisation allow an online AI for your documents?
5. Compared with how you make documents accessible today (if you do), what is better or worse? For which of your documents would you use PDFAccessGuru, and what would stop you?
6. If you could change one thing about the tool, what would it be? Is there anything else you would like to tell us?

## 10. End (2 min)

- If they used the study key: "Please click **Remove API key** in the app."

> **Say:** "Thank you very much. If you think of anything else, write to me at any time."

- Stop the recording.

## After the call (same day)

- Delete the study key in OpenRouter.
- Save their files (if they agreed) in the private study folder, never in a repository.
- Fill in one row of the results sheet (the published, anonymised version is `results/user-study-1/sessions.csv`).
- Keep the recording only in the private study folder.

---

## Notes sheet

Participant: P0x · Date: · Operating system: · Browser: · Recording: yes / no · Install: minutes · problems · plan B yes/no · Tour: went through / skipped

| | Task A | Task B |
|---|---|---|
| AI used (own key / study key / local / none) | | |
| Start – end time, minutes | | |
| Completed (yes / with help / no) | | |
| Hints given (time + what) | | |
| Reopened the guided tour | | |
| Options changed (description detail, contrast, report) | | |
| Opened the review page | | |
| Picture descriptions: kept / edited / rewritten (count) | | |
| Looked at reading order or hidden decoration | | |
| Opened the report | | |
| Errors or confusion (time + what) | | |
| Notable quotes (time + words) | | |

Task B file: type (report, slides, form, ...), pages, language, made with (Word, PowerPoint, LaTeX, InDesign, ...):

Interview notes:
