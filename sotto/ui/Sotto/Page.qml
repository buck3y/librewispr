import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A scrolling page with a serif title. Children go into a column.
Flickable {
    id: root
    property string title
    property string subtitle
    default property alias body: column.data
    contentHeight: column.implicitHeight + 88
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { width: 8 }
    ColumnLayout {
        id: column
        x: Math.max(40, (root.width - width) / 2); y: 44
        width: Math.min(root.width - 80, 780)
        spacing: 0
        Text { visible: root.title; text: root.title; font.family: Theme.serif; font.pixelSize: 40; color: Theme.ink; Layout.fillWidth: true }
        Text {
            visible: root.subtitle; text: root.subtitle; font.family: Theme.sans; font.pixelSize: 15; lineHeight: 1.35; color: Theme.soft
            wrapMode: Text.Wrap; Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 26
        }
    }
}
