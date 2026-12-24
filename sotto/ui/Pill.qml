import QtQuick
import QtQuick.Effects
import QtQuick.Window
import Sotto

Window {
    id: win
    width: 460; height: 150
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.X11BypassWindowManagerHint | Qt.Tool
    title: "Sotto pill"

    readonly property string mode: engine.state
    readonly property bool resting: mode === "idle"
    readonly property bool note: resting && notes.active       // a long recording is running
    readonly property bool open: resting && !note && hover.hovered
    // The part of the window that takes clicks; everything else is click-through.
    readonly property rect hot: resting && !note && !engine.idlePill ? Qt.rect(0, 0, 1, 1)
        : Qt.rect((width - pill.goalWidth) / 2 - 6, height - 14 - pill.goalHeight - 6, pill.goalWidth + 12, pill.goalHeight + 20)
    signal regionChanged()
    onHotChanged: regionChanged()

    // A question from an agent, above the pill while the answer is being recorded.
    Rectangle {
        visible: engine.question !== ""
        anchors { horizontalCenter: parent.horizontalCenter; bottom: pill.top; bottomMargin: 10 }
        width: Math.min(asked.implicitWidth + 36, parent.width - 8); height: asked.height + 22; radius: 16; color: "#161614"; border.color: "#3DFDFCF0"
        Text { id: asked; anchors.centerIn: parent; width: Math.min(implicitWidth, win.width - 44); text: engine.question; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
    }
    Rectangle {
        id: pill
        readonly property real goalWidth: win.note ? noteRow.implicitWidth + (capture.running ? 124 : 92) : win.open ? hint.implicitWidth + 68
            : win.resting ? 46
            : win.mode === "notice" ? noticeRow.implicitWidth + (engine.action ? 26 : 40)
            : win.mode === "recording" && engine.quiet ? quietText.implicitWidth + (engine.buttons ? 100 : 40)
            : win.mode === "recording" && engine.buttons ? 168 : win.mode === "recording" && engine.editing ? 146 : 112
        readonly property real goalHeight: win.note ? 40 : win.open ? 36 : win.resting ? 10 : 40
        width: goalWidth; height: goalHeight
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 14 }
        radius: height / 2
        color: "#161614"
        border.width: 1
        border.color: win.resting && !win.open && !win.note ? "#77FDFCF0" : "#3DFDFCF0"
        opacity: win.resting && !win.note ? (engine.idlePill ? (win.open ? 1 : 0.72) : 0) : 1
        Behavior on width { SpringAnimation { spring: 5.2; damping: 0.42; epsilon: 0.3 } }
        Behavior on height { SpringAnimation { spring: 5.2; damping: 0.46; epsilon: 0.3 } }
        Behavior on opacity { NumberAnimation { duration: 160 } }
        layer.enabled: true
        layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#000000"; shadowOpacity: 0.32; shadowBlur: 0.7; shadowVerticalOffset: 4 }

        component Face: Item {
            property bool on
            anchors.fill: parent; clip: true
            opacity: on ? 1 : 0; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 130 } }
        }

        Face {
            on: win.open
            Row {
                id: hint
                x: 18; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                Text { text: "Hold"; color: "#B9B7A8"; font.family: Theme.sans; font.pixelSize: 13 }
                Text { text: engine.hotkeyLabel; color: "#E6CFFB"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold }
                Text { text: "or click to dictate"; color: "#B9B7A8"; font.family: Theme.sans; font.pixelSize: 13 }
            }
        }
        Face {
            on: (win.mode === "recording" && !engine.quiet) || win.mode === "processing"
            Bars {
                anchors { centerIn: parent; horizontalCenterOffset: engine.editing ? 14 : 0 }
                bands: engine.bands; thinking: win.mode === "processing"
                color: thinking || engine.editing ? "#E6CFFB" : "#FDFCF0"
                Behavior on color { ColorAnimation { duration: 200 } }
            }
            Icon { visible: engine.editing; name: "pen"; size: 16; stroke: 2; color: "#E6CFFB"; x: 16; anchors.verticalCenter: parent.verticalCenter }
        }
        MouseArea {
            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
            enabled: win.resting && !win.note; onClicked: engine.toggle()
        }
        Face {
            on: win.open
            Round { anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter } color: "#3A3A35"; glyph: "notes"; label: "Take notes of a window"; onClicked: capture.choose() }
        }
        component Round: Rectangle {
            id: round
            property string glyph
            property string label
            signal clicked()
            width: 28; height: 28; radius: 14
            scale: tap.pressed ? 0.92 : 1
            Accessible.role: Accessible.Button; Accessible.name: label
            Icon { visible: round.glyph !== "stop"; name: round.glyph === "stop" ? "" : round.glyph; size: 14; stroke: 2.4; color: "#FDFCF0"; anchors.centerIn: parent }
            Rectangle { visible: round.glyph === "stop"; width: 10; height: 10; radius: 2.5; color: "#FFFFFF"; anchors.centerIn: parent }
            MouseArea { id: tap; anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: round.clicked() }
        }
        Face {
            on: win.note
            Round { x: 6; anchors.verticalCenter: parent.verticalCenter; color: notes.paused ? "#7A5AA6" : "#3A3A35"; glyph: notes.paused ? "mic" : "pause"; label: notes.paused ? "Resume" : "Pause"; onClicked: notes.pause() }
            Round { visible: capture.running; anchors { right: parent.right; rightMargin: 40; verticalCenter: parent.verticalCenter } color: "#3A3A35"; glyph: "sliders"; label: "Change what Sotto takes notes of"; onClicked: capture.change() }
            Row {
                id: noteRow
                x: 44; anchors.verticalCenter: parent.verticalCenter; spacing: 11
                Bars { anchors.verticalCenter: parent.verticalCenter; count: 9; maxHeight: 20; bands: notes.bands; opacity: notes.paused ? 0.35 : 1 }
                Text { id: noteTime; anchors.verticalCenter: parent.verticalCenter; text: notes.elapsed; color: notes.paused ? "#9C9A8B" : "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.Medium; font.features: ({ "tnum": 1 }) }
            }
            Round { anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } color: "#D8513A"; glyph: "stop"; label: "Stop and save"; onClicked: notes.stop() }
        }
        Face {
            on: win.mode === "recording" && engine.quiet
            Text { id: quietText; anchors.centerIn: parent; text: "I can't hear you. Is the microphone on?"; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
        }
        Face {
            on: win.mode === "recording" && engine.buttons
            Round { x: 6; anchors.verticalCenter: parent.verticalCenter; color: "#3A3A35"; glyph: "x"; label: "Cancel"; onClicked: engine.cancel() }
            Round { anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter } color: "#D8513A"; glyph: "stop"; label: "Stop and insert"; onClicked: engine.stop() }
        }
        Face {
            on: win.mode === "notice"
            Row {
                id: noticeRow
                spacing: 14; height: 28
                x: 20; anchors.verticalCenter: parent.verticalCenter
                Text { text: engine.notice; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
                Rectangle {
                    visible: engine.action !== ""; width: visible ? actionText.implicitWidth + 24 : 0; height: 28; radius: 14
                    color: actionTap.containsMouse ? "#F1E3FD" : "#E6CFFB"
                    Text { id: actionText; anchors.centerIn: parent; text: engine.action; color: "#1A1A1A"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold }
                    MouseArea { id: actionTap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: engine.act() }
                }
            }
        }
        HoverHandler { id: hover; margin: 6 }
    }
}
