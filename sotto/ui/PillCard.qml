import QtQuick
import Sotto

// A message above the pill: what happened, the words it is about, and one button.
Rectangle {
    id: root
    property bool on
    property string text
    property string detail
    property string action
    property real room: 400       // the widest it can be
    property real lift: 30        // from the bottom of the window
    readonly property bool hovered: hover.hovered
    signal acted()
    signal closed()

    // Kept while it fades out, when there's nothing to say any more.
    property var shown: ({ text: "", detail: "", action: "", lift: 30 })
    readonly property bool closable: shown.action !== "" || shown.detail !== ""
    function keep() { if (on) shown = { text, detail, action, lift } }
    onOnChanged: keep()
    onTextChanged: keep()
    onDetailChanged: keep()
    onActionChanged: keep()
    onLiftChanged: keep()
    readonly property real extras: (shown.action ? button.width + 16 : 0) + (closable ? 26 : 0)

    anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: shown.lift }
    width: Math.ceil(words.width + extras + 36); height: Math.ceil(Math.max(words.height + 26, shown.action ? 50 : 0)); radius: 16
    color: "#161614"; border.color: "#3DFDFCF0"
    opacity: on ? 1 : 0; visible: opacity > 0
    transform: Translate { y: root.on ? 0 : 6; Behavior on y { NumberAnimation { duration: Theme.ms(120); easing.type: Easing.OutCubic } } }
    Behavior on opacity { NumberAnimation { duration: Theme.ms(110) } }
    Accessible.role: Accessible.AlertMessage; Accessible.name: text

    MouseArea { anchors.fill: parent }  // it's solid
    Column {
        id: words
        readonly property real limit: root.room - root.extras - 36
        x: 18; anchors.verticalCenter: parent.verticalCenter; spacing: 3
        Text { width: Math.min(implicitWidth, words.limit); text: root.shown.text; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 15; font.weight: root.shown.detail ? Font.DemiBold : Font.Normal }
        Text { visible: text !== ""; width: Math.min(implicitWidth, words.limit); text: root.shown.detail; textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; lineHeight: 1.15; color: "#B9B7A8"; font.family: Theme.sans; font.pixelSize: 14 }
    }
    Rectangle {
        id: button
        visible: root.shown.action !== ""; width: label.implicitWidth + 28; height: 30; radius: 15
        anchors { right: parent.right; rightMargin: root.closable ? 38 : 12; verticalCenter: parent.verticalCenter }
        color: tap.containsMouse ? "#F1E3FD" : "#E6CFFB"; scale: tap.pressed ? 0.95 : 1
        Accessible.role: Accessible.Button; Accessible.name: label.text; Accessible.onPressAction: root.acted()
        Text { id: label; anchors.centerIn: parent; text: root.shown.action; color: "#1A1A1A"; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold }
        MouseArea { id: tap; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.acted() }
    }
    Item {
        id: cross
        visible: root.closable; width: 24; height: 24
        anchors { right: parent.right; rightMargin: 9; verticalCenter: parent.verticalCenter }
        Accessible.role: Accessible.Button; Accessible.name: "Close"; Accessible.onPressAction: root.closed()
        Icon { anchors.centerIn: parent; name: "x"; size: 13; stroke: 2.2; color: shut.containsMouse ? "#FDFCF0" : "#8F8D80" }
        MouseArea { id: shut; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.closed() }
    }
    HoverHandler { id: hover }
}
