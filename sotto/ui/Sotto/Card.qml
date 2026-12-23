import QtQuick
import QtQuick.Layouts

Rectangle {
    default property alias body: col.data
    property int gap: 12
    Layout.fillWidth: true
    implicitHeight: col.implicitHeight + 40
    radius: 16; color: Theme.raised; border.color: Theme.line
    ColumnLayout { id: col; anchors { fill: parent; margins: 20 } spacing: parent.gap }
}
