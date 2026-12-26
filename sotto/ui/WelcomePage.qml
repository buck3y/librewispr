import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

// The first run, in place of Home: one download, a box to try it in, and then the user's own words.
Page {
    id: page
    property bool words: false    // the second step
    title: words ? "Now your own words" : "Welcome to LibreWispr"
    subtitle: words ? "Names are easily misheard. Type yours and a few words you use often, then say them once. LibreWispr compares what it heard with what you typed, and puts it right from then on."
        : "Hold a key, talk, and let go. Your words land where your cursor is."
    onWordsChanged: contentY = 0
    // What was heard makes the page longer: keep the button in view, as far as the words to say stay there too.
    property bool follow: false
    onContentHeightChanged: if (follow) contentY = Math.max(0, Math.min(contentHeight - height, lesson.y + (lesson.item ? lesson.item.below : 0)))
    onMovementStarted: follow = false

    readonly property bool ready: hub.server.ok
    readonly property bool front: Window.active
    readonly property var download: hub.setup
    readonly property bool busy: download.busy
    readonly property real share: download.share
    property real since: 0        // when the download began, and how far along it was then
    property real before: 0
    onBusyChanged: { since = busy ? Date.now() : 0; before = share }
    readonly property string toGo: {
        const passed = (Date.now() - since) / 1000, done = share - before
        if (!since || passed < 4 || done <= 0) return ""
        const minutes = Math.ceil(passed * (1 - share) / done / 60)
        return minutes < 2 ? ", about a minute left" : ", about " + minutes + " minutes left"
    }

    property bool heard: false    // the microphone and key work
    property bool deaf: false     // they tried, and there was only silence
    property var result: null     // the first dictation that arrived
    // Before there's a model, the key only checks the microphone.
    Binding { target: engine; property: "rehearsing"; value: page.front && !page.ready; restoreMode: Binding.RestoreNone }
    Component.onCompleted: box.forceActiveFocus()
    Component.onDestruction: engine.rehearsing = false
    Connections {
        target: engine
        function onChanged() { if (engine.state === "recording" && page.front && !page.words) box.forceActiveFocus() }
        function onRehearsed(heard) { page.heard = heard; page.deaf = !heard }
        function onDelivered() { if (page.front) { page.result = hub.lastDictation(); said.done = 0; landing.restart() } }
    }
    Timer { id: landing; interval: 1500; onTriggered: said.draw() }  // or when the text lands in the box

    Rectangle {
        visible: hub.permission !== "" && (page.busy || page.ready); Layout.fillWidth: true; Layout.bottomMargin: 14; implicitHeight: ask.implicitHeight + 32; radius: 16; color: Theme.accent
        RowLayout {
            id: ask
            anchors { left: parent.left; right: parent.right; margins: 20; verticalCenter: parent.verticalCenter } spacing: 16
            Text { text: hub.permission; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.accentInk }
            Btn { visible: hub.canAsk; text: Qt.platform.os === "osx" ? "Open settings" : "Allow"; onClicked: hub.askPermission() }
        }
    }

    Timer { running: page.visible; interval: 3000; repeat: true; triggeredOnStart: true; onTriggered: hub.lookForRival() }
    Card {
        visible: hub.rivalProgram !== ""; Layout.bottomMargin: 14
        ColumnLayout {
            spacing: 5
            Text { text: "Quit " + hub.rivalProgram + " while you try this"; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
            Detail { text: "It's running, and two programs that listen to the same key get in each other's way. Your words could be typed twice. This message goes when it has ended." }
        }
    }

    Card {
        visible: !page.ready || page.busy || page.download.trouble !== "" || hub.server.clean === "none" && page.download.gb > 0; Layout.bottomMargin: 14
        RowLayout {
            spacing: 14
            ColumnLayout {
                spacing: 5
                Text {
                    font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink
                    text: !page.busy ? (page.ready ? "One more download, " : "One download first, ") + page.download.gb.toFixed(1) + " GB"
                        : !page.ready ? "Downloading" : "Ready to try. " + (hub.server.clean === "none" ? "The part that tidies up is still coming" : "A more accurate model is still coming")
                }
                Detail {
                    readonly property string early: page.download.first ? "You can start after the first " + page.download.first.toFixed(1) + " GB." : ""
                    color: page.download.trouble ? Theme.bad : Theme.soft
                    text: page.download.trouble || (page.busy ? Math.floor(page.share * 100) + "%" + page.toGo + (early && !page.ready ? ". " + early : "") : page.ready ? "It takes out the ums and applies your corrections, on this computer."
                        : (early ? early + " " : "") + "It runs on this computer, so nothing you say leaves it.")
                }
            }
            Btn {
                primary: !page.busy; text: page.busy ? "Stop" : page.download.trouble ? "Try again" : "Download"
                onClicked: { if (page.busy) hub.stopSetUp(); else hub.setUp(); box.forceActiveFocus() }
            }
        }
        Progress { visible: page.busy; value: page.share; Layout.fillWidth: true }
        RowLayout {
            visible: !page.busy && !page.ready; spacing: 12
            Text { text: "I speak"; font.family: Theme.sans; font.pixelSize: 15; color: Theme.ink }
            Dropdown { implicitWidth: 180; label: "The language I speak"; model: hub.languages; value: hub.spoken; onPicked: v => hub.speak(v) }
            Detail { Layout.bottomMargin: 0; font.pixelSize: 13; text: hub.spoken ? "" : "LibreWispr can't understand it on this computer yet. A server or an API key may know it." }
        }
        Text {
            visible: !page.busy && !page.ready; textFormat: Text.StyledText; linkColor: Theme.ink; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft
            text: "Have a server or an API key? <a href='models'>Choose something else</a>"
            onLinkActivated: hub.openPage("models")
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }
    }

    Rectangle {
        visible: !page.words; Layout.fillWidth: true; Layout.bottomMargin: 22; implicitHeight: inside.implicitHeight + 60; radius: 20; color: Theme.green
        ColumnLayout {
            id: inside
            anchors { left: parent.left; right: parent.right; margins: 32; verticalCenter: parent.verticalCenter } spacing: 18
            RowLayout {
                spacing: 12
                component Big: Text { font.family: Theme.serif; font.pixelSize: 34; color: "#FDFCF0" }
                Big { text: "Hold" }
                KeyCap { held: engine.state === "recording" }
                Big { text: "and talk"; Layout.fillWidth: true }
                Bars { visible: inside.width > 400; Layout.rightMargin: 6; count: 9; maxHeight: 30; bands: engine.bands; live: engine.live; color: "#FFDB80" }
            }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(108, box.implicitHeight); radius: 14; color: Theme.raised
                border.width: 2; border.color: box.activeFocus ? "#F2B93B" : "transparent"
                TextArea {
                    id: box
                    anchors.fill: parent; padding: 16; wrapMode: TextArea.Wrap; textFormat: TextArea.PlainText; background: null
                    font.family: Theme.sans; font.pixelSize: 17; color: Theme.ink; placeholderTextColor: Theme.soft
                    selectionColor: Theme.accent; selectedTextColor: Theme.accentInk; Accessible.name: "A place to try it"
                    onTextChanged: if (landing.running) { landing.stop(); said.draw() }
                    placeholderText: page.ready ? (hub.server.llm ? "Say: \"Um, let's meet on Tuesday, no wait, Wednesday at three.\"" : "Say: \"Um, this is me talking instead of typing.\"")
                        : page.heard ? (page.busy ? "I can hear you. Your words will land here after the download." : "I can hear you. Now press Download above.")
                        : page.deaf ? "I couldn't hear anything. Is this the right microphone?"
                        : page.busy ? "Try the key while you wait." : "Press Download first. Then your words will land here."
                }
            }
            ColumnLayout {
                visible: !!(page.result && page.result.raw); spacing: 8
                Heard {
                    id: said
                    visible: comparable; Layout.fillWidth: true; pen: 2; color: "#FDFCF0"; faded: "#A9C4BC"
                    heard: page.result ? page.result.raw : ""; wrote: page.result ? page.result.text : ""
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 14; color: "#C9DDD6"
                    text: parent.visible ? (said.comparable ? "" : "Heard: " + page.result.raw + "\n") + "Typed " + (page.result.latency_ms / 1000).toFixed(1) + " seconds after you let go." : ""
                }
            }
            GridLayout {
                columns: 2; columnSpacing: 14; rowSpacing: 5; Layout.fillWidth: true
                component Label: Text { font.family: Theme.sans; font.pixelSize: 13; color: "#C9DDD6" }
                Label { text: "Key"; visible: keys.visible }
                Label { text: "Microphone" }
                Dropdown { id: keys; visible: hub.hotkeys.some(k => k.label === engine.hotkeyLabel); Layout.preferredWidth: 144; model: hub.hotkeys; value: hub.settings.hotkey; onPicked: v => { hub.set("hotkey", v); box.forceActiveFocus() } }
                Dropdown { Layout.fillWidth: true; model: hub.mics; value: hub.settings.mic; onPicked: v => { hub.set("mic", v); page.deaf = false; box.forceActiveFocus() } }
            }
        }
    }

    Loader { id: lesson; active: page.words; visible: active; Layout.fillWidth: true; Layout.bottomMargin: 22; sourceComponent: SayWords { onAnswered: page.follow = true } }

    ColumnLayout {  // at the last step, which is this one for those who don't want to practise
        visible: page.ready && (page.words || page.result === null); Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 16
        component Choice: RowLayout {
            property alias label: title.text
            property alias detail: detail.text
            property alias on: toggle.checked
            Layout.fillWidth: true; spacing: 16
            ColumnLayout {
                spacing: 5
                Text { id: title; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink }
                Detail { id: detail; font.pixelSize: 13 }
            }
            Toggle { id: toggle; label: title.text; checked: true }
        }
        Choice { id: autostart; label: "Start LibreWispr when I log in"; detail: "So that the key still works after a restart" }
        Choice { id: news; label: "Tell me about new versions"; detail: "Once a day, LibreWispr asks GitHub which version is the newest. Nothing but that question is sent." }
    }
    RowLayout {
        visible: page.ready; spacing: 14
        Btn {
            readonly property var own: page.words ? lesson.item : null
            primary: page.words ? own !== null && own.said : page.result !== null
            text: !page.words ? (page.result ? "Next" : "Skip the practice") : !own || own.said ? "Start using LibreWispr" : own.typed ? "Add them without saying them" : "Skip this"
            onClicked: {
                if (!page.words && page.result) { page.words = true; return }
                if (page.words && own.typed) hub.teach.save()
                hub.set("updates", news.on ? "yes" : "no")
                hub.finishSetUp(autostart.on)
            }
        }
        Detail { visible: text !== ""; Layout.bottomMargin: 0; text: !page.words && page.result ? "That's it. It works the same in every app. One more minute, and it knows your name too." : "" }
    }
}
