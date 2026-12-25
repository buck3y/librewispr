import QtQuick
import QtQuick.Window
import Sotto

Window {
    id: win
    width: 461; height: 340  // room for messages and the menu above the pill. Odd, like the pill's own widths, so that its middle falls on a pixel
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.X11BypassWindowManagerHint | Qt.Tool
    title: "LibreWispr pill"

    readonly property string mode: engine.state
    readonly property bool resting: mode === "idle" || mode === "notice"
    readonly property bool note: resting && notes.active       // a long recording is running
    property bool near: false                                  // the mouse has been on it for a moment
    readonly property bool open: resting && !note && near && !menu.on && !whole
    readonly property bool hidden: resting && !note && !menu.on && !engine.idlePill
    property bool whole: false                                 // on its way out, it keeps its full size
    readonly property int gap: 12                              // from the bottom of the screen
    readonly property int tall: 30
    // The parts of the window that take clicks: the pill, and what is above it. Everything else is click-through.
    readonly property rect hot: hidden ? Qt.rect(0, 0, 0, 0) : Qt.rect((width - pill.goalWidth) / 2, height - gap - pill.goalHeight, pill.goalWidth, pill.goalHeight)
    readonly property rect hotAbove: menu.on ? Qt.rect(menu.x, menu.y, menu.width, menu.height) : card.on ? Qt.rect(card.x, card.y, card.width, card.height) : Qt.rect(0, 0, 0, 0)
    signal regionChanged()
    onHotChanged: regionChanged()
    onHotAboveChanged: regionChanged()

    // Out of sight and back. It ducks and drops through the lower edge, and springs up again from there.
    onHiddenChanged: {
        const at = leave.running
        leave.stop(); come.stop()
        if (hidden) { whole = !Theme.still; leave.start() }
        else { whole = false; if (!at) pill.fall = pill.below; come.start() }
    }
    SequentialAnimation {
        id: leave
        ParallelAnimation {
            NumberAnimation { target: pill; property: "fall"; to: -6; duration: Theme.ms(120); easing.type: Easing.OutQuad }
            NumberAnimation { target: pill; property: "pull"; to: 0.84; duration: Theme.ms(120); easing.type: Easing.OutQuad }
        }
        ParallelAnimation {
            NumberAnimation { target: pill; property: "fall"; to: pill.below; duration: Theme.ms(240); easing.type: Easing.InCubic }
            NumberAnimation { target: pill; property: "pull"; to: 1.35; duration: Theme.ms(240); easing.type: Easing.InQuad }
        }
        ScriptAction { script: win.whole = false }
    }
    ParallelAnimation {
        id: come
        NumberAnimation { target: pill; property: "fall"; to: 0; duration: Theme.ms(420); easing.type: Easing.OutBack; easing.overshoot: 2.4 }
        SequentialAnimation {
            NumberAnimation { target: pill; property: "pull"; to: 1.3; duration: Theme.ms(80); easing.type: Easing.OutQuad }
            NumberAnimation { target: pill; property: "pull"; to: 0.9; duration: Theme.ms(150); easing.type: Easing.InOutQuad }
            NumberAnimation { target: pill; property: "pull"; to: 1; duration: Theme.ms(230); easing.type: Easing.OutBack; easing.overshoot: 3 }
        }
    }

    Rectangle {
        id: pill
        readonly property int goalWidth: odd(win.note ? noteRow.implicitWidth + (capture.running ? 98 : 72) : win.open ? Math.min(hint.implicitWidth + 84, win.width - 12)
            : win.whole ? 77 : win.resting ? (cards.aside ? 37 : 41) : win.mode === "recording" && engine.buttons ? 129 : engine.editing || engine.asking ? 105 : 77)
        readonly property int goalHeight: win.resting && !win.open && !win.note && !win.whole ? 8 : win.tall
        readonly property int below: win.gap + win.tall + 16
        property real fall: 0  // how far below its place it is
        property real pull: 1  // and how much longer than wide: it stretches as it moves, and lands softly
        transform: [
            Scale { origin.x: pill.width / 2; origin.y: pill.height; xScale: 1 / Math.sqrt(pill.pull); yScale: pill.pull },
            Translate { y: pill.fall }]
        function odd(w) { return 2 * Math.floor(w / 2) + 1 }
        width: goalWidth; height: goalHeight
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: win.gap; alignWhenCentered: false }
        radius: height / 2
        color: "#161614"
        border.width: 1
        border.color: win.resting && !win.open && !win.note ? "#77FDFCF0" : "#3DFDFCF0"
        opacity: win.hidden && !leave.running ? 0 : win.resting && !win.note && !win.open && !win.whole ? 0.72 : 1
        Behavior on width { NumberAnimation { duration: Theme.ms(110); easing.type: Easing.OutCubic } }
        Behavior on height { NumberAnimation { duration: Theme.ms(110); easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: Theme.ms(110) } }

        component Face: Item {
            property bool on
            anchors.fill: parent; clip: true
            opacity: on ? 1 : 0; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.ms(80) } }
        }
        component Round: Rectangle {
            id: round
            property string glyph
            property string label
            signal clicked()
            width: 22; height: 22; radius: 11
            scale: tap.pressed ? 0.9 : 1
            Accessible.role: Accessible.Button; Accessible.name: label; Accessible.onPressAction: clicked()
            Icon { visible: round.glyph !== "stop"; name: round.glyph === "stop" ? "" : round.glyph; size: 12; stroke: 2.6; color: "#FDFCF0"; anchors.centerIn: parent }
            Rectangle { visible: round.glyph === "stop"; width: 8; height: 8; radius: 2; color: "#FFFFFF"; anchors.centerIn: parent }
            Rectangle { anchors.fill: parent; radius: 11; color: "#FFFFFF"; opacity: tap.containsMouse ? 0.14 : 0 }
            MouseArea { id: tap; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: round.clicked() }
        }

        MouseArea {
            anchors.fill: parent; acceptedButtons: Qt.LeftButton | Qt.RightButton; cursorShape: Qt.PointingHandCursor
            enabled: win.resting
            onClicked: e => { if (e.button === Qt.RightButton) menu.toggle(); else if (menu.on) menu.close(); else if (!win.note) engine.toggle() }
        }
        Face {
            on: win.open
            Row {
                id: hint
                x: 15; anchors.verticalCenter: parent.verticalCenter; spacing: 5
                Text { visible: cards.aside; text: cards.aside; width: Math.min(implicitWidth, win.width - 96); elide: Text.ElideRight; textFormat: Text.PlainText; color: "#FFDB80"; font.family: Theme.sans; font.pixelSize: 13 }
                Text { visible: !cards.aside; text: "Hold"; color: "#B9B7A8"; font.family: Theme.sans; font.pixelSize: 13 }
                Text { visible: !cards.aside; text: engine.hotkeyLabel; color: "#FFDB80"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold }
                Text { visible: !cards.aside; text: "or click to dictate"; color: "#B9B7A8"; font.family: Theme.sans; font.pixelSize: 13 }
            }
            Round { anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter } color: "#3A3A35"; glyph: "more"; label: "More"; onClicked: menu.toggle() }
            Round { anchors { right: parent.right; rightMargin: 30; verticalCenter: parent.verticalCenter } color: "#3A3A35"; glyph: "notes"; label: "Take notes of a window"; onClicked: capture.choose() }
        }
        Face {
            on: win.mode === "recording" || win.mode === "processing" || win.whole
            Bars {
                anchors { centerIn: parent; horizontalCenterOffset: engine.editing || engine.asking && !engine.buttons ? 11 : 0 }
                count: 9; maxHeight: 18; bands: engine.bands; thinking: win.mode === "processing"; live: engine.live
                color: thinking || engine.editing || engine.asking ? "#FFDB80" : "#FDFCF0"
            }
            Icon { visible: engine.editing || engine.asking && !engine.buttons; name: engine.editing ? "pen" : "search"; size: 14; stroke: 2; color: "#FFDB80"; x: 14; anchors.verticalCenter: parent.verticalCenter }
        }
        Face {
            on: win.note
            Round { x: 4; anchors.verticalCenter: parent.verticalCenter; color: notes.paused ? "#8A6414" : "#3A3A35"; glyph: notes.paused ? "mic" : "pause"; label: notes.paused ? "Resume" : "Pause"; onClicked: notes.pause() }
            Round { visible: capture.running; anchors { right: parent.right; rightMargin: 30; verticalCenter: parent.verticalCenter } color: "#3A3A35"; glyph: "sliders"; label: "Change what LibreWispr takes notes of"; onClicked: capture.change() }
            Row {
                id: noteRow
                x: 36; anchors.verticalCenter: parent.verticalCenter; spacing: 10
                Bars { anchors.verticalCenter: parent.verticalCenter; count: 7; maxHeight: 18; bands: notes.bands; live: !notes.paused }
                Text { anchors.verticalCenter: parent.verticalCenter; text: notes.elapsed; color: notes.paused ? "#9C9A8B" : "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.Medium; font.features: ({ "tnum": 1 }) }
            }
            Round { anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter } color: "#D8513A"; glyph: "stop"; label: "Stop and save"; onClicked: notes.stop() }
        }
        Face {
            on: win.mode === "recording" && engine.buttons
            Round { x: 4; anchors.verticalCenter: parent.verticalCenter; color: "#3A3A35"; glyph: "x"; label: "Cancel"; onClicked: engine.cancel() }
            Round { anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter } color: "#D8513A"; glyph: "stop"; label: "Stop and insert"; onClicked: engine.stop() }
        }
        // An agent's question was set aside, and is still open in its terminal.
        Rectangle { visible: cards.aside && win.resting && !win.open && !win.note; anchors.centerIn: parent; width: 13; height: 2; radius: 1; color: "#FFDB80" }
        HoverHandler { id: hover }
        Timer { interval: hover.hovered ? 80 : 220; running: hover.hovered !== win.near; onTriggered: win.near = hover.hovered }  // passing over it does nothing
    }

    // What just happened, when there's something to say or to do about it.
    PillCard {
        id: card
        readonly property bool deaf: win.mode === "recording" && engine.quiet
        readonly property bool ending: win.mode === "recording" && engine.ending
        on: (win.mode === "notice" || deaf || ending) && !menu.on
        text: deaf ? engine.trouble[0] : ending ? "One minute left" : engine.notice
        detail: deaf ? engine.trouble[1] : ending ? "" : engine.detail
        action: deaf ? engine.trouble[2] : ending ? "" : engine.action
        room: win.width - 12
        lift: win.gap + (deaf || ending || win.note ? win.tall : 8) + 10
        onActed: engine.act()
        onClosed: engine.dismiss()
        onHoveredChanged: engine.linger(hovered)
    }
    PillMenu {
        id: menu
        objectName: "menu"
        lift: win.gap + 18
        blocked: !win.resting
        pointed: hover.hovered
        onOnChanged: engine.menuShown(on)
        Connections {
            target: engine
            function onPressed(what) { if (what !== "click" || !menu.hovered && !menu.pointed) menu.close() }
            function onChooseMicrophone() { menu.open("mics") }
        }
    }
}
