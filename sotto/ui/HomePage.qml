import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

Page {
    id: page
    readonly property int words: hub.wordsSaid
    property Item edited: null  // the row being corrected
    component Strong: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
    function back() {
        if (edited) edited.leave(); else if (search.text) { search.clear(); hub.search(""); asking.ask("") } else if (hub.shownDay) hub.showAll(); else return false
        return true
    }
    function find() { contentY = 0; search.forceActiveFocus(); search.selectAll(); return true }
    onContentYChanged: if (contentY + height > contentHeight - 400) hub.moreHistory()
    GridLayout {
        Layout.fillWidth: true; Layout.bottomMargin: 22; columnSpacing: 16; rowSpacing: 4
        columns: page.Window.width < 900 || hello.implicitWidth + count.implicitWidth + 16 > width ? 1 : 2
        Text { textFormat: Text.PlainText; id: hello; text: hub.greeting; font.family: Theme.serif; font.pixelSize: 40; color: Theme.ink; elide: Text.ElideRight; Layout.fillWidth: true; Layout.alignment: Qt.AlignBaseline }
        Text {
            id: count
            visible: page.words > 0; Layout.alignment: Qt.AlignBaseline; font.family: Theme.sans; font.pixelSize: 15; color: Theme.soft
            text: page.words.toLocaleString(Qt.locale(), "f", 0) + (page.words === 1 ? " word" : " words") + " said, not typed"
        }
    }
    Rectangle {
        visible: hub.permission !== ""; Layout.fillWidth: true; Layout.bottomMargin: 16; implicitHeight: ask.implicitHeight + 32; radius: 16; color: Theme.accent
        RowLayout {
            id: ask
            anchors { left: parent.left; right: parent.right; margins: 20; verticalCenter: parent.verticalCenter } spacing: 16
            Text { text: hub.permission; Layout.fillWidth: true; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.accentInk }
            Btn { visible: hub.canAsk; text: Qt.platform.os === "osx" ? "Open settings" : "Allow"; onClicked: hub.askPermission() }
        }
    }
    Rectangle {
        id: banner
        readonly property bool known: page.words >= 500  // someone who has said this much knows how it works
        property color key: engine.state === "recording" ? "#FFDB80" : "#FDFCF0"
        Behavior on key { ColorAnimation { duration: Theme.ms(80) } }
        Layout.fillWidth: true; Layout.bottomMargin: 24; implicitHeight: Math.max(known ? 112 : 176, pitch.implicitHeight + (known ? 34 : 56)); radius: 20; color: Theme.green; clip: true
        Column {
            id: pitch
            x: 32; anchors.verticalCenter: parent.verticalCenter; spacing: banner.known ? 6 : 10; width: wave.x + wave.width * (1 - wave.scale) - x - 24
            Text {
                width: parent.width; wrapMode: Text.Wrap; textFormat: Text.StyledText; lineHeight: 0.98
                text: "Hold <i><font color=\"" + banner.key + "\">" + engine.hotkeyLabel + "</font></i> and say it"; font.family: Theme.serif; font.pixelSize: Math.min(34, banner.width * 0.0615); color: "#FDFCF0"
            }
            Text {
                width: parent.width; wrapMode: Text.Wrap; lineHeight: 1.35; font.family: Theme.sans; font.pixelSize: 15; color: "#C9DDD6"
                text: (banner.known ? "" : "Let go, and clean text lands wherever your cursor is. ") + "Double-tap for hands-free. Add Space for a long recording" + (engine.fixLabel ? ", " + hub.settings.fix_key.toUpperCase() + " to fix a word." : ".")
            }
        }
        Bars {
            id: wave
            anchors { right: parent.right; rightMargin: 32; verticalCenter: parent.verticalCenter }
            scale: Math.min(banner.known ? 1.6 : 2.1, banner.width / 330); transformOrigin: Item.Right; count: 11; maxHeight: 40; color: "#FFDB80"
            bands: engine.state === "recording" ? engine.bands : [0.92, 0.6, 0.78, 0.36, 0.5, 0.16]
        }
    }
    Card {
        visible: hub.updates.question && hub.permission === ""; Layout.bottomMargin: 24
        ColumnLayout {
            spacing: 5
            Strong { text: "Should LibreWispr look for a new version once a day?" }
            Detail { text: "It asks GitHub, where LibreWispr is published, which version is the newest. GitHub sees your internet address, as every website does, and nothing about you or what you say. Nothing is installed without your click." }
        }
        RowLayout {
            Layout.topMargin: 4; spacing: 10
            Btn { text: "Yes, once a day"; primary: true; onClicked: hub.set("updates", "yes") }
            Btn { text: "No"; onClicked: { hub.set("updates", "no"); hub.toast("You can turn this on in Settings") } }
        }
    }
    Card {
        id: update
        readonly property var news: hub.updates.news
        readonly property string step: hub.updates.step
        visible: news.version !== undefined || step !== ""; Layout.bottomMargin: 24
        ColumnLayout {
            spacing: 5
            Strong { text: hub.updates.title }
            Detail { text: hub.updates.detail }
        }
        ColumnLayout {
            visible: update.step === "" && repeats.count > 0; spacing: 7
            Repeater {
                id: repeats
                model: update.news.news ?? []
                RowLayout {
                    required property string modelData
                    Layout.fillWidth: true; spacing: 11
                    Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 7; implicitWidth: 6; implicitHeight: 6; radius: 3; color: Qt.darker(Theme.accent, Theme.dark ? 1 : 1.25) }
                    Text { text: parent.modelData; textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 15; color: Theme.ink }
                }
            }
        }
        Detail { visible: update.step === "" && text !== ""; font.pixelSize: 13; text: hub.updates.note }
        Progress { visible: update.step === "loading"; value: hub.updates.share; Layout.fillWidth: true; Layout.topMargin: 2 }
        Rectangle {
            visible: update.step === "hand"; Layout.fillWidth: true; implicitHeight: line.implicitHeight + 24; radius: 10; color: Theme.dark ? Theme.well : Theme.base; border.color: Theme.line
            TextEdit { id: line; anchors { left: parent.left; right: parent.right; margins: 14; verticalCenter: parent.verticalCenter } text: hub.updates.why; textFormat: TextEdit.PlainText; readOnly: true; selectByMouse: true; wrapMode: TextEdit.WrapAnywhere; font.family: "monospace"; font.pixelSize: 13; color: Theme.ink; selectionColor: Theme.accent; selectedTextColor: Theme.accentInk; Accessible.name: "The line for the terminal" }
        }
        RowLayout {
            visible: update.step !== "installing"; Layout.topMargin: 4; spacing: 10
            Btn { visible: update.step === "" && hub.updates.can; text: "Update now"; primary: true; onClicked: hub.updates.install() }
            Btn { visible: update.step === "hand"; text: "Copy"; primary: true; onClicked: hub.copy(hub.updates.why) }
            Btn { visible: update.step === "failed" || update.step === "" && !hub.updates.can; text: "Open the download page"; primary: true; onClicked: hub.updates.open() }
            Btn { visible: update.step === "failed" && hub.updates.can; text: "Try again"; onClicked: hub.updates.install() }
            Btn { visible: update.step === "loading" || update.step === "waiting"; text: "Stop"; onClicked: hub.updates.stop() }
            Btn { visible: ["", "failed", "hand"].includes(update.step); text: "Not now"; onClicked: hub.updates.putAway() }
            Btn { visible: update.step === "done"; text: "Close"; onClicked: hub.updates.putAway() }
        }
    }
    Rectangle {
        visible: hub.lastNight.title !== undefined; Layout.fillWidth: true; Layout.bottomMargin: 24; implicitHeight: learned.implicitHeight + 40; radius: 20; color: Theme.raised; border.color: Theme.line
        ColumnLayout {
            id: learned
            anchors { left: parent.left; right: parent.right; margins: 24; verticalCenter: parent.verticalCenter } spacing: 4
            Text { textFormat: Text.PlainText; text: hub.lastNight.title || ""; font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink }
            Detail { Layout.fillWidth: true; Layout.bottomMargin: 8; text: hub.lastNight.detail || "" }
            HabitList { habits: hub.lastNight.rows || [] }
            Text { textFormat: Text.PlainText; visible: text !== ""; Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap; lineHeight: 1.3; text: hub.lastNight.shown || ""; font.family: Theme.sans; font.pixelSize: 15; color: Theme.ink }
            RowLayout {
                Layout.topMargin: 8; spacing: 10
                Btn { text: "Good"; primary: true; onClicked: hub.nightRead() }
                SureBtn { what: "Undo all"; ask: "Really undo all of it"; onConfirmed: hub.undoNight() }
            }
        }
    }
    property bool bySession: false
    onBySessionChanged: hub.bySession(bySession)
    Component.onDestruction: hub.bySession(false)
    RowLayout {
        visible: hub.history.count > 0 || search.text !== "" || hub.recordings.length > 0; Layout.fillWidth: true; Layout.bottomMargin: 8; spacing: 12
        Field {
            id: search
            objectName: "search"
            // Words filter the list. A question gets an answer above it, and leaves the list as it is.
            readonly property bool question: asking.isQuestion(text)
            Layout.fillWidth: true; icon: "search"; placeholderText: "Search, or ask what you've said"
            onTextEdited: { hub.showAll(); hub.search(question ? "" : text); if (!question) asking.ask(""); if (/[?\uff1f\u061f]\s*$/.test(text)) wait.restart(); else wait.stop() }
            onAccepted: if (question) { wait.stop(); asking.ask(text) }
            Component.onDestruction: { hub.search(""); asking.ask("") }
            Timer { id: wait; interval: 700; onTriggered: asking.ask(search.text) }
        }
        Segments {
            visible: hub.hasSessions
            value: page.bySession ? "sessions" : "all"; options: [{ value: "all", label: "Everything" }, { value: "sessions", label: "By project" }]
            onPicked: v => page.bySession = v === "sessions"
        }
    }
    Text {
        visible: search.question && asking.home.stage === ""; text: "Press Enter to ask. " + asking.searched; Layout.leftMargin: 4; Layout.topMargin: 2; Layout.bottomMargin: 8
        font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint
    }
    Answer { visible: v.stage !== ""; v: asking.home; Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 16 }
    RowBtn {
        id: recorded
        objectName: "recorded"
        property bool shown: false
        readonly property bool open: shown || hub.history.count === 0
        visible: !search.question && !page.bySession && hub.recordingsFound > 0; onClicked: shown = !shown
        Accessible.name: "In recordings: " + hub.recordingsFound + ". " + (open ? "Hide" : "Show") + " them"
        contentItem: ColumnLayout {
            spacing: 2
            RowLayout {
                spacing: 12
                Text { text: "In recordings: " + hub.recordingsFound; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                Text { visible: hub.history.count > 0; text: recorded.open ? "Hide" : "Show"; Layout.fillWidth: true; font.family: Theme.sans; font.pixelSize: 13; font.underline: recorded.hovered; color: Theme.dim(recorded.hovered) }
            }
            Repeater {
                model: recorded.open ? hub.inRecordings : []
                RowBtn {
                    id: hit
                    required property var modelData
                    Layout.fillWidth: true; onClicked: hub.showMoment(modelData.source, modelData.note, modelData.n)
                    Accessible.name: modelData.title + ", " + modelData.when + ". Open it there"
                    contentItem: ColumnLayout {
                        spacing: 3
                        RowLayout {
                            spacing: 12
                            Text { textFormat: Text.PlainText; text: hit.modelData.title; elide: Text.ElideRight; Layout.maximumWidth: hit.width * 0.5; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.Medium; color: Theme.ink }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: hit.modelData.when + (hit.modelData.times > 1 ? ", " + hit.modelData.times + " times" : "") + (hit.modelData.private ? ", private" : ""); font.family: Theme.sans; font.pixelSize: 13; color: Theme.dim(hit.hovered) }
                        }
                        SaidShort { Layout.fillWidth: true; maximumLineCount: 2; text: hit.modelData.text }
                    }
                }
            }
            Text { visible: recorded.open && hub.recordingsFound > hub.inRecordings.length; text: "These are the newest " + hub.inRecordings.length + "."; font.family: Theme.sans; font.pixelSize: 13; color: Theme.soft }
        }
    }
    RowLayout {  // an answer's source opens the day it was said on
        visible: hub.shownDay !== ""; Layout.fillWidth: true; Layout.topMargin: 6; spacing: 12
        Text { text: "What you said that day"; Layout.fillWidth: true; font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink }
        Btn { text: "Show everything"; onClicked: hub.showAll() }
    }
    Text { visible: page.bySession; Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 6; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft; text: "Closed a terminal, or did it crash? Copy what you said there and paste it into a new session." }
    Repeater {
        model: page.bySession ? hub.sessions : null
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
                    Text { textFormat: Text.PlainText; text: session.modelData.name; elide: Text.ElideRight; Layout.maximumWidth: session.width * 0.4; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: session.modelData.when + ", " + session.modelData.count + (session.modelData.count === 1 ? " dictation" : " dictations"); font.family: Theme.sans; font.pixelSize: 13; color: Theme.dim(session.hovered) }
                    Btn { text: "Copy for a new session"; implicitHeight: 32; onClicked: hub.copySession(session.modelData.id) }
                }
                SaidShort { visible: !session.shown; Layout.fillWidth: true; maximumLineCount: 1; text: session.modelData.preview }
                Repeater {
                    model: session.shown ? session.modelData.said : []
                    RowLayout {
                        required property var modelData
                        Layout.topMargin: 5; spacing: 0
                        Text { Layout.alignment: Qt.AlignTop; Layout.topMargin: 5; Layout.preferredWidth: 76; text: parent.modelData.time; font.family: Theme.sans; font.pixelSize: 13; color: Theme.dim(session.hovered) }
                        Said { Layout.fillWidth: true; text: parent.modelData.text }
                    }
                }
            }
        }
    }
    Empty {
        visible: page.bySession ? hub.sessions.count === 0 : hub.history.count === 0 && !recorded.visible
        text: search.text.trim() ? "You haven't said '" + search.text.trim() + "' yet." : "Nothing here yet"
        detail: search.text.trim() ? "" : hub.settings.history ? "Your dictations will show up here" + (devices.state.history ? "." : ", on this computer only.") : "History is off. You can turn it on in Settings."
    }
    // New entries come in at the top. If somebody is reading further down, what they read stays where it is.
    property Item held: null
    property real heldAt: 0
    function hold() {
        held = null
        for (let i = 0; i < entries.count; i++) {
            const e = entries.itemAt(i), top = e ? e.mapToItem(contentItem, 0, 0).y - contentY : 0
            if (!e || top + e.height <= 0) continue
            if (i > 0) { heldAt = top; held = e; letGo.restart() }
            return
        }
    }
    Timer { id: letGo; interval: 300; onTriggered: page.held = null }
    Connections { target: page.held; function onYChanged() { page.contentY = page.held.mapToItem(page.contentItem, 0, 0).y - page.heldAt } }
    Connections { target: hub.history; function onRowsAboutToBeInserted(_, first) { if (first < entries.count) page.hold() } }
    Repeater {
        id: entries
        model: page.bySession ? null : hub.history
        ColumnLayout {
            id: entry
            required property var modelData
            property bool showRaw: false
            property bool editing: false
            function edit() { editing = true; page.edited = entry; words.text = words.text; words.forceActiveFocus(); words.cursorPosition = words.length }  // from here on it's the user's text, whatever changes in the list
            function leave() { editing = false; page.edited = null; words.text = Qt.binding(() => modelData.text) }
            function save() { const mine = words.text; leave(); if (mine.trim() && mine !== modelData.text) hub.editEntry(modelData.id, mine) }
            Component.onDestruction: if (page.edited === entry) page.edited = null
            readonly property bool here: hub.shownEntry === modelData.id
            objectName: here ? "moment" : ""
            function come() { if (here) page.contentY = Math.max(0, Math.min(page.contentHeight - page.height, mapToItem(page.contentItem, 0, 0).y - 160)) }
            onYChanged: if (here) Qt.callLater(come)
            Component.onCompleted: if (here) Qt.callLater(come)
            Layout.fillWidth: true; spacing: 0
            Text {
                visible: entry.modelData.first; text: entry.modelData.day; Layout.topMargin: 20; Layout.bottomMargin: 8
                font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.faint
            }
            Rectangle {
                Layout.fillWidth: true; Layout.leftMargin: -14; Layout.rightMargin: -14; implicitHeight: Math.max(entry.modelData.from ? 60 : 46, entry.modelData.failed ? failed.implicitHeight + 14 : words.implicitHeight + (heard.item ? heard.item.implicitHeight + 6 : 0) + 24); radius: 12
                color: over.hovered ? Theme.hover : "transparent"
                Rectangle { visible: entry.here; anchors.fill: parent; radius: 12; color: Theme.accent; opacity: Theme.dark ? 0.22 : 0.45 }
                HoverHandler { id: over }
                Text { x: 14; y: 17; text: entry.modelData.time; font.family: Theme.sans; font.pixelSize: 13; color: Theme.dim(over.hovered) }
                Text { textFormat: Text.PlainText; visible: text !== ""; x: 14; y: 35; width: 72; elide: Text.ElideRight; text: entry.modelData.from; font.family: Theme.sans; font.pixelSize: 11; color: Theme.dim(over.hovered) }
                Said {
                    id: words
                    x: 90; y: 12; width: parent.width - 90 - 148; readOnly: !entry.editing
                    text: entry.modelData.text
                    Keys.onReturnPressed: e => { if (e.modifiers & Qt.ShiftModifier) e.accepted = false; else entry.save() }
                    Rectangle { visible: entry.editing; z: -1; anchors { fill: parent; margins: -8 } radius: 9; color: Theme.raised; border.color: Theme.ink }
                }
                Loader {
                    id: heard
                    active: entry.showRaw; x: 90; anchors { top: words.bottom; topMargin: 6 } width: words.width
                    sourceComponent: Heard { heard: entry.modelData.raw; wrote: entry.modelData.text }
                }
                IconBtn {
                    visible: entry.showRaw && !entry.editing; anchors { right: parent.right; rightMargin: 38; top: heard.top; topMargin: -5 } opacity: over.hovered || visualFocus ? 1 : 0
                    glyph: "copy"; text: "Copy what was heard"; onClicked: hub.copy(entry.modelData.raw)
                }
                RowLayout {
                    id: failed
                    visible: entry.modelData.failed !== ""; x: 90; y: 7; width: Math.min(implicitWidth, parent.width - x - 52); spacing: 14
                    Text { textFormat: Text.PlainText; text: entry.modelData.failed + ". Your " + Math.max(1, Math.round(entry.modelData.speech_s)) + " seconds are saved"; Layout.fillWidth: true; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 15; color: Theme.bad }
                    Btn { enabled: !hub.retrying.includes(entry.modelData.id); text: enabled ? "Try again" : "Trying"; implicitHeight: 32; onClicked: hub.retryEntry(entry.modelData.id) }
                }
                Text {  // the project it was said in, where the buttons come
                    visible: actions.opacity === 0; anchors { right: parent.right; rightMargin: 14 } y: 17; width: Math.min(implicitWidth, 120); elide: Text.ElideMiddle
                    text: entry.modelData.folder.split(/[\\/]/).pop(); textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint
                }
                Row {
                    id: actions
                    anchors { right: parent.right; rightMargin: 6; top: parent.top; topMargin: 7 } opacity: over.hovered || entry.editing || children.some(b => b.visualFocus) ? 1 : 0
                    IconBtn { visible: !entry.modelData.failed; glyph: entry.editing ? "check" : "pen"; text: entry.editing ? "Save, and learn from it" : "Fix a word"; onClicked: entry.editing ? entry.save() : entry.edit() }
                    IconBtn { visible: !entry.editing && !entry.modelData.failed; glyph: "mic"; text: entry.showRaw ? "Hide what was heard" : "Show what was heard"; onClicked: entry.showRaw = !entry.showRaw }
                    IconBtn { visible: !entry.modelData.failed; glyph: "copy"; text: "Copy"; onClicked: hub.copy(words.text) }
                    Bin { onBinned: hub.deleteEntry(entry.modelData.id) }
                }
            }
        }
    }
}
