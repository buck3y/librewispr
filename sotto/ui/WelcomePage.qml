import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

// The first run, in place of Home: one download, and a box to try it in.
Page {
    id: page
    title: "Welcome to Sotto"
    subtitle: "Hold a key, talk, and let go. Your words land where your cursor is."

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
        function onChanged() { if (engine.state === "recording" && page.front) box.forceActiveFocus() }
        function onRehearsed(heard) { page.heard = heard; page.deaf = !heard }
        function onDelivered() { if (page.front) { page.result = hub.lastDictation(); said.done = 0; landing.restart() } }
    }
    Timer { id: landing; interval: 1500; onTriggered: said.draw() }  // or when the text lands in the box

    Rectangle {
        visible: hub.permission !== "" && (page.busy || page.ready); Layout.fillWidth: true; Layout.bottomMargin: 14; implicitHeight: ask.implicitHeight + 32; radius: 16; color: Theme.lavender
        RowLayout {
            id: ask
            anchors { left: parent.left; right: parent.right; margins: 20; verticalCenter: parent.verticalCenter } spacing: 16
            Text { text: hub.permission; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.lavenderInk }
            Btn { visible: hub.canAsk; text: Qt.platform.os === "osx" ? "Open settings" : "Allow"; onClicked: hub.askPermission() }
        }
    }

    Card {
        visible: !page.ready || page.busy || page.download.trouble !== "" || hub.server.clean === "none" && page.download.gb > 0; Layout.bottomMargin: 14
        RowLayout {
            spacing: 14
            ColumnLayout {
                spacing: 3
                Text {
                    font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink
                    text: !page.busy ? (page.ready ? "One more download, " : "One download first, ") + page.download.gb.toFixed(1) + " GB"
                        : page.ready ? "Ready to try. The part that tidies up is still coming" : "Downloading"
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; font.family: Theme.sans; font.pixelSize: 14; color: page.download.trouble ? Theme.bad : Theme.soft
                    text: page.download.trouble || (page.busy ? Math.floor(page.share * 100) + "%" + page.toGo : page.ready ? "It takes out the ums and applies your corrections, on this computer."
                        : "It runs on this computer, so nothing you say leaves it.")
                }
            }
            Btn {
                primary: !page.busy; text: page.busy ? "Stop" : page.download.trouble ? "Try again" : "Download"
                onClicked: { if (page.busy) hub.stopSetUp(); else hub.setUp(); box.forceActiveFocus() }
            }
        }
        Progress { visible: page.busy; value: page.share; Layout.fillWidth: true }
        Text {
            visible: !page.busy && !page.ready; textFormat: Text.StyledText; linkColor: Theme.ink; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft
            text: "Have a server or an API key? <a href='models'>Choose something else</a>"
            onLinkActivated: hub.openPage("cpu")
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }
    }

    Rectangle {
        id: stage
        readonly property bool held: engine.state === "recording"
        readonly property bool narrow: width < 560
        Layout.fillWidth: true; Layout.bottomMargin: 22; implicitHeight: inside.implicitHeight + 52; radius: 20; color: Theme.green
        ColumnLayout {
            id: inside
            anchors { left: parent.left; right: parent.right; margins: 26; verticalCenter: parent.verticalCenter } spacing: 18
            RowLayout {
                spacing: 12
                component Big: Text { font.family: Theme.serif; font.pixelSize: stage.narrow ? 29 : 34; color: "#FDFCF0" }
                Big { text: "Hold" }
                Rectangle {
                    implicitWidth: cap.implicitWidth + 30; implicitHeight: 42; radius: 11; color: "#08302B"
                    Rectangle {
                        width: parent.width; height: parent.height - 4; radius: 11; y: stage.held ? 4 : 0
                        color: stage.held ? "#E6CFFB" : "#FDFCF0"
                        Behavior on y { NumberAnimation { duration: Theme.ms(60) } }
                        Behavior on color { ColorAnimation { duration: Theme.ms(80) } }
                        Text { id: cap; anchors.centerIn: parent; text: engine.hotkeyLabel; font.family: Theme.sans; font.pixelSize: 16; font.weight: Font.DemiBold; color: "#1A1A1A" }
                    }
                }
                Big { text: "and talk"; Layout.fillWidth: true }
                Bars { visible: inside.width > 400; Layout.rightMargin: 6; count: 9; maxHeight: 30; bands: engine.bands; live: engine.live; color: "#E6CFFB" }
            }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(108, box.implicitHeight); radius: 14; color: Theme.raised
                border.width: 2; border.color: box.activeFocus ? "#C9A9EE" : "transparent"
                TextArea {
                    id: box
                    anchors.fill: parent; padding: 16; wrapMode: TextArea.Wrap; textFormat: TextArea.PlainText; background: null
                    font.family: Theme.sans; font.pixelSize: 17; color: Theme.ink; placeholderTextColor: Theme.soft
                    selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk; Accessible.name: "A place to try it"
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

    RowLayout {
        visible: page.ready; spacing: 14
        Btn { primary: page.result !== null; text: page.result ? "Start using Sotto" : "Skip the practice"; onClicked: hub.set("setup_done", true) }
        Text { visible: page.result !== null; Layout.fillWidth: true; wrapMode: Text.Wrap; text: "That's it. It works the same in every app."; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
    }
}
