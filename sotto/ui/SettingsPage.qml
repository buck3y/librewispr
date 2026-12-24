import QtQuick
import QtQuick.Layouts
import Sotto

Page {
    id: page
    title: "Settings"
    readonly property var s: hub.settings
    Component.onCompleted: hub.findMicrophones()

    component Heading: Text { font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink; Layout.topMargin: 30; Layout.bottomMargin: 4 }

    Heading { text: "Dictation" }
    SettingRow { title: "Dictation key"; detail: "Hold to talk, double-tap for hands-free. With Space it starts a long recording, and with Shift it edits the text you've selected."; Dropdown { model: hub.hotkeys; value: page.s.hotkey; onPicked: v => hub.set("hotkey", v) } }
    SettingRow { visible: capture.canSee; title: "Key for taking notes"; detail: "Hold the dictation key and press this one to take notes of the window in front, with Shift to choose one. The same again to stop."; Dropdown { width: 120; model: "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").map(l => ({ value: l.toLowerCase(), label: l })); value: page.s.notes_key; onPicked: v => hub.set("notes_key", v) } }
    SettingRow { title: "Microphone"; Dropdown { model: hub.mics; value: page.s.mic; onPicked: v => hub.set("mic", v) } }
    SettingRow {
        title: "Language"; detail: "Choosing one helps with very short dictations. Used by Cohere Transcribe and by servers that support it."
        Dropdown { model: [["", "Work it out"], ["en", "English"], ["ar", "Arabic"], ["zh", "Chinese"], ["nl", "Dutch"], ["fr", "French"], ["de", "German"], ["el", "Greek"], ["it", "Italian"], ["ja", "Japanese"], ["ko", "Korean"], ["pl", "Polish"], ["pt", "Portuguese"], ["es", "Spanish"], ["vi", "Vietnamese"]].map(l => ({ value: l[0], label: l[1] })); value: page.s.language; onPicked: v => hub.set("language", v) }
    }
    SettingRow { title: "Type long recordings too"; detail: "When one ends, its text goes into the window you started it in, if that's still in front. Always saved to Recordings as well."; Toggle { checked: page.s.paste_long; onClicked: hub.set("paste_long", checked) } }
    SettingRow { title: "Say \"press enter\" to send"; detail: "At the end of a dictation, it presses Enter instead of typing the words."; Toggle { checked: page.s.press_enter; onClicked: hub.set("press_enter", checked) } }
    SettingRow { visible: engine.lastLabel !== ""; title: "Paste the last one again"; detail: engine.lastLabel + ", in any app. If the last dictation failed, Sotto tries it again first."; Toggle { checked: page.s.paste_key; onClicked: hub.set("paste_key", checked) } }
    SettingRow { title: "Sound"; detail: "When recording starts and stops. Choose one to hear it."; Dropdown { width: 200; model: hub.sounds; value: page.s.sound; onPicked: v => { hub.set("sound", v); hub.hear(v) } } }
    SettingRow { last: true; title: "Always show the pill"; detail: engine.hiddenUntil ? "Hidden until " + engine.hiddenUntil + ", except while you dictate." : "Off hides it until you start dictating. In a terminal with a connected coding agent it makes room for the mark there."; Toggle { checked: page.s.idle_pill && !engine.hiddenUntil; onClicked: hub.set("idle_pill", checked) } }

    Heading { text: "App" }
    SettingRow { title: "Appearance"; Segments { value: page.s.theme; options: [{ value: "system", label: "Match my system" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]; onPicked: v => hub.set("theme", v) } }
    SettingRow { title: "Start when I log in"; Toggle { checked: page.s.autostart; onClicked: hub.set("autostart", checked) } }

    Heading { text: "History" }
    SettingRow { title: "Save what I dictate"; detail: "Text only, stored on this computer."; Toggle { checked: page.s.history; onClicked: hub.set("history", checked) } }
    SettingRow { title: "Know my project's names"; detail: "In a terminal, file and function names come out the way the open project spells them. Names stay on this computer."; Toggle { checked: page.s.project_names; onClicked: hub.set("project_names", checked) } }
    SettingRow { title: "Know the names of common tools"; detail: "In terminals, editors and AI chats, \"cube control\" becomes kubectl and \"git hub\" becomes GitHub. In English."; Toggle { checked: page.s.tool_names; onClicked: hub.set("tool_names", checked) } }
    SettingRow { title: "Learn the words I use"; detail: "From finished dictations and your corrections in the history. Never from your keyboard."; Toggle { checked: page.s.learn; onClicked: hub.set("learn", checked) } }
    SettingRow {
        title: "Keep for"; detail: "Older dictations and recordings are deleted automatically."
        Dropdown { width: 200; model: [{ value: 0, label: "Forever" }, { value: 1, label: "1 day" }, { value: 7, label: "1 week" }, { value: 30, label: "30 days" }, { value: 90, label: "90 days" }, { value: 365, label: "1 year" }]; value: page.s.keep_days; onPicked: v => hub.set("keep_days", v) }
    }
    SettingRow { title: "Keep the sound of long recordings"; detail: "Off deletes each piece of audio once it's been turned into text. On uses about 115 MB an hour."; Toggle { checked: page.s.keep_audio; onClicked: hub.set("keep_audio", checked) } }
    SettingRow {
        title: "Delete history"; detail: "Removes every dictation. Long recordings and your word count stay."
        Btn { property bool sure: false; danger: true; text: sure ? "Really delete everything" : "Delete history"; onClicked: { if (sure) hub.clearHistory(); sure = !sure } }
    }
    SettingRow {
        last: true; title: "Forget what you've learned"; detail: "Keeps only the dictionary words you added yourself."
        Btn { property bool sure: false; danger: true; text: sure ? "Really forget" : "Forget"; onClicked: { if (sure) hub.forgetLearned(); sure = !sure } }
    }
    Heading { visible: hub.folder.path !== ""; text: "Your folder" }
    SettingRow {
        visible: hub.folder.path !== ""; last: true; title: hub.folder.path
        detail: hub.folder.trouble || "Your words, snippets, styles, settings, history and recordings, as files. Change them there if you like." + (hub.folder.old ? " Everything from before was copied, and " + hub.folder.old + " can go." : "")
        Row {
            spacing: 8
            Btn { visible: hub.folder.vanished; text: "Put back"; onClicked: hub.settleFolder(true) }
            Btn { visible: hub.folder.vanished; property bool sure: false; danger: true; text: sure ? "Really delete" : "Delete"; onClicked: { if (sure) hub.settleFolder(false); sure = !sure } }
            Btn { visible: !hub.folder.vanished; text: "Move"; onClicked: hub.moveFolder() }
            Btn { text: "Open"; onClicked: hub.openFolder() }
        }
    }
    SyncSection {}
    Text { Layout.topMargin: 26; text: "Sotto " + hub.version + ", free software under the GNU GPL"; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
}
