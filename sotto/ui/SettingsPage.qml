import QtQuick
import QtQuick.Layouts
import Sotto

Page {
    id: page
    title: "Settings"
    readonly property var s: hub.settings
    property int keep: -1  // the shorter time that was chosen for "Keep for", until there's a yes
    property string tooOld
    function keepFor(days) {
        if (days === 0 || s.keep_days > 0 && days >= s.keep_days) { keep = -1; return hub.set("keep_days", days) }
        tooOld = hub.olderThan(days); keep = days; calm.restart()
    }
    function back() { if (keep < 0) return false; keep = -1; kept.forceActiveFocus(); return true }
    Component.onCompleted: { hub.findMicrophones(); asking.findVoice() }

    component Heading: Text { font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink; Layout.topMargin: 30; Layout.bottomMargin: 4 }

    Heading { text: "Dictation" }
    SettingRow { title: "Dictation key"; detail: "Hold to talk, double-tap for hands-free. With Space it starts a long recording, and with Shift it edits the text you've selected."; Dropdown { model: hub.hotkeys; value: page.s.hotkey; onPicked: v => hub.set("hotkey", v) } }
    component Letter: Dropdown { property var taken; width: 120; model: "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(l => ({ value: l.toLowerCase(), label: l })).filter(l => !taken.includes(l.value)) }  // two things can't share a letter
    SettingRow { visible: engine.lastLabel !== ""; title: "Key for fixing the last one"; detail: "Hold the dictation key and press this one. What you said last opens on a small card: put a word right, press Enter, and LibreWispr remembers it."; Letter { taken: [page.s.notes_key, page.s.ask_key, page.s.hide_key]; value: page.s.fix_key; onPicked: v => hub.set("fix_key", v) } }
    SettingRow { visible: capture.canSee; title: "Key for taking notes"; detail: "Hold the dictation key and press this one to take notes of the window in front, with Shift to choose one. The same again to stop."; Letter { taken: [page.s.fix_key, page.s.ask_key, page.s.hide_key]; value: page.s.notes_key; onPicked: v => hub.set("notes_key", v) } }
    SettingRow { visible: engine.lastLabel !== ""; title: "Key for putting the pill away"; detail: "Hold the dictation key and press this one, and the pill drops out of sight. The same again, or one tap on the dictation key, gets it back."; Letter { taken: [page.s.fix_key, page.s.notes_key, page.s.ask_key]; value: page.s.hide_key; onPicked: v => hub.set("hide_key", v) } }
    SettingRow { title: "Microphone"; Dropdown { model: hub.mics; value: page.s.mic; onPicked: v => hub.set("mic", v) } }
    SettingRow { visible: engine.keepsMicrophone; title: "Keep the microphone ready"; detail: "It stays open for " + engine.keptFor + " after a dictation, so that the next one starts at once and no first word is cut off. Your system shows it as in use. What it hears in between isn't saved and goes nowhere."; Toggle { checked: page.s.mic_ready; onClicked: hub.set("mic_ready", checked) } }
    SettingRow {
        title: "Language"; detail: "Choosing one helps with very short dictations. Used by Cohere Transcribe and by servers that support it."
        Dropdown { model: [["", "Work it out"], ["en", "English"], ["ar", "Arabic"], ["zh", "Chinese"], ["nl", "Dutch"], ["fr", "French"], ["de", "German"], ["el", "Greek"], ["it", "Italian"], ["ja", "Japanese"], ["ko", "Korean"], ["pl", "Polish"], ["pt", "Portuguese"], ["es", "Spanish"], ["vi", "Vietnamese"]].map(l => ({ value: l[0], label: l[1] })); value: page.s.language; onPicked: v => hub.set("language", v) }
    }
    SettingRow { title: "Type long recordings too"; detail: "When one ends, its text goes into the window you started it in, if that's still in front. Always saved to Recordings as well."; Toggle { checked: page.s.paste_long; onClicked: hub.set("paste_long", checked) } }
    SettingRow { title: "Say \"press enter\" to send"; detail: "At the end of a dictation, it presses Enter instead of typing the words."; Toggle { checked: page.s.press_enter; onClicked: hub.set("press_enter", checked) } }
    SettingRow { visible: engine.lastLabel !== ""; title: "Paste the last one again"; detail: engine.lastLabel + ", in any app. If the last dictation failed or was cancelled, LibreWispr brings it back first."; Toggle { checked: page.s.paste_key; onClicked: hub.set("paste_key", checked) } }
    SettingRow { visible: engine.looksAround; title: "Fit my words into the text"; detail: "In the middle of a sentence they get no capital and no full stop. For that, LibreWispr looks at the text around the cursor when you let go of the key. It isn't saved or sent."; Toggle { checked: page.s.fit; onClicked: hub.set("fit", checked) } }
    SettingRow { visible: engine.handsPictures; title: "Paste a new screenshot before my words"; detail: "When you've just copied a picture and talk to a coding agent in a terminal. Otherwise the picture stays on the clipboard, and you paste it yourself."; Toggle { checked: page.s.picture_along; onClicked: hub.set("picture_along", checked) } }
    SettingRow { title: "Sound"; detail: "When recording starts and stops. Choose one to hear it."; Dropdown { width: 200; model: hub.sounds; value: page.s.sound; onPicked: v => { hub.set("sound", v); hub.hear(v) } } }
    SettingRow { title: "Mute other sounds while I dictate"; detail: "Music and videos are silent until you've finished. Calls are never muted."; Toggle { checked: page.s.hush; onClicked: hub.set("hush", checked) } }
    SettingRow { last: true; title: "Always show the pill"; detail: engine.hiddenUntil ? "Hidden until " + engine.hiddenUntil + ", except while you dictate." : "Off keeps it out of sight until you dictate. " + (engine.hideLabel ? engine.hideLabel + " does the same" : ""); Toggle { checked: page.s.idle_pill && !engine.hiddenUntil; onClicked: hub.set("idle_pill", checked) } }

    Heading { text: "Memory" }
    SettingRow {
        title: "Ask about what you've said"; detail: (engine.askLabel ? "Hold " + engine.askLabel.split(" + ").slice(0, -1).join(" + ") + " for a moment and tap " + engine.askLabel.split(" + ").pop() + ", ask, and let go. " : "") + "Or type a question into the search box on Home. " + asking.searched
        Dropdown { width: 200; model: [{ value: "?", label: "With the ? key" }, { value: "m", label: "With M" }, { value: "a", label: "With A" }, { value: "", label: "No key" }].filter(k => ![page.s.notes_key, page.s.fix_key, page.s.hide_key].includes(k.value)); value: page.s.ask_key; onPicked: v => hub.set("ask_key", v) }
    }
    SettingRow { title: "Search my dictations"; detail: "What is off isn't in the index at all. Your history stays as it is."; Toggle { checked: page.s.memory_dictations; onClicked: hub.set("memory_dictations", checked) } }
    SettingRow { title: "Search my recordings"; detail: "Transcripts, slides and written notes."; Toggle { checked: page.s.memory_recordings; onClicked: hub.set("memory_recordings", checked) } }
    SettingRow { title: "Search my work with agents"; detail: "What you've said to coding agents and in terminals."; Toggle { checked: page.s.memory_agents; onClicked: hub.set("memory_agents", checked) } }
    SettingRow { title: "Write an answer"; detail: asking.writer; last: !asking.canSpeak; Toggle { checked: page.s.memory_write; onClicked: hub.set("memory_write", checked) } }
    SettingRow { visible: asking.canSpeak; title: "Read answers aloud"; detail: "When you asked out loud. Uses the voice that came with your system."; last: true; Toggle { checked: page.s.read_aloud; onClicked: hub.set("read_aloud", checked) } }

    Heading { text: "App" }
    SettingRow { title: "Appearance"; Segments { value: page.s.theme; options: [{ value: "system", label: "Match my system" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]; onPicked: v => hub.set("theme", v) } }
    SettingRow { title: "Start when I log in"; Toggle { checked: page.s.autostart; onClicked: hub.set("autostart", checked) } }
    SettingRow { last: true; title: "Look for a new version once a day"; detail: "Asks GitHub which version is the newest, and shows it on Home. Nothing is installed without your click."; Toggle { checked: page.s.updates === "yes"; onClicked: hub.set("updates", checked ? "yes" : "no") } }

    Heading { text: "History" }
    SettingRow { title: "Save what I dictate"; detail: "Text only, stored on this computer."; Toggle { checked: page.s.history; onClicked: hub.set("history", checked) } }
    SettingRow { title: "Know my project's names"; detail: "In a terminal, file and function names come out the way the open project spells them. Names stay on this computer."; Toggle { checked: page.s.project_names; onClicked: hub.set("project_names", checked) } }
    SettingRow { title: "Know the names of common tools"; detail: "In terminals, editors and AI chats, \"cube control\" becomes kubectl and \"git hub\" becomes GitHub. In English."; Toggle { checked: page.s.tool_names; onClicked: hub.set("tool_names", checked) } }
    SettingRow { title: "Learn the words I use"; detail: "From finished dictations and your corrections in the history."; Toggle { checked: page.s.learn; onClicked: hub.set("learn", checked) } }
    SettingRow { title: "Notice words I put right"; detail: "When you delete and retype a word just after a dictation, LibreWispr offers it for your dictionary. It follows the keys only while you change that text, keeps nothing without asking, and never looks at anything else you type."; opacity: page.s.learn ? 1 : 0.4; Toggle { checked: page.s.notice_fixes && page.s.learn; onClicked: hub.set("notice_fixes", checked) } }
    SettingRow { title: "Learn overnight"; detail: "While the computer is plugged in and nobody uses it, LibreWispr goes over your corrections and learns how you like things written. New things are only kept if they help. Needs your history. Early version."; Toggle { checked: page.s.overnight; onClicked: hub.set("overnight", checked) } }
    SettingRow {
        title: "Keep for"; detail: "Older dictations and recordings are deleted automatically."
        Dropdown { id: kept; width: 200; model: [{ value: 0, label: "Forever" }, { value: 1, label: "1 day" }, { value: 7, label: "1 week" }, { value: 30, label: "30 days" }, { value: 90, label: "90 days" }, { value: 365, label: "1 year" }]; value: page.keep < 0 ? page.s.keep_days : page.keep; onPicked: v => page.keepFor(v) }
    }
    SettingRow {  // a shorter time deletes at once and for good, so nothing is stored or deleted before a yes
        visible: page.keep >= 0; title: page.tooOld ? "Delete " + page.tooOld + " now?" : "Delete what gets older than that?"
        detail: page.tooOld ? "That is everything older, and it can't be undone. Later, what gets too old is deleted by itself." : "Nothing is that old yet. From then on it's deleted by itself, for good."
        Row {
            spacing: 8
            Btn { id: no; text: "Cancel"; onClicked: page.back() }
            Btn { danger: true; text: page.tooOld ? "Delete" : "Yes"; enabled: !calm.running; onClicked: { hub.set("keep_days", page.keep); page.back() } }  // not by the rest of a double click on the list
        }
        Timer { id: calm; interval: 600; onTriggered: if (page.keep >= 0) no.forceActiveFocus(Qt.TabFocusReason) }  // which also brings the question into view
    }
    SettingRow { title: "Keep the sound of long recordings"; detail: "Off deletes each piece of audio once it's been turned into text. On uses about 115 MB an hour."; Toggle { checked: page.s.keep_audio; onClicked: hub.set("keep_audio", checked) } }
    SettingRow {
        title: "Delete history"; detail: "Removes every dictation. Long recordings and your word count stay."
        SureBtn { danger: true; what: "Delete history"; ask: "Really delete everything"; onConfirmed: hub.clearHistory() }
    }
    SettingRow {
        last: true; title: "Forget what you've learned"; detail: "Keeps only the dictionary words you added yourself."
        SureBtn { danger: true; what: "Forget"; ask: "Really forget"; onConfirmed: hub.forgetLearned() }
    }
    SyncSection {}
    Text { Layout.topMargin: 26; text: "LibreWispr " + hub.version + ", free software under the GNU GPL"; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
}
