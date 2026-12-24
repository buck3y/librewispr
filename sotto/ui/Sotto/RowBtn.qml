import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A row in a list that opens something.
AbstractButton {
    id: root
    Layout.fillWidth: true
    padding: 14
    focusPolicy: Qt.TabFocus
    Keys.onReturnPressed: click()
    background: Rectangle { radius: 14; color: root.hovered || root.visualFocus ? Theme.hover : "transparent"; border.width: root.visualFocus ? 2 : 0; border.color: Theme.ink }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
