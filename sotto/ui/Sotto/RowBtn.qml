import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A row in a list that opens something. The plate behind it hangs outside the column, so that its words line up with the titles.
AbstractButton {
    id: root
    Layout.fillWidth: true; Layout.leftMargin: -14; Layout.rightMargin: -14
    padding: 14
    focusPolicy: Qt.TabFocus
    Keys.onReturnPressed: click()
    background: Rectangle { radius: 14; color: root.hovered || root.visualFocus ? Theme.hover : "transparent"; border.width: root.visualFocus ? 2 : 0; border.color: Theme.ink }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
