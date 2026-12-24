import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: root
    property bool primary: false
    property bool danger: false
    implicitHeight: 40
    implicitWidth: label.implicitWidth + 32
    Accessible.name: text  // Qt only does this by itself for a screen reader that starts later
    focusPolicy: Qt.TabFocus
    Keys.onReturnPressed: click()
    background: Rectangle {
        radius: 11
        color: !root.enabled ? Theme.hover : root.primary ? (root.hovered ? Qt.darker(Theme.lavender, 1.05) : Theme.lavender) : (root.hovered ? (Theme.dark ? Qt.lighter(Theme.control, 1.18) : Theme.hover) : Theme.control)
        border.width: root.visualFocus ? 2 : 1
        border.color: root.visualFocus ? Theme.ink : root.primary && root.enabled ? Qt.darker(Theme.lavender, 1.12) : Theme.line
        scale: root.down ? 0.97 : 1
        Behavior on scale { NumberAnimation { duration: Theme.ms(90) } }
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
    contentItem: Text {
        id: label
        text: root.text; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold
        color: !root.enabled ? Theme.faint : root.primary ? Theme.lavenderInk : root.danger ? Theme.bad : Theme.ink
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
