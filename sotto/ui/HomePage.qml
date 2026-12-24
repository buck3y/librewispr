import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    id: page
    RowLayout {
        Layout.fillWidth: true; Layout.bottomMargin: 22; spacing: 8
        Text { text: hub.greeting; font.family: Theme.serif; font.pixelSize: 36; color: Theme.ink; elide: Text.ElideRight; Layout.fillWidth: true }
        Repeater {
            model: [
                [hub.stats.streak, hub.stats.streak === 1 ? "day" : "day streak", hub.stats.streak > 0],
                [Number(hub.stats.words).toLocaleString(Qt.locale(), "f", 0), "words", true],
                [hub.stats.wpm, "wpm", hub.stats.wpm > 0]
            ]
            Rectangle {
                required property var modelData
                visible: modelData[2]
                implicitWidth: chip.implicitWidth + 26; implicitHeight: 34; radius: 17; color: Theme.raised; border.color: Theme.line
                Row {
                    id: chip
                    anchors.centerIn: parent; spacing: 5
                    Text { text: modelData[0]; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.Bold; color: Theme.ink }
                    Text { text: modelData[1]; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
                }
            }
        }
    }
    Rectangle {
        visible: hub.permission !== ""; Layout.fillWidth: true; Layout.bottomMargin: 16; implicitHeight: ask.implicitHeight + 32; radius: 16; color: Theme.lavender
        RowLayout {
            id: ask
            anchors { left: parent.left; right: parent.right; margins: 20; verticalCenter: parent.verticalCenter } spacing: 16
            Text { text: hub.permission; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.lavenderInk }
            Btn { visible: hub.canAsk; text: Qt.platform.os === "osx" ? "Open settings" : "Allow"; onClicked: hub.askPermission() }
        }
    }
    Rectangle {
        Layout.fillWidth: true; Layout.bottomMargin: 30; implicitHeight: 176; radius: 20; color: Theme.green; clip: true
        Column {
            x: 32; anchors.verticalCenter: parent.verticalCenter; spacing: 10; width: parent.width - 260
            Text {
                width: parent.width; wrapMode: Text.Wrap; textFormat: Text.StyledText; lineHeight: 0.98
                text: "Hold <i>" + engine.hotkeyLabel + "</i> and say it"; font.family: Theme.serif; font.pixelSize: 38; color: "#FDFCF0"
            }
            Text {
                width: parent.width; wrapMode: Text.Wrap; lineHeight: 1.35; font.family: Theme.sans; font.pixelSize: 15; color: "#C9DDD6"
                text: "Let go and clean text lands wherever your cursor is. Double-tap for hands-free, or add Space for a long recording."
            }
        }
        Bars {
            anchors { right: parent.right; rightMargin: 34; verticalCenter: parent.verticalCenter }
            scale: 2.1; transformOrigin: Item.Right; count: 11; maxHeight: 40; color: "#E6CFFB"
            bands: engine.state === "recording" ? engine.bands : [0.92, 0.6, 0.78, 0.36, 0.5, 0.16]
        }
    }
    Field {
        id: search
        objectName: "search"
        // Words filter the list. A question gets an answer above it, and leaves the list as it is.
        readonly property bool question: asking.isQuestion(text)
        Layout.fillWidth: true; Layout.bottomMargin: 8; icon: "search"; placeholderText: "Search, or ask: what did we decide about\u2026?"
        visible: hub.history.length > 0 || text !== "" || hub.recordings.length > 0
        onTextEdited: { hub.showAll(); hub.search(question ? "" : text); if (!question) asking.ask(""); if (/[?？؟]\s*$/.test(text)) wait.restart(); else wait.stop() }
        onAccepted: if (question) { wait.stop(); asking.ask(text) }
        Component.onDestruction: { hub.search(""); asking.ask("") }
        Timer { id: wait; interval: 700; onTriggered: asking.ask(search.text) }
    }
    Text {
        visible: search.question && asking.home.stage === ""; text: "Press Enter to ask. " + asking.searched; Layout.leftMargin: 4; Layout.bottomMargin: 8
        font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint
    }
    Answer { visible: v.stage !== ""; v: asking.home; Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 16 }
    // An answer's source opens the day it was said on.
    RowLayout {
        visible: hub.shownDay !== ""; Layout.fillWidth: true; Layout.topMargin: 6; spacing: 12
        Text { text: hub.shownDay; Layout.fillWidth: true; font.family: Theme.serif; font.pixelSize: 25; color: Theme.ink }
        Btn { text: "Show everything"; implicitHeight: 34; onClicked: hub.showAll() }
    }
    property bool bySession: false
    Segments {
        visible: hub.sessions.length > 0; Layout.topMargin: 8; Layout.bottomMargin: 4
        value: page.bySession ? "sessions" : "all"; options: [{ value: "all", label: "Everything" }, { value: "sessions", label: "By project" }]
        onPicked: v => page.bySession = v === "sessions"
    }
    Text { visible: page.bySession; Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 6; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: "Closed a terminal, or did it crash? Copy what you said there and paste it into a new session." }
    Repeater {
        model: page.bySession ? hub.sessions : []
        Rectangle {
            id: session
            required property var modelData
            property bool shown: false
            Layout.fillWidth: true; implicitHeight: inside.implicitHeight + 28; radius: 14; color: near.hovered ? Theme.hover : "transparent"
            HoverHandler { id: near }
            TapHandler { onTapped: session.shown = !session.shown }
            ColumnLayout {
                id: inside
                anchors { left: parent.left; right: parent.right; margins: 14; verticalCenter: parent.verticalCenter } spacing: 3
                RowLayout {
                    spacing: 12
                    Text { text: session.modelData.name; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                    Text { Layout.fillWidth: true; elide: Text.ElideRight; text: session.modelData.when + ", " + session.modelData.count + (session.modelData.count === 1 ? " dictation" : " dictations"); font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                    Btn { text: "Copy for a new session"; implicitHeight: 32; onClicked: hub.copySession(session.modelData.id) }
                }
                Text { visible: !session.shown; Layout.fillWidth: true; elide: Text.ElideRight; text: session.modelData.preview; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
                Repeater {
                    model: session.shown ? session.modelData.said : []
                    Text { required property var modelData; Layout.fillWidth: true; Layout.topMargin: 5; wrapMode: Text.Wrap; lineHeight: 1.3; textFormat: Text.PlainText; text: modelData.time + "   " + modelData.text; font.family: Theme.sans; font.pixelSize: 14; color: Theme.ink }
                }
            }
        }
    }
    Column {
        visible: hub.history.length === 0; Layout.fillWidth: true; Layout.topMargin: 34; spacing: 6
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Nothing here yet"; font.family: Theme.serif; font.pixelSize: 25; color: Theme.ink }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: hub.settings.history ? "Your dictations will show up here, on this computer only." : "History is off. You can turn it on in Settings."; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
    }
    Repeater {
        model: page.bySession ? [] : hub.history
        ColumnLayout {
            id: entry
            required property var modelData
            property bool showRaw: false
            property bool editing: false
            readonly property bool here: hub.shownEntry === modelData.id
            objectName: here ? "moment" : ""
            function come() { if (here) page.contentY = Math.max(0, Math.min(page.contentHeight - page.height, mapToItem(page.contentItem, 0, 0).y - 160)) }
            onYChanged: if (here) Qt.callLater(come)
            Component.onCompleted: if (here) Qt.callLater(come)
            function save() { editing = false; if (words.text.trim() && words.text !== modelData.text) hub.editEntry(modelData.id, words.text) }
            Layout.fillWidth: true; spacing: 0
            Text {
                visible: entry.modelData.first; text: entry.modelData.day; Layout.topMargin: 20; Layout.bottomMargin: 8
                font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.faint
            }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(46, words.implicitHeight + 28); radius: 12
                color: over.hovered ? Theme.hover : "transparent"
                Rectangle { visible: entry.here; anchors.fill: parent; radius: 12; color: Theme.lavender; opacity: Theme.dark ? 0.22 : 0.45 }
                HoverHandler { id: over }
                Text { x: 14; y: 15; text: entry.modelData.time; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                TextEdit {
                    id: words
                    x: 104; y: 13; width: parent.width - 104 - 148; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                    readOnly: !entry.editing; selectByMouse: true; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
                    text: entry.showRaw ? entry.modelData.raw : entry.modelData.text
                    font.family: Theme.sans; font.pixelSize: 15; font.italic: entry.showRaw; color: entry.showRaw ? Theme.soft : Theme.ink
                    Keys.onReturnPressed: e => { if (e.modifiers & Qt.ShiftModifier) e.accepted = false; else entry.save() }
                    Keys.onEscapePressed: { entry.editing = false; text = entry.modelData.text }
                    Rectangle { visible: entry.editing; z: -1; anchors { fill: parent; margins: -8 } radius: 9; color: Theme.raised; border.color: Theme.ink }
                }
                Row {
                    visible: entry.modelData.failed !== ""; x: 104; y: 7; spacing: 14
                    Text { text: entry.modelData.failed + ". Your " + Math.max(1, Math.round(entry.modelData.speech_s)) + " seconds are saved"; anchors.verticalCenter: parent.verticalCenter; font.family: Theme.sans; font.pixelSize: 15; color: Theme.bad }
                    Btn { text: "Try again"; implicitHeight: 32; onClicked: { hub.retryEntry(entry.modelData.id); text = "Trying" } }
                }
                Row {
                    anchors { right: parent.right; rightMargin: 8; top: parent.top; topMargin: 7 } opacity: over.hovered || entry.editing ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 100 } }
                    IconBtn { visible: !entry.showRaw && !entry.modelData.failed; glyph: entry.editing ? "check" : "pen"; text: entry.editing ? "Save, and learn from it" : "Fix a word"; onClicked: { if (entry.editing) entry.save(); else { entry.editing = true; words.forceActiveFocus(); words.cursorPosition = words.length } } }
                    IconBtn { visible: !entry.editing && !entry.modelData.failed; glyph: "mic"; text: entry.showRaw ? "Show cleaned text" : "Show what was heard"; onClicked: entry.showRaw = !entry.showRaw }
                    IconBtn { visible: !entry.modelData.failed; glyph: "copy"; text: "Copy"; onClicked: hub.copy(words.text) }
                    IconBtn { glyph: "trash"; text: "Delete"; onClicked: hub.deleteEntry(entry.modelData.id) }
                }
            }
        }
    }
}
