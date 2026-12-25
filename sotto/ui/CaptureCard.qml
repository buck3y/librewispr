import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window
import Sotto

// Taking notes of a window: which one, what to take in, and where to write it. Shown the first time, when something is unclear,
// and for "Change" during a capture. In the look of the pill, whatever the theme. Enter starts, Escape closes.
Window {
    id: win
    objectName: "captureCard"
    width: 440; height: col.implicitHeight + 34
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Dialog
    title: capture.running ? "Change what LibreWispr takes notes of" : "Take notes of a window"
    readonly property var job: hub.jobs[capture.model]
    readonly property color cream: "#FDFCF0"
    readonly property color soft: "#B9B7A8"
    readonly property color line: "#3D3D37"
    readonly property color raised: "#2C2C27"
    onVisibleChanged: if (visible) start.forceActiveFocus()
    onClosing: capture.close()

    Shortcut { sequences: ["Return", "Enter"]; onActivated: if (capture.ready) capture.go() }
    Shortcut { sequence: "Escape"; onActivated: capture.close() }
    Shortcut { sequence: "Down"; enabled: !(win.activeFocusItem instanceof ComboBox); onActivated: win.step(true) }
    Shortcut { sequence: "Up"; enabled: !(win.activeFocusItem instanceof ComboBox); onActivated: win.step(false) }
    function step(on) { const next = (win.activeFocusItem ?? start).nextItemInFocusChain(on); if (next) next.forceActiveFocus(Qt.TabFocusReason) }

    component Words: Text { color: win.cream; font.family: Theme.sans; font.pixelSize: 14; textFormat: Text.PlainText; wrapMode: Text.Wrap }
    component Pick: ComboBox {
        id: pick
        property var chosen
        property string says
        signal picked(var value)
        textRole: "label"; valueRole: "value"; width: parent.width; height: 40; focusPolicy: Qt.StrongFocus
        font.family: Theme.sans; font.pixelSize: 14
        function sync() { currentIndex = indexOfValue(chosen) }
        onChosenChanged: sync()
        onCountChanged: sync()
        onModelChanged: sync()  // which puts it back to the first entry
        Component.onCompleted: sync()
        onActivated: { picked(currentValue); sync() }
        Accessible.name: says + ": " + displayText
        background: Rectangle { radius: 11; color: win.raised; border.width: pick.visualFocus ? 2 : 1; border.color: pick.visualFocus ? "#FFDB80" : win.line }
        contentItem: Words { leftPadding: 14; rightPadding: 34; text: pick.currentIndex < 0 ? "Choose a window" : pick.displayText; color: pick.currentIndex < 0 ? "#FFDB80" : win.cream; elide: Text.ElideRight; wrapMode: Text.NoWrap; verticalAlignment: Text.AlignVCenter }
        indicator: Icon { name: "down"; size: 15; color: win.soft; x: pick.width - 28; anchors.verticalCenter: parent.verticalCenter }
        delegate: ItemDelegate {
            id: row
            required property var modelData
            required property int index
            width: ListView.view.width; height: 34; highlighted: pick.highlightedIndex === index
            Accessible.name: modelData.label
            background: Rectangle { radius: 8; color: row.highlighted ? "#3A3A35" : "transparent" }
            contentItem: Words { text: row.modelData.label; elide: Text.ElideRight; wrapMode: Text.NoWrap; verticalAlignment: Text.AlignVCenter }
        }
        popup: Popup {
            y: pick.height + 4; width: pick.width; padding: 6; implicitHeight: Math.min(contentItem.implicitHeight + 12, 220)
            contentItem: ListView { clip: true; implicitHeight: contentHeight; model: pick.popup.visible ? pick.delegateModel : null; currentIndex: pick.highlightedIndex; ScrollBar.vertical: ScrollBar {} }
            background: Rectangle { radius: 13; color: "#22221E"; border.color: win.line }
        }
    }
    component Take: AbstractButton {
        id: take
        property string detail
        checkable: true; width: parent.width; height: 44; focusPolicy: Qt.StrongFocus
        Accessible.role: Accessible.CheckBox; Accessible.name: text + ". " + detail; Accessible.checked: checked
        background: Rectangle { radius: 11; color: take.hovered && take.enabled ? "#22221E" : "transparent"; border.width: take.visualFocus ? 2 : 0; border.color: "#FFDB80" }
        contentItem: Item {
            opacity: take.enabled ? 1 : 0.5
            Column {
                x: 8; width: parent.width - 76; anchors.verticalCenter: parent.verticalCenter; spacing: 1
                Words { text: take.text; font.weight: Font.Medium }
                Words { width: parent.width; text: take.detail; color: win.soft; font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap }
            }
            Rectangle {
                width: 40; height: 24; radius: 12; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                color: take.checked ? "#F2B93B" : "transparent"; border.width: take.checked ? 0 : 1.5; border.color: "#8F8D80"
                Rectangle { width: 18; height: 18; radius: 9; y: 3; x: take.checked ? 19 : 3; color: take.checked ? "#161613" : "#8F8D80" }
            }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
    component Either: Row {
        id: either
        property var options
        property var chosen
        signal picked(var value)
        width: parent.width; spacing: 6
        Repeater {
            model: either.options
            AbstractButton {
                id: one
                required property var modelData
                readonly property bool on: either.chosen === modelData.value
                width: (either.width - 6) / 2; height: 40; focusPolicy: Qt.StrongFocus
                Accessible.role: Accessible.RadioButton; Accessible.name: modelData.label; Accessible.checked: on
                Keys.onPressed: e => { if (e.key === Qt.Key_Left || e.key === Qt.Key_Right) { win.step(e.key === Qt.Key_Right); e.accepted = true } }
                onClicked: either.picked(modelData.value)
                background: Rectangle { radius: 11; color: one.on ? "#3A3A35" : "transparent"; border.width: one.visualFocus ? 2 : 1; border.color: one.visualFocus ? "#FFDB80" : win.line }
                contentItem: Words { text: one.modelData.label; font.weight: one.on ? Font.DemiBold : Font.Normal; color: one.on ? win.cream : win.soft; elide: Text.ElideRight; wrapMode: Text.NoWrap; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
    component Press: AbstractButton {
        id: press
        property bool primary
        height: 40; leftPadding: 18; rightPadding: 18; focusPolicy: Qt.StrongFocus
        Accessible.name: text
        background: Rectangle {
            radius: 11; color: !press.enabled ? win.raised : press.primary ? (press.hovered ? "#FFEBB8" : "#FFDB80") : (press.hovered ? "#4A4A43" : "#3A3A35")
            border.width: press.visualFocus && !press.primary || press.activeFocus && press.visualFocus ? 2 : 0; border.color: win.cream
        }
        contentItem: Words { text: press.text; font.weight: Font.DemiBold; wrapMode: Text.NoWrap; color: !press.enabled ? "#8F8D80" : press.primary ? "#1A1A1A" : win.cream; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }

    Rectangle {
        anchors.fill: parent; radius: 16; color: "#161614"; border.color: "#3DFDFCF0"
        MouseArea { anchors.fill: parent; onPressed: win.startSystemMove() }
        Column {
            id: col
            x: 18; y: 16; width: parent.width - 36; spacing: 10
            Item {
                width: parent.width; height: 24
                Words { text: win.title; font.pixelSize: 16; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                AbstractButton {
                    id: shut
                    width: 28; height: 28; anchors { right: parent.right; rightMargin: -6; verticalCenter: parent.verticalCenter } focusPolicy: Qt.TabFocus; Accessible.name: "Close"
                    background: Rectangle { radius: 8; color: "transparent"; border.width: shut.visualFocus ? 2 : 0; border.color: "#FFDB80" }
                    contentItem: Item { Icon { anchors.centerIn: parent; name: "x"; size: 14; stroke: 2.2; color: shut.hovered ? win.cream : "#8F8D80" } }
                    onClicked: capture.close()
                }
            }
            Pick { visible: capture.canSee; says: "Window"; model: capture.windows; chosen: capture.window; onPicked: v => capture.set("window", v) }
            Words { visible: !capture.canSee; width: parent.width; color: win.soft; text: "On Wayland, apps can't see other windows. LibreWispr can take notes of the sound, but not of the slides, and it can't draw an outline." }
            Either { options: [{ value: "lecture", label: "Lecture" }, { value: "meeting", label: "Meeting" }]; chosen: capture.kind; onPicked: v => capture.set("kind", v) }
            Column {
                width: parent.width; spacing: 0
                Take { visible: capture.canSee; text: "Screen"; detail: "Only this window, also when you switch to another one"; checked: capture.screen; onToggled: capture.set("screen", checked) }
                Take { text: "Sound"; detail: capture.hears; enabled: capture.canHear; checked: capture.sound; onToggled: capture.set("sound", checked) }
                Either {
                    visible: capture.choosesSound; bottomPadding: 6
                    options: [{ value: false, label: "Only " + capture.app }, { value: true, label: "All sound" }]; chosen: capture.everything; onPicked: v => capture.set("everything", v)
                }
                Take { text: "My voice"; detail: capture.kind === "meeting" ? "What you say, through your microphone" : "Not needed for something you only watch"; checked: capture.voice; onToggled: capture.set("voice", checked) }
            }
            Pick { visible: !capture.running; says: "Save to"; model: capture.folders; chosen: capture.folder; onPicked: v => capture.set("folder", v) }
            Rectangle {
                visible: capture.askFirst !== ""; width: parent.width; height: ask.height + 24; radius: 11; color: win.raised
                Column {
                    id: ask
                    x: 14; y: 12; width: parent.width - 28; spacing: 8
                    Words { width: parent.width; text: capture.askFirst }
                    Press { id: copy; text: copied.running ? "Copied" : "Copy a sentence for the chat"; height: 32; onClicked: { hub.copy(capture.sentence()); copied.restart() } Timer { id: copied; interval: 1800 } }
                }
            }
            Rectangle {
                visible: capture.permission !== ""; width: parent.width; height: may.height + 24; radius: 11; color: win.raised
                Column {
                    id: may
                    x: 14; y: 12; width: parent.width - 28; spacing: 8
                    Words { width: parent.width; text: capture.permission + " LibreWispr looks only at the window you choose, and only while it takes notes. If macOS asks, let it reopen LibreWispr." }
                    Press { text: "Allow"; height: 32; onClicked: capture.allow() }
                }
            }
            Item {
                visible: capture.offersModel; width: parent.width; height: Math.max(32, need.height)
                Words { id: need; width: parent.width - 124; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 13; color: win.soft; text: win.job ? (win.job.error || "Downloading the model for notes, " + Math.round(win.job.progress * 100) + "%") : "To write notes, LibreWispr needs a model once: " + capture.modelSize + ". You can start right away." }
                Press { anchors { right: parent.right; verticalCenter: parent.verticalCenter } visible: !win.job || win.job.error !== ""; text: "Download"; height: 32; onClicked: capture.needModel() }
            }
            Row {
                width: parent.width; spacing: 8; layoutDirection: Qt.RightToLeft
                Press { id: start; primary: true; enabled: capture.ready; text: capture.running ? "Done" : "Start"; width: 120; onClicked: capture.go() }
                Press { visible: capture.running; text: "Stop"; onClicked: notes.stop() }
                Words { visible: !capture.running; height: 40; verticalAlignment: Text.AlignVCenter; rightPadding: 6; color: "#8F8D80"; font.pixelSize: 13; text: "Enter starts, Esc closes" }
            }
        }
    }
}
