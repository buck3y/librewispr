import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

// A scrolling page with a serif title. Children go into a column.
Flickable {
    id: root
    property string title
    property string subtitle
    default property alias body: column.data
    contentHeight: column.implicitHeight + 72
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    function back() { return false }  // Escape was pressed: undo, clear or leave something, and say so
    function find() { return false }  // Ctrl+F was pressed: go to the search field, if there is one
    // Moving through the page with the keyboard brings what is reached into view.
    Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() {
            const item = root.Window.window.activeFocusItem
            if (!item || !(item.visualFocus || [Qt.TabFocusReason, Qt.BacktabFocusReason].includes(item.focusReason))) return
            let up = item
            while (up && up !== column) up = up.parent
            if (!up || item.height > root.height) return
            const top = item.mapToItem(root.contentItem, 0, 0).y - 32, bottom = top + item.height + 64
            if (top < root.contentY) root.contentY = Math.max(0, top)
            else if (bottom > root.contentY + root.height) root.contentY = Math.min(root.contentHeight, bottom) - root.height
        }
    }
    ScrollBar.vertical: ScrollBar { width: 8 }
    ColumnLayout {
        id: column
        x: Math.max(40, (root.width - width) / 2); y: 28
        width: Math.min(root.width - 80, 780)
        spacing: 0
        Text { visible: root.title; text: root.title; font.family: Theme.serif; font.pixelSize: 40; color: Theme.ink; Layout.fillWidth: true }
        Text {
            visible: root.subtitle; text: root.subtitle; font.family: Theme.sans; font.pixelSize: 15; lineHeight: 1.35; color: Theme.soft
            wrapMode: Text.Wrap; Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 26
        }
    }
}
