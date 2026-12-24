# What people use LibreWispr for

Most of these come down to one habit: **say it while you still know it.** All of them work with what's in the app today, on your own computer.

## Working with AI agents

- **Ramble first, then let the agent work.** Hold the key, or add Space for a long one, and tell your agent everything you know about the problem, the messy way. It lands in the prompt of whichever agent you use, and you keep a copy.
- **Answer from anywhere.** With [`librewispr connect`](agents.md), an agent's question comes up as a small card in whatever app you're in. Say the answer and carry on.
- **Judge what AI wrote.** Keep your eyes on the answer and say what's wrong with it. The note goes straight into your spreadsheet.
- **Start again after a crash.** `claude "$(librewispr recap)"` opens a new session with everything you said in the last one.

## Meetings, calls and lectures

- **The call note, before the next call.** Hang up, hold a key, and say what happened. It's in the ticket, the CRM or the file while you still remember it.
- **Notes that write themselves.** Record a call or a lecture and get a short summary, what was decided, who does what by when, and what's still open. [Long recordings](recordings.md)
- **Interviews and statements.** Record a long conversation, get the full text with times, and correct it at your own pace. For work with confidential material, the point is that no company ever receives it. Ask before you record: in many places you have to.
- **Handing over what you know.** Walk through a system and talk for an hour. The next person gets notes, pictures of what you showed, and the full text.

## Writing

- **A first draft in your own words.** Say it the way you'd explain it to a friend.
- **Commit messages with the reason in them.** `git commit -m "$(librewispr listen)"`
- **Replies you give all the time.** Say "thanks for the report" and a snippet drops in the whole paragraph.
- **Think in your language, write in English.** Select what you said, hold Shift and the key, and say "translate this to English". Read it before you send it.

## When your hands are busy, or hurt

- **Type much less.** One key does most of it, and it can be a function key, so a foot pedal that sends F13 may work for you too.
- **Keep a log while you work.** During an outage, at the workbench or in a lab, start one recording and talk as you go. `librewispr record --to log.md` fills a file with what you did, in order.

## Files and scripts

- **Any recording into text.** `librewispr transcribe interview.mp4 --times`, for audio and video of any length.
- **A pipe for your voice.** `librewispr listen` prints what you say. Send it to a to-do list, a home automation, or any script.

Do you use it for something else? [Tell us](https://github.com/librewispr-org/librewispr-app/issues), we'd love to add it.
