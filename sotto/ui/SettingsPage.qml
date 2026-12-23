import QtQuick
import QtQuick.Layouts
import Sotto

Page {
    id: page
    title: "Settings"
    readonly property var s: hub.settings
    readonly property var modelOptions: [{ value: "", label: "None" }].concat(hub.models.map(m => ({ value: m, label: m })))
    Component.onCompleted: hub.loadModels()

    component Heading: Text { font.family: Theme.serif; font.pixelSize: 25; color: Theme.ink; Layout.topMargin: 30; Layout.bottomMargin: 4 }

    Heading { text: "Dictation" }
    SettingRow { title: "Dictation key"; detail: "Hold to talk, or double-tap to go hands-free. It still works as a normal key in shortcuts."; Dropdown { model: hub.hotkeys; value: page.s.hotkey; onPicked: v => hub.set("hotkey", v) } }
    SettingRow { title: "Microphone"; Dropdown { model: hub.microphones(); value: page.s.mic; onPicked: v => hub.set("mic", v) } }
    SettingRow { title: "Clean up what I say"; detail: "Removes filler words, applies your corrections and formats lists."; Toggle { checked: page.s.cleanup; onClicked: hub.set("cleanup", checked) } }
    SettingRow { title: "Sounds"; detail: "A soft chime when recording starts and stops."; Toggle { checked: page.s.sounds; onClicked: hub.set("sounds", checked) } }
    SettingRow { last: true; title: "Always show the pill"; detail: "Off hides it until you start dictating."; Toggle { checked: page.s.idle_pill; onClicked: hub.set("idle_pill", checked) } }

    Heading { text: "Server" }
    SettingRow { title: "Address"; detail: "Any OpenAI-compatible server."; Field { width: 320; text: page.s.server_url; onEditingFinished: if (text !== page.s.server_url) hub.set("server_url", text.trim()) } }
    SettingRow { title: "API key"; detail: "Paste a key, $VARIABLE, or !command that prints it."; Field { width: 320; echoMode: TextInput.Password; placeholderText: page.s.has_key ? "Saved" : "None"; onEditingFinished: if (text) { hub.set("api_key", text); clear(); hub.loadModels() } } }
    SettingRow { title: "Speech model"; Dropdown { width: 320; model: page.modelOptions; value: page.s.stt_model; onPicked: v => hub.set("stt_model", v) } }
    SettingRow { title: "Clean-up model"; detail: "A small, fast model without reasoning works best."; Dropdown { width: 320; model: page.modelOptions; value: page.s.llm_model; onPicked: v => hub.set("llm_model", v) } }
    SettingRow { last: true; title: "Only when loaded"; detail: "On llama-swap, clean up only while this model is already running, so dictating never swaps out another one."; Dropdown { width: 320; model: page.modelOptions; value: page.s.llm_guard; onPicked: v => hub.set("llm_guard", v) } }

    Heading { text: "App" }
    SettingRow { title: "Dark appearance"; Toggle { checked: page.s.appearance === "dark"; onClicked: hub.set("appearance", checked ? "dark" : "light") } }
    SettingRow { title: "Start when I log in"; Toggle { checked: page.s.autostart; onClicked: hub.set("autostart", checked) } }
    SettingRow { title: "Keep history"; detail: "Text only, stored on this computer. Recordings are never saved."; Toggle { checked: page.s.history; onClicked: hub.set("history", checked) } }
    SettingRow {
        last: true; title: "Delete history"; detail: "Your word count and streak stay."
        Btn { property bool sure: false; danger: true; text: sure ? "Really delete everything" : "Delete history"; onClicked: { if (sure) hub.clearHistory(); sure = !sure } }
    }
}
