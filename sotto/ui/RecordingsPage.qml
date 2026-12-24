import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import Sotto

Page {
    id: page
    objectName: "recordingsPage"
    readonly property int openId: Window.window ? Window.window.recording : 0  // kept by the window, so it survives changing pages
    function show(id) { Window.window.moment = null; Window.window.recording = id; contentY = 0; tab = "notes" }
    readonly property var moment: Window.window ? Window.window.moment : null  // where an answer came from
    onMomentChanged: if (moment) tab = moment.source === "notes" ? "notes" : "text"
    function bring(item, y) { contentY = Math.max(0, Math.min(contentHeight - height, item.mapToItem(contentItem, 0, y).y - 90)) }
    property string tab: "notes"
    property bool options: hub.recordings.length === 0
    readonly property bool reading: open !== null && open.written !== "" && tab === "notes"  // the written notes are showing, not the transcript
    readonly property bool busy: open !== null && notes.writing.includes(open.id)
    readonly property var s: hub.settings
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
            Btn { visible: page.open !== null && page.open.file !== ""; text: "Open file"; onClicked: hub.openFile(page.openId) }
            Btn { text: page.reading ? "Copy notes" : "Copy text"; onClicked: page.reading ? hub.copy(page.open.written) : hub.copyRecording(page.openId) }
            Btn { text: "Export"; onClicked: hub.exportRecording(page.openId) }
            Btn { property bool sure: false; danger: true; text: sure ? "Really delete" : "Delete"; onClicked: { if (sure) { const id = page.openId; page.show(0); notes.delete(id) } sure = !sure } }
        }
        RowLayout {
            visible: page.open !== null && page.open.parts > 0; Layout.fillWidth: true; Layout.bottomMargin: 20; spacing: 12
            Segments { visible: page.open !== null && page.open.written !== ""; value: page.tab; options: [{ value: "notes", label: "Notes" }, { value: "text", label: "Transcript" }]; onPicked: v => page.tab = v }
            Btn {
                readonly property bool live: notes.active && notes.currentId === page.openId
                visible: notes.canWrite && !live && !page.busy; primary: page.open !== null && page.open.written === ""
                text: page.open && page.open.written ? "Write again" : "Write notes"; onClicked: notes.write(page.openId)
            }
            Text { visible: page.busy; text: notes.active && notes.currentId === page.openId ? "Notes are being written as you go" : "Writing notes. This can take a few minutes"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
            Item { Layout.fillWidth: true }
        }
        TextEdit {
            id: written
            // An answer that came from the notes opens them at that heading.
            function find() { if (page.reading && page.moment && page.moment.source === "notes") { const at = getText(0, length).indexOf(hub.heading(page.openId, page.moment.n)); if (at >= 0) page.bring(written, positionToRectangle(at).y) } }
            onContentHeightChanged: Qt.callLater(find)
            Connections { target: page; function onMomentChanged() { Qt.callLater(written.find) } }
            visible: page.reading; readOnly: true; selectByMouse: true; textFormat: TextEdit.RichText; text: page.reading ? hub.laidOut(page.open.written, Theme.line) : ""; wrapMode: TextEdit.Wrap; Layout.fillWidth: true
            font.family: Theme.sans; font.pixelSize: 16; color: Theme.ink; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
        }
        Repeater {
            model: page.open && !page.reading ? (hub.recordings, hub.parts(page.openId)) : []
            RowLayout {
                id: part
                required property var modelData
                readonly property bool here: page.moment !== null && page.moment.source === (modelData.picture ? "slides" : "parts") && page.moment.n === modelData.n
                objectName: here ? "moment" : ""
                onYChanged: if (here) Qt.callLater(page.bring, part, 0)
                Component.onCompleted: if (here) Qt.callLater(page.bring, part, 0)
                Layout.fillWidth: true; Layout.bottomMargin: 16; spacing: 18
                Text { text: part.modelData.at; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint; Layout.alignment: Qt.AlignTop; Layout.topMargin: 3; Layout.preferredWidth: 58 }
                Rectangle {
                    visible: part.modelData.picture !== ""; Layout.fillWidth: true; implicitHeight: shot.height + 2; radius: 12; color: Theme.hover; border.color: Theme.line; clip: true
                    Image {
                        id: shot
                        x: 1; y: 1; width: parent.width - 2; height: status === Image.Ready ? width * implicitHeight / Math.max(1, implicitWidth) : 120
                        source: part.modelData.picture; sourceSize.width: 1200; asynchronous: true; cache: false; fillMode: Image.PreserveAspectFit
                    }
                }
                TextEdit {
                    visible: part.modelData.picture === ""
                    Rectangle { visible: part.here; z: -1; anchors { fill: parent; margins: -8 } radius: 9; color: Theme.lavender; opacity: Theme.dark ? 0.22 : 0.45 }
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
        visible: page.open === null; Layout.fillWidth: true; Layout.bottomMargin: 8; spacing: 14
        Segments { value: page.s.notes_kind; options: [{ value: "lecture", label: "Lecture" }, { value: "meeting", label: "Meeting" }, { value: "talk", label: "Voice memo" }]; onPicked: v => hub.set("notes_kind", v) }
        Item { Layout.fillWidth: true }
        Btn { text: page.options ? "Hide options" : "Options"; onClicked: page.options = !page.options }
        Btn { text: "Transcribe a file"; enabled: hub.server.ok; onClicked: { const id = hub.importRecording(); if (id) page.show(id) } }
    }
    SettingRow {
        visible: page.open === null && notes.active && notes.canWatch; Layout.bottomMargin: 14; last: true
        title: "Keep the slides"; detail: notes.watching ? "Watching only this window. Each new slide is kept with its text." : "Choose the window they're shown in. Nothing else on your screen is looked at."
        Dropdown {
            implicitWidth: 300; value: 0; model: [{ value: 0, label: "Off" }]
            Component.onCompleted: model = [{ value: 0, label: "Off" }].concat(notes.windows())
            popup.onAboutToShow: { const now = currentValue; model = [{ value: 0, label: "Off" }].concat(notes.windows()); value = now; sync() }
            onPicked: v => { value = v; notes.watchWindow(v) }
        }
    }
    ColumnLayout {
        visible: page.open === null && page.options; Layout.fillWidth: true; Layout.bottomMargin: 26; spacing: 0
        SettingRow {
            title: "Write notes from it"
            detail: notes.canWrite ? "Topics, key terms and what there is to do, ready soon after you stop." : "Topics, key terms and what there is to do. Needs a larger model, which you can add on the Models page."
            Toggle { visible: notes.canWrite; checked: page.s.notes_write; onClicked: hub.set("notes_write", checked) }
            Btn { visible: !notes.canWrite; text: "Add a model"; onClicked: hub.openPage("models") }
        }
        SettingRow {
            title: "Write to a folder while you talk"; last: !hub.canHearComputer
            detail: page.s.notes_folder ? page.s.notes_folder : "Each recording becomes a Markdown file that fills up as people speak. Type in it too: your own lines stay."
            Row {
                spacing: 8
                Btn { visible: page.s.notes_folder !== ""; text: "Turn off"; onClicked: hub.set("notes_folder", "") }
                Btn { text: page.s.notes_folder ? "Change" : "Choose folder"; onClicked: hub.chooseNotesFolder() }
            }
        }
        SettingRow {
            visible: hub.canHearComputer; title: "Also record what this computer plays"; detail: "For calls and videos. Tell the others that you're recording."; last: true
            Toggle { checked: hub.settings.computer_sound; enabled: !notes.active; onClicked: hub.set("computer_sound", checked) }
        }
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
