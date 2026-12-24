import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: root
    property string glyph
    property color tint: Theme.soft
    property real size: 16
    implicitWidth: 32; implicitHeight: 32
    focusPolicy: Qt.TabFocus
    Keys.onReturnPressed: click()
    Accessible.name: text
    background: Rectangle {
        radius: 9; color: root.hovered || root.down ? Theme.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0; border.color: Theme.ink
    }
    contentItem: Item { Icon { anchors.centerIn: parent; name: root.glyph; size: root.size; color: root.hovered ? Theme.ink : root.tint } }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    ToolTip {
        visible: root.hovered && root.text !== ""; delay: 500; text: root.text
        font.family: Theme.sans; font.pixelSize: 12
        contentItem: Text { textFormat: Text.PlainText; text: root.text; font.family: Theme.sans; font.pixelSize: 12; color: "#FDFCF0" }
        background: Rectangle { color: "#1A1A1A"; radius: 7 }
    }
}
