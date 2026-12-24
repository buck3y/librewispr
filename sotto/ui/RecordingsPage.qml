import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import Sotto

Page {
    id: page
    readonly property int openId: Window.window ? Window.window.recording : 0  // kept by the window, so it survives changing pages
    function show(id) { Window.window.recording = id; contentY = 0 }
    readonly property var open: hub.recordings.find(r => r.id === openId) ?? null
    title: open ? "" : "Recordings"
    subtitle: open ? "" : "For lectures, meetings and long thoughts. Talk for hours; the text is saved as you go."

    // --- one recording
    ColumnLayout {
        visible: page.open !== null; Layout.fillWidth: true; spacing: 0
        Btn { text: "All recordings"; onClicked: page.show(0) }
        TextInput {
            id: name
            Layout.fillWidth: true; Layout.topMargin: 18; text: page.open ? page.open.name : ""; font.family: Theme.serif; font.pixelSize: 36; color: Theme.ink; clip: true
            selectByMouse: true; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk; Accessible.name: "Title"
            onEditingFinished: if (page.open && text !== page.open.name) hub.renameRecording(page.open.id, text)
            HoverHandler { cursorShape: Qt.IBeamCursor }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 22; spacing: 8
            Text { Layout.fillWidth: true; text: page.open ? page.open.when + ", " + (notes.active && notes.currentId === page.openId ? "recording now" : page.open.length) : ""; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
            Btn { text: "Copy text"; onClicked: hub.copyRecording(page.openId) }
            Btn { text: "Export"; onClicked: hub.exportRecording(page.openId) }
            Btn { property bool sure: false; danger: true; text: sure ? "Really delete" : "Delete"; onClicked: { if (sure) { const id = page.openId; page.show(0); notes.delete(id) } sure = !sure } }
        }
        Repeater {
            model: page.open ? (hub.recordings, hub.parts(page.openId)) : []
            RowLayout {
                id: part
                required property var modelData
                Layout.fillWidth: true; Layout.bottomMargin: 16; spacing: 18
                Text { text: part.modelData.at; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint; Layout.alignment: Qt.AlignTop; Layout.topMargin: 3; Layout.preferredWidth: 58 }
                TextEdit {
                    readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText; text: part.modelData.text; wrapMode: TextEdit.Wrap; Layout.fillWidth: true
                    font.family: Theme.sans; font.pixelSize: 16; color: Theme.ink; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
                }
            }
        }
        Text { visible: page.open !== null && page.open.parts === 0; text: notes.waiting > 0 || notes.active ? "The text will appear here a few seconds after you say it." : "No speech was found in this recording."; font.family: Theme.sans; font.pixelSize: 15; color: Theme.soft }
    }

    // --- the list
    Rectangle {
        visible: page.open === null; Layout.fillWidth: true; Layout.bottomMargin: 24; implicitHeight: 112; radius: 20; color: Theme.green
        RowLayout {
            anchors { fill: parent; leftMargin: 30; rightMargin: 26 } spacing: 14
            Rectangle {
                visible: notes.active; width: 12; height: 12; radius: 6; color: "#FF7A5C"
                SequentialAnimation on opacity { running: notes.active && !notes.paused; loops: Animation.Infinite; NumberAnimation { to: 0.3; duration: 800 } NumberAnimation { to: 1; duration: 800 } }
            }
            ColumnLayout {
                spacing: 4
                Text { text: notes.active ? (notes.paused ? "Paused at " : "") + notes.elapsed : "Start a long recording"; font.family: Theme.serif; font.pixelSize: 31; color: "#FDFCF0" }
                Text {
                    Layout.fillWidth: true; elide: Text.ElideRight; font.family: Theme.sans; font.pixelSize: 14; color: "#C9DDD6"
                    text: notes.trouble ? notes.trouble + ". Your audio is safe and will be transcribed when it's back" : notes.active ? "You can close this window and keep working" : "Or press " + engine.hotkeyLabel + " + Space anywhere. Same again to stop"
                }
            }
            Btn { visible: notes.active; text: notes.paused ? "Resume" : "Pause"; onClicked: notes.pause() }
            Btn { primary: true; text: notes.active ? "Stop" : "Record"; enabled: notes.active || hub.server.ok; onClicked: notes.toggle() }
        }
    }
    RowLayout {
        visible: page.open === null; Layout.fillWidth: true; Layout.bottomMargin: 18; spacing: 14
        Btn { text: "Transcribe a file"; enabled: hub.server.ok; onClicked: { const id = hub.importRecording(); if (id) page.show(id) } }
        Item { Layout.fillWidth: true }
        Text { visible: hub.canHearComputer; text: "Also record what this computer plays"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
        Toggle { visible: hub.canHearComputer; checked: hub.settings.computer_sound; enabled: !notes.active; onClicked: hub.set("computer_sound", checked) }
    }
    Text { visible: page.open === null && notes.waiting > 0 && !notes.active; text: "Still transcribing. " + notes.waiting + (notes.waiting === 1 ? " piece" : " pieces") + " to go"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; Layout.bottomMargin: 12 }
    Repeater {
        model: page.open === null ? hub.recordings : []
        Rectangle {
            id: row
            required property var modelData
            Layout.fillWidth: true; implicitHeight: col.implicitHeight + 28; radius: 14; color: over.hovered ? Theme.hover : "transparent"
            HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: page.show(row.modelData.id) }
            ColumnLayout {
                id: col
                anchors { left: parent.left; right: parent.right; margins: 14; verticalCenter: parent.verticalCenter } spacing: 3
                RowLayout {
                    Text { text: row.modelData.name; Layout.fillWidth: true; elide: Text.ElideRight; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                    Text { text: notes.active && notes.currentId === row.modelData.id ? "Recording" : row.modelData.length; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                }
                Text { text: row.modelData.when; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                Text { visible: text !== ""; text: row.modelData.preview; Layout.fillWidth: true; elide: Text.ElideRight; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
            }
        }
    }
}
