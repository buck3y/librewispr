import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

Page {
    id: page
    objectName: "recordingsPage"
    readonly property int openId: Window.window ? Window.window.recording : 0  // kept by the window, so it survives changing pages
    function show(id) { forceActiveFocus(); Window.window.moment = null; Window.window.recording = id; contentY = 0; tab = "notes" }
    function back() {
        if (name.activeFocus && open && name.text !== open.name) { name.text = Qt.binding(() => page.open ? page.open.name : ""); forceActiveFocus() }
        else if (open) show(0)
        else return false
        return true
    }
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
        TextEdit {
            id: name
            Layout.fillWidth: true; Layout.topMargin: 18; text: page.open ? page.open.name : ""; font.family: Theme.serif; font.pixelSize: 40; color: Theme.ink; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
            Keys.onReturnPressed: page.forceActiveFocus()
            selectByMouse: true; selectionColor: Theme.accent; selectedTextColor: Theme.accentInk; Accessible.name: "Title"
            onActiveFocusChanged: {
                if (activeFocus) { text = text; return }  // while somebody types, the list may change behind it
                const mine = text
                text = Qt.binding(() => page.open ? page.open.name : "")
                if (page.open && mine !== page.open.name) hub.renameRecording(page.open.id, mine)
            }
            HoverHandler { cursorShape: Qt.IBeamCursor }
        }
        Text { visible: page.reading && text !== ""; text: names.all; textFormat: Text.PlainText; Layout.fillWidth: true; Layout.topMargin: 6; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 15; color: Theme.soft }
        GridLayout {
            Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 22; columnSpacing: 8; rowSpacing: 10
            columns: when.implicitWidth + doing.implicitWidth + 8 > width ? 1 : 2
            Text { textFormat: Text.PlainText; id: when; Layout.fillWidth: true; text: page.open ? page.open.when + ", " + (notes.active && notes.currentId === page.openId ? "recording now" : page.open.length) : ""; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
            Row {
                id: doing
                spacing: 8
                Btn { visible: page.open !== null && page.open.file !== ""; text: "Open file"; onClicked: hub.openFile(page.openId) }
                Btn { text: page.reading ? "Copy notes" : "Copy text"; onClicked: page.reading ? hub.copyNotes(page.open.written) : hub.copyRecording(page.openId) }
                Btn { text: "Export"; onClicked: hub.exportRecording(page.openId) }
                SureBtn { danger: true; what: "Delete"; ask: "Really delete"; about: page.openId; onConfirmed: { const id = page.openId; page.show(0); notes.delete(id) } }
            }
        }
        RowLayout {
            visible: page.open !== null && page.open.parts > 0; Layout.fillWidth: true; Layout.bottomMargin: 20; spacing: 12
            Segments { visible: page.open !== null && page.open.written !== ""; value: page.tab; options: [{ value: "notes", label: "Notes" }, { value: "text", label: "Transcript" }]; onPicked: v => page.tab = v }
            Btn {
                readonly property bool live: notes.active && notes.currentId === page.openId
                visible: notes.canWrite && !live && !page.busy; primary: page.open !== null && page.open.written === ""
                text: page.open && page.open.written ? "Write again" : "Write notes"; onClicked: notes.write(page.openId)
            }
            Btn {
                id: start
                visible: page.open !== null && !page.open.private && !page.busy && !(notes.active && notes.currentId === page.openId)
                primary: page.reading; text: "Start working on this"; onClicked: { hub.findAgents(); who.open() }
                Popup {
                    id: who
                    y: start.height + 8; width: 320; padding: 8; focus: true
                    background: Rectangle { radius: 16; color: Theme.raised; border.color: Theme.line }
                    contentItem: ColumnLayout {
                        spacing: 2
                        Text { Layout.leftMargin: 12; Layout.topMargin: 6; Layout.bottomMargin: 4; text: hub.agents.length ? "Give it to" : "No agent is running right now"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.soft }
                        Repeater {
                            model: [...hub.agents, { id: "", label: "Copy it for another agent", kind: "" }]
                            RowBtn {
                                id: one
                                required property var modelData
                                Layout.fillWidth: true; Layout.leftMargin: 0; Layout.rightMargin: 0; implicitHeight: 38; Accessible.name: modelData.label
                                onClicked: { who.close(); hub.handOver(page.openId, modelData.id) }
                                Row {
                                    x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 10
                                    Icon { anchors.verticalCenter: parent.verticalCenter; name: one.modelData.id ? "send" : "copy"; size: 15; color: Theme.soft }
                                    Text { text: one.modelData.label; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 15; color: Theme.ink }
                                }
                            }
                        }
                        Text {
                            Layout.fillWidth: true; Layout.margins: 12; Layout.topMargin: 6; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint
                            text: "It gets the notes and the full text. What an agent reads goes to the company behind it, unless its model runs at your place."
                        }
                    }
                }
            }
            Text { visible: page.busy; text: notes.active && notes.currentId === page.openId ? "Notes are being written as you go" : "Writing notes. This can take a few minutes"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
            Item { Layout.fillWidth: true }
            Text { visible: closed.visible; text: closed.checked ? "Private: LibreWispr gives this to no agent" : "Private"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
            Toggle { id: closed; visible: page.open !== null; Accessible.name: "Private: LibreWispr gives this to no agent"; checked: page.open !== null && !!page.open.private; onClicked: hub.setPrivate(page.openId, checked) }
        }
        SpeakerNames { id: names; note: page.openId; speakers: page.open ? (hub.recordings, hub.speakers(page.openId)) : []; Layout.fillWidth: true }
        NotesView {
            visible: page.reading; Layout.fillWidth: true; sheet: page.reading ? (hub.recordings, hub.sheet(page.openId)) : { summary: "", lists: [], topics: [] }
            wanted: page.moment && page.moment.source === "notes" ? hub.heading(page.openId, page.moment.n) : ""  // an answer that came from the notes opens them there
            onFound: topic => page.bring(topic, 0)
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
                Text { text: part.modelData.at; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint; Layout.alignment: Qt.AlignTop; Layout.topMargin: 7; Layout.preferredWidth: 58 }
                Rectangle {
                    visible: part.modelData.picture !== ""; Layout.fillWidth: true; implicitHeight: shot.height + 2; radius: 12; color: Theme.hover; border.color: Theme.line; clip: true
                    Image {
                        id: shot
                        x: 1; y: 1; width: parent.width - 2; height: status === Image.Ready ? width * implicitHeight / Math.max(1, implicitWidth) : 120
                        source: part.modelData.picture; sourceSize.width: 1200; asynchronous: true; cache: false; fillMode: Image.PreserveAspectFit
                    }
                }
                ColumnLayout {
                    visible: part.modelData.picture === ""; spacing: 2
                    AbstractButton {
                        id: speaks
                        visible: text !== ""; text: part.modelData.speaks; Layout.topMargin: 5; Accessible.name: "Rename " + text
                        focusPolicy: part.modelData.first ? Qt.TabFocus : Qt.NoFocus  // one stop for each person, not one for each paragraph
                        Keys.onReturnPressed: click()
                        onClicked: names.change(part.modelData.voice, speaks)
                        contentItem: Text { text: speaks.text; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; font.underline: speaks.hovered || speaks.visualFocus; color: Theme.ink }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                    }
                    Said {
                        size: 16; text: part.modelData.text; Layout.fillWidth: true
                        Rectangle { visible: part.here; z: -1; anchors { fill: parent; margins: -8 } radius: 9; color: Theme.accent; opacity: Theme.dark ? 0.22 : 0.45 }
                    }
                }
            }
        }
        Text { visible: page.open !== null && page.open.parts === 0; text: notes.waiting > 0 || notes.active ? "The text will appear here a few seconds after you say it." : "No speech was found in this recording."; font.family: Theme.sans; font.pixelSize: 15; color: Theme.soft }
    }

    // --- the list
    Rectangle {
        visible: page.open === null; Layout.fillWidth: true; Layout.bottomMargin: 24; implicitHeight: Math.max(112, panel.implicitHeight + 40); radius: 20; color: Theme.green
        GridLayout {
            id: panel
            anchors { left: parent.left; right: parent.right; margins: 32; verticalCenter: parent.verticalCenter } columnSpacing: 18; rowSpacing: 16
            columns: page.width < 760 ? 1 : 2  // in a narrow window, the buttons go below
            RowLayout {
                spacing: 18
                Bars { visible: notes.active; count: 9; maxHeight: 40; bands: notes.bands; live: !notes.paused; color: "#FFDB80" }
                ColumnLayout {
                    spacing: 4
                    Text { text: notes.active ? (notes.paused ? "Paused at " : "") + notes.elapsed : "Start a long recording"; font.family: Theme.serif; font.pixelSize: 34; color: "#FDFCF0" }
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.35; font.family: Theme.sans; font.pixelSize: 15; color: "#C9DDD6"
                        text: notes.trouble ? notes.trouble + ". Your audio is safe, and becomes text when it's back." : notes.active ? "You can close this window and keep working." : "Or press " + engine.hotkeyLabel + " + Space. Press it again to stop."
                    }
                }
            }
            Row {
                spacing: 10; layoutDirection: panel.columns === 1 ? Qt.RightToLeft : Qt.LeftToRight; Layout.alignment: Qt.AlignLeft
                Btn { visible: notes.active; text: notes.paused ? "Resume" : "Pause"; onClicked: notes.pause() }
                Btn { visible: !notes.active; text: "Take notes of a window"; enabled: hub.server.ok; onClicked: capture.choose() }
                Btn { visible: capture.running; text: "Change"; onClicked: capture.change() }
                Btn { primary: true; text: notes.active ? "Stop" : "Record"; enabled: notes.active || hub.server.ok; onClicked: notes.toggle() }
            }
        }
    }
    GridLayout {
        visible: page.open === null; Layout.fillWidth: true; Layout.bottomMargin: 8; columnSpacing: 14; rowSpacing: 10
        columns: kinds.implicitWidth + more.implicitWidth + 28 > width ? 1 : 2
        Segments { id: kinds; value: page.s.notes_kind; options: [{ value: "lecture", label: "Lecture" }, { value: "meeting", label: "Meeting" }, { value: "talk", label: "Voice memo" }]; onPicked: v => hub.set("notes_kind", v) }
        Row {
            id: more
            Layout.fillWidth: true; layoutDirection: parent.columns === 1 ? Qt.LeftToRight : Qt.RightToLeft; spacing: 8
            Btn { text: "Transcribe a file"; enabled: hub.server.ok; onClicked: { const id = hub.importRecording(); if (id) page.show(id) } }
            Btn { text: page.options ? "Hide options" : "Options"; onClicked: page.options = !page.options }
        }
    }
    Empty { visible: page.open === null && hub.recordings.length === 0; Layout.topMargin: 16; Layout.bottomMargin: 20; text: "Quiet so far. Press Record before the next lecture." }
    SettingRow {
        visible: page.open === null && notes.active && notes.canWatch && !capture.running; Layout.bottomMargin: 14; last: true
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
            id: apart
            readonly property var model: hub.speakerModels[0] ?? null
            readonly property var job: model && hub.jobs[model.id] || null
            readonly property bool busy: job !== null && !job.error
            visible: model !== null; title: "Tell speakers apart"
            detail: job && job.error ? job.error : busy ? job.stage + (job.stage === "Downloading" ? " " + Math.round(job.progress * 100) + "%" : "")
                : "Shows who said what when several people talk, on this computer." + (model && !model.installed ? " A download of " + model.mb + "\u00a0MB." : "")
            Toggle { visible: apart.model !== null && apart.model.installed; checked: page.s.notes_speakers; onClicked: hub.set("notes_speakers", checked) }
            Btn { visible: apart.model !== null && !apart.model.installed; text: apart.busy ? "Cancel" : "Download"; onClicked: apart.busy ? hub.cancelDownload(apart.model.id) : hub.downloadModel(apart.model.id) }
        }
        SettingRow {
            title: "Write to a folder while you talk"
            detail: page.s.notes_folder ? page.s.notes_folder : "Each recording becomes a Markdown file that fills up as people speak. Type in it too: your own lines stay."
            Row {
                spacing: 8
                Btn { visible: page.s.notes_folder !== ""; text: "Turn off"; onClicked: hub.set("notes_folder", "") }
                Btn { text: page.s.notes_folder ? "Change" : "Choose folder"; onClicked: hub.chooseNotesFolder() }
            }
        }
        SettingRow {
            visible: capture.canSee; title: "Offer to take notes when a call starts"; detail: "The pill asks once for each call. It never starts by itself."
            Toggle { checked: page.s.offer_calls; onClicked: hub.set("offer_calls", checked) }
        }
        SettingRow {
            title: "Transcribe what lands in a folder"
            detail: page.s.inbox ? page.s.inbox : "New voice memos and videos in it become text by themselves, for example the ones your phone syncs to this computer."
            Row {
                spacing: 8
                Btn { visible: page.s.inbox !== ""; text: "Turn off"; onClicked: hub.set("inbox", "") }
                Btn { text: page.s.inbox ? "Change" : "Choose folder"; onClicked: hub.chooseInbox() }
            }
        }
        SettingRow {
            title: "Show the time of day"; last: !hub.canHearComputer; detail: "2:05 PM instead of 0:47. For logs, incidents and minutes."
            Toggle { checked: page.s.notes_clock; onClicked: hub.set("notes_clock", checked) }
        }
        SettingRow {
            visible: hub.canHearComputer; title: "Also record what this computer plays"; detail: "For calls and videos. Tell the others that you're recording."; last: true
            Toggle { checked: hub.settings.computer_sound; enabled: !notes.active; onClicked: hub.set("computer_sound", checked) }
        }
    }
    Text { visible: page.open === null && notes.waiting > 0 && !notes.active; text: "Still transcribing. " + notes.waiting + (notes.waiting === 1 ? " piece" : " pieces") + " to go"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; Layout.bottomMargin: 12 }
    Repeater {
        model: page.open === null ? hub.recordings : []
        RowBtn {
            id: row
            required property var modelData
            onClicked: page.show(modelData.id)
            Accessible.name: modelData.name + ", " + modelData.when + ", " + modelData.length
            contentItem: ColumnLayout {
                spacing: 3
                RowLayout {
                    Text { textFormat: Text.PlainText; text: row.modelData.name; Layout.fillWidth: true; elide: Text.ElideRight; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                    Text { text: notes.active && notes.currentId === row.modelData.id ? "Recording" : row.modelData.length; font.family: Theme.sans; font.pixelSize: 13; color: Theme.dim(row.hovered) }
                }
                Text { textFormat: Text.PlainText; text: row.modelData.when; font.family: Theme.sans; font.pixelSize: 13; color: Theme.dim(row.hovered) }
                SaidShort { visible: text !== ""; size: 14; text: row.modelData.preview; Layout.fillWidth: true; maximumLineCount: 1 }
            }
        }
    }
}
