import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Sotto

Page {
    id: page
    readonly property var stats: hub.stats
    property Item edited: null  // the row being corrected
    function back() {
        if (edited) edited.leave(); else if (search.text) { search.clear(); hub.search("") } else return false
        return true
    }
    function find() { contentY = 0; search.forceActiveFocus(); search.selectAll() }
    onContentYChanged: if (contentY + height > contentHeight - 400) hub.moreHistory()
    GridLayout {
        id: top
        Layout.fillWidth: true; Layout.bottomMargin: 22; columnSpacing: 8; rowSpacing: 12
        columns: hello.implicitWidth + chips.implicitWidth + 16 > width ? 1 : 2  // the numbers go below when there's no room beside the name
        Text { id: hello; text: hub.greeting; font.family: Theme.serif; font.pixelSize: 36; color: Theme.ink; elide: Text.ElideRight; Layout.fillWidth: true }
        Row {
            id: chips
            spacing: 8
            Repeater {
                model: [
                    [page.stats.streak, page.stats.streak === 1 ? "day" : "day streak", page.stats.streak > 0],
                    [Number(page.stats.words).toLocaleString(Qt.locale(), "f", 0), "words", true],
                    [page.stats.wpm, "wpm", page.stats.wpm > 0]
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
        id: banner
        Layout.fillWidth: true; Layout.bottomMargin: 30; implicitHeight: Math.max(176, pitch.implicitHeight + 56); radius: 20; color: Theme.green; clip: true
        Column {
            id: pitch
            x: 32; anchors.verticalCenter: parent.verticalCenter; spacing: 10; width: wave.x + wave.width * (1 - wave.scale) - x - 24
            Text {
                width: parent.width; wrapMode: Text.Wrap; textFormat: Text.StyledText; lineHeight: 0.98
                text: "Hold <i>" + engine.hotkeyLabel + "</i> and say it"; font.family: Theme.serif; font.pixelSize: Math.min(38, banner.width * 0.0615); color: "#FDFCF0"
            }
            Text {
                width: parent.width; wrapMode: Text.Wrap; lineHeight: 1.35; font.family: Theme.sans; font.pixelSize: 15; color: "#C9DDD6"
                text: "Let go and clean text lands wherever your cursor is. Double-tap for hands-free, or add Space for a long recording."
            }
        }
        Bars {
            id: wave
            anchors { right: parent.right; rightMargin: 34; verticalCenter: parent.verticalCenter }
            scale: Math.min(2.1, banner.width / 330); transformOrigin: Item.Right; count: 11; maxHeight: 40; color: "#E6CFFB"
            bands: engine.state === "recording" ? engine.bands : [0.92, 0.6, 0.78, 0.36, 0.5, 0.16]
        }
    }
    Field {
        id: search
        Layout.fillWidth: true; Layout.bottomMargin: 8; icon: "search"; placeholderText: "Search what you've said"
        visible: hub.history.count > 0 || text !== ""; onTextEdited: hub.search(text)
        Component.onDestruction: hub.search("")
    }
    property bool bySession: false
    Segments {
        visible: hub.hasSessions; Layout.topMargin: 8; Layout.bottomMargin: 4
        value: page.bySession ? "sessions" : "all"; options: [{ value: "all", label: "Everything" }, { value: "sessions", label: "By project" }]
        onPicked: v => page.bySession = v === "sessions"
    }
    Text { visible: page.bySession; Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 6; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: "Closed a terminal, or did it crash? Copy what you said there and paste it into a new session." }
    Repeater {
        model: page.bySession ? hub.sessions : []
        RowBtn {
            id: session
            required property var modelData
            property bool shown: false
            onClicked: shown = !shown
            Accessible.name: modelData.name + ", " + modelData.when + ". " + (shown ? "Hide" : "Show") + " what you said"
            contentItem: ColumnLayout {
                spacing: 3
                RowLayout {
                    spacing: 12
                    Text { text: session.modelData.name; elide: Text.ElideRight; Layout.maximumWidth: session.width * 0.4; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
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
        visible: hub.history.count === 0; Layout.fillWidth: true; Layout.topMargin: 34; spacing: 6
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: search.text ? "Nothing found" : "Nothing here yet"; font.family: Theme.serif; font.pixelSize: 25; color: Theme.ink }
        Text { visible: !search.text; anchors.horizontalCenter: parent.horizontalCenter; text: hub.settings.history ? "Your dictations will show up here, on this computer only." : "History is off. You can turn it on in Settings."; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
    }
    Repeater {
        model: page.bySession ? null : hub.history
        ColumnLayout {
            id: entry
            required property var modelData
            property bool showRaw: false
            property bool editing: false
            function edit() { editing = true; page.edited = entry; words.forceActiveFocus(); words.cursorPosition = words.length }
            function leave() { editing = false; page.edited = null; words.text = Qt.binding(() => showRaw ? modelData.raw : modelData.text) }
            function save() { editing = false; page.edited = null; if (words.text.trim() && words.text !== modelData.text) hub.editEntry(modelData.id, words.text) }
            Component.onDestruction: if (page.edited === entry) page.edited = null
            Layout.fillWidth: true; spacing: 0
            Text {
                visible: entry.modelData.first; text: entry.modelData.day; Layout.topMargin: 20; Layout.bottomMargin: 8
                font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.faint
            }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(46, entry.modelData.failed ? failed.implicitHeight + 14 : words.implicitHeight + 28); radius: 12
                color: over.hovered ? Theme.hover : "transparent"
                HoverHandler { id: over }
                Text { x: 14; y: 15; text: entry.modelData.time; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                TextEdit {
                    id: words
                    x: 104; y: 13; width: parent.width - 104 - 148; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                    readOnly: !entry.editing; selectByMouse: true; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
                    text: entry.showRaw ? entry.modelData.raw : entry.modelData.text
                    font.family: Theme.sans; font.pixelSize: 15; font.italic: entry.showRaw; color: entry.showRaw ? Theme.soft : Theme.ink
                    Keys.onReturnPressed: e => { if (e.modifiers & Qt.ShiftModifier) e.accepted = false; else entry.save() }
                    Rectangle { visible: entry.editing; z: -1; anchors { fill: parent; margins: -8 } radius: 9; color: Theme.raised; border.color: Theme.ink }
                }
                RowLayout {
                    id: failed
                    visible: entry.modelData.failed !== ""; x: 104; y: 7; width: Math.min(implicitWidth, parent.width - x - 52); spacing: 14
                    Text { text: entry.modelData.failed + ". Your " + Math.max(1, Math.round(entry.modelData.speech_s)) + " seconds are saved"; Layout.fillWidth: true; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 15; color: Theme.bad }
                    Btn { enabled: !hub.retrying.includes(entry.modelData.id); text: enabled ? "Try again" : "Trying"; implicitHeight: 32; onClicked: hub.retryEntry(entry.modelData.id) }
                }
                Row {
                    id: actions
                    anchors { right: parent.right; rightMargin: 8; top: parent.top; topMargin: 7 } opacity: over.hovered || entry.editing || children.some(b => b.visualFocus) ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: Theme.ms(100) } }
                    IconBtn { visible: !entry.showRaw && !entry.modelData.failed; glyph: entry.editing ? "check" : "pen"; text: entry.editing ? "Save, and learn from it" : "Fix a word"; onClicked: entry.editing ? entry.save() : entry.edit() }
                    IconBtn { visible: !entry.editing && !entry.modelData.failed; glyph: "mic"; text: entry.showRaw ? "Show cleaned text" : "Show what was heard"; onClicked: entry.showRaw = !entry.showRaw }
                    IconBtn { visible: !entry.modelData.failed; glyph: "copy"; text: "Copy"; onClicked: hub.copy(words.text) }
                    IconBtn { glyph: "trash"; text: "Delete"; onClicked: hub.deleteEntry(entry.modelData.id) }
                }
            }
        }
    }
}
