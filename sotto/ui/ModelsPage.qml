import QtQuick
import QtQuick.Layouts
import Sotto

Page {
    id: page
    readonly property var s: hub.settings
    readonly property bool welcome: !s.setup_done
    readonly property var clouds: hub.cleanupProviders.filter(p => p.key).map(p => p.url).concat(hub.speechProviders.filter(p => p.key).map(p => p.url))
    function kind(url) { return clouds.includes(url) ? "api" : "server" }
    property string speechTab: s.stt_source === "builtin" ? "local" : kind(s.stt_url)
    readonly property var installedCleaner: hub.cleanupModels.find(m => m.installed && m.id === s.llm_local) ?? hub.cleanupModels.find(m => m.installed) ?? null
    property string cleanTab: !s.cleanup ? "off" : s.llm_source === "builtin" || /:(11434|1234)\b/.test(s.llm_url) ? "local" : kind(s.llm_url)
    title: welcome ? "Welcome to Sotto" : "Models"
    subtitle: welcome ? "Two choices and you're talking. You can change both later." : "What listens to you, and what tidies up your words."
    Component.onCompleted: hub.lookAround()

    component Heading: ColumnLayout {
        property string text
        property string note
        spacing: 4; Layout.fillWidth: true; Layout.bottomMargin: 14
        Text { text: parent.text; font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink }
        Text { text: parent.note; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; wrapMode: Text.Wrap; lineHeight: 1.3; Layout.fillWidth: true }
    }
    component Body: Text { font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; wrapMode: Text.Wrap; lineHeight: 1.35; Layout.fillWidth: true }
    component Strong: Text { font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
    // A model that can be downloaded and used.
    component Offer: Card {
        id: card
        required property var modelData
        property bool chosen
        property bool best
        readonly property bool busy: hub.jobs[modelData.id] !== undefined && !hub.jobs[modelData.id].error
        signal use()
        border.width: chosen && modelData.installed ? 2 : 1; border.color: chosen && modelData.installed ? Theme.ink : Theme.line
        RowLayout {
            spacing: 14
            ColumnLayout {
                spacing: 3
                Strong { text: card.modelData.label }
                Body { text: card.modelData.detail + " " + (card.modelData.mb >= 1000 ? (card.modelData.mb / 1000).toFixed(1) + "\u00a0GB." : card.modelData.mb + "\u00a0MB.") }
            }
            Btn { visible: !card.modelData.installed; primary: card.best && !card.busy; text: card.busy ? "Cancel" : "Download"; onClicked: { if (card.busy) hub.cancelDownload(card.modelData.id); else { card.use(); hub.downloadModel(card.modelData.id) } } }
            Text { visible: card.modelData.installed && card.chosen; text: "In use"; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; color: Theme.good }
            Btn { visible: card.modelData.installed && !card.chosen; text: "Use"; onClicked: card.use() }
            IconBtn { visible: card.modelData.installed && !card.chosen; glyph: "trash"; text: "Delete from disk"; onClicked: hub.removeModel(card.modelData.id) }
        }
        Job { name: card.modelData.id }
    }
    component Job: ColumnLayout {
        property string name
        readonly property var job: hub.jobs[name] ?? null
        visible: job !== null; spacing: 8; Layout.fillWidth: true
        Progress { visible: parent.job && !parent.job.error; value: parent.job ? parent.job.progress : 0; Layout.fillWidth: true }
        Text {
            text: !parent.job ? "" : parent.job.error || (parent.job.stage + (parent.job.stage === "Downloading" ? " " + Math.round(parent.job.progress * 100) + "%" : ""))
            font.family: Theme.sans; font.pixelSize: 13; color: parent.job && parent.job.error ? Theme.bad : Theme.soft; wrapMode: Text.Wrap; Layout.fillWidth: true
        }
    }

    Heading { text: "1. Speech"; note: "Turns your voice into text." }
    Segments {
        Layout.bottomMargin: 14; value: page.speechTab
        options: [{ value: "local", label: "On this computer" }, { value: "server", label: "My own server" }, { value: "api", label: "API key" }]
        onPicked: v => { page.speechTab = v; if (v === "local") hub.set("stt_source", "builtin") }
    }
    ColumnLayout {
        visible: page.speechTab === "local"; Layout.fillWidth: true; spacing: 10
        Repeater {
            model: hub.localModels
            Offer {
                chosen: page.s.stt_source === "builtin" && page.s.stt_local === modelData.id; best: modelData.best
                onUse: hub.configure({ stt_local: modelData.id, stt_source: "builtin" })
            }
        }
        Body { text: "Runs on the processor, no graphics card needed. Your voice never leaves this computer."; Layout.leftMargin: 4 }
    }
    Card { visible: page.speechTab === "server"; Body { text: "Any server with an OpenAI-style /v1/audio/transcriptions address: llama-swap, LocalAI, speaches, vLLM and others." } ProviderForm { which: "stt"; providers: hub.speechProviders } }
    Card { visible: page.speechTab === "api"; Body { text: "Your recordings are sent to the service you choose." } ProviderForm { which: "stt"; cloud: true; providers: hub.speechProviders.filter(p => p.key) } }
    Text { visible: !hub.server.ok && page.speechTab !== "local"; text: hub.server.message; font.family: Theme.sans; font.pixelSize: 14; color: Theme.bad; Layout.topMargin: 10 }

    Heading { Layout.topMargin: 38; text: "2. Clean-up"; note: "A language model that drops the ums, applies your corrections and adds punctuation. Optional, but it's what makes dictation feel effortless." }
    Segments {
        Layout.bottomMargin: 14; value: page.cleanTab
        options: [{ value: "off", label: "Basic only" }, { value: "local", label: "On this computer" }, { value: "server", label: "My own server" }, { value: "api", label: "API key" }]
        onPicked: v => { page.cleanTab = v; hub.configure(v === "local" ? { cleanup: true, llm_source: "builtin" } : { cleanup: v !== "off" }); if (v === "local") hub.lookAround() }
    }
    Card { visible: page.cleanTab === "off"; Body { text: "Removes ums and repeated words with simple rules. It won't apply corrections like \"no wait, Thursday\" or format lists." } }
    ColumnLayout {
        id: localClean
        readonly property var ollama: hub.found.ollama ?? null
        readonly property var studio: hub.found.lmstudio ?? null
        visible: page.cleanTab === "local"; Layout.fillWidth: true; spacing: 10
        Repeater {
            model: hub.cleanupModels
            Offer {
                chosen: page.s.llm_source === "builtin" && (page.installedCleaner ? page.installedCleaner.id : page.s.llm_local) === modelData.id; best: modelData.id === "text-edit-2b"
                onUse: hub.configure({ cleanup: true, llm_source: "builtin", llm_local: modelData.id })
            }
        }
        Body { visible: hub.cleanupModels.length > 0; Layout.leftMargin: 4; Layout.bottomMargin: 8; text: "Trained by OpenWhispr just for tidying dictation, and quick even without a graphics card. To edit by voice as well, use a larger model from one of these apps, your server or an API key." }
        Card {
            RowLayout {
                spacing: 14
                ColumnLayout {
                    spacing: 3
                    Strong { text: "Ollama" }
                    Body {
                        text: !localClean.ollama ? "Free, and runs models in the background. Install it, open it, then come back here."
                            : localClean.ollama.includes(hub.recommended) ? "Running, with " + hub.recommended + " ready."
                            : "Running. " + hub.recommended + " is a good fit for clean-up (about 3.4 GB)."
                    }
                }
                Btn { visible: !localClean.ollama; primary: true; text: "Get Ollama"; onClicked: Qt.openUrlExternally("https://ollama.com/download") }
                Btn { visible: !localClean.ollama; text: "Check again"; onClicked: hub.lookAround() }
                Btn { visible: localClean.ollama !== null && !localClean.ollama.includes(hub.recommended) && !(hub.jobs[hub.recommended] && !hub.jobs[hub.recommended].error); primary: true; text: "Download"; onClicked: hub.pullOllama(hub.recommended) }
                Btn {
                    visible: localClean.ollama !== null && localClean.ollama.includes(hub.recommended) && (page.s.llm_model !== hub.recommended || page.s.llm_source !== "server"); primary: true; text: "Use"
                    onClicked: hub.configure({ cleanup: true, llm_source: "server", llm_url: "http://localhost:11434/v1", llm_key: "", llm_model: hub.recommended, llm_guard: "" })
                }
            }
            Job { name: hub.recommended }
            ModelField {
                visible: localClean.ollama !== null && localClean.ollama.length > 0; Layout.fillWidth: true; options: localClean.ollama ?? []; placeholderText: "Or choose another model you have"
                value: page.s.llm_url.includes(":11434") ? page.s.llm_model : ""
                onPicked: v => hub.configure({ cleanup: true, llm_source: "server", llm_url: "http://localhost:11434/v1", llm_key: "", llm_model: v, llm_guard: "" })
            }
        }
        Card {
            Strong { text: "LM Studio" }
            Body { text: localClean.studio ? "Running. Choose a model below." : "Not running. In LM Studio, open Developer and start the server, then check again." }
            ModelField {
                visible: localClean.studio !== null; Layout.fillWidth: true; options: localClean.studio ?? []; placeholderText: "Choose a model"
                value: page.s.llm_url.includes(":1234") ? page.s.llm_model : ""
                onPicked: v => hub.configure({ cleanup: true, llm_source: "server", llm_url: "http://localhost:1234/v1", llm_key: "", llm_model: v, llm_guard: "" })
            }
        }
    }
    Card { visible: page.cleanTab === "server"; Body { text: "Any server with an OpenAI-style /v1/chat/completions address: llama.cpp, llama-swap, vLLM and others." } ProviderForm { which: "llm"; providers: hub.cleanupProviders } }
    Card { visible: page.cleanTab === "api"; Body { text: "The text of what you say is sent to the service you choose. Your voice isn't." } ProviderForm { which: "llm"; cloud: true; providers: hub.cleanupProviders.filter(p => p.key) } }
    Card {
        visible: page.cleanTab !== "off" && page.s.cleanup && (page.s.llm_source === "builtin" ? page.installedCleaner !== null : page.s.llm_model !== "" && page.s.llm_url !== ""); Layout.topMargin: 10
        RowLayout {
            Strong { text: "Try it"; Layout.fillWidth: true }
            Btn { text: hub.trial.busy ? "Cleaning up" : "Run a test"; enabled: !hub.trial.busy; onClicked: hub.tryCleanup() }
        }
        Body { visible: hub.trial.said !== undefined; text: "Heard: " + (hub.trial.said ?? "") }
        Text {
            visible: hub.trial.got !== undefined; wrapMode: Text.Wrap; Layout.fillWidth: true; font.family: Theme.sans; font.pixelSize: 15; color: hub.trial.got ? Theme.ink : Theme.bad
            text: hub.trial.got ? "Typed: " + hub.trial.got + "  (" + (hub.trial.ms / 1000).toFixed(1) + " s)" : "No usable answer. Check the address, key and model, or try a different model."
        }
    }
    Heading {
        visible: !page.welcome && hub.notesModels.length > 0; Layout.topMargin: 38; text: "3. Notes"
        note: page.s.llm_source === "server" && notes.canWrite ? "Your clean-up model writes the notes for long recordings too. With this one, they can also be written while it's away." : "Writes up long recordings and edits by voice, on this computer. Optional."
    }
    Repeater { model: page.welcome ? [] : hub.notesModels; Offer { chosen: true; best: false } }
    RowLayout {
        visible: page.welcome; Layout.topMargin: 34; spacing: 14
        Btn { primary: true; text: "Start dictating"; enabled: hub.server.ok; onClicked: { hub.set("setup_done", true); hub.openPage("home") } }
        Body { text: hub.server.ok ? "" : "Set up speech first. " + hub.server.message + "." }
    }
    Text {
        Layout.topMargin: 26; textFormat: Text.StyledText; linkColor: Theme.ink; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft
        text: "Need a hand? Read the <a href='https://github.com/buck3y/sotto/blob/main/docs/models.md'>setup guide</a>."
        onLinkActivated: l => Qt.openUrlExternally(l)
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
}
