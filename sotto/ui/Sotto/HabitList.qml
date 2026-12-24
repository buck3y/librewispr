import QtQuick
import QtQuick.Layouts

// What LibreWispr writes instead of what was said, each with a way to get rid of it.
ColumnLayout {
    id: root
    property var habits: []
    Layout.fillWidth: true; spacing: 0
    Repeater {
        model: root.habits
        Rectangle {
            id: row
            required property var modelData
            Layout.fillWidth: true; Layout.leftMargin: -14; Layout.rightMargin: -14; implicitHeight: 44; radius: 12; color: over.hovered ? Theme.hover : "transparent"
            HoverHandler { id: over }
            RowLayout {
                anchors { fill: parent; leftMargin: 14; rightMargin: 14 } spacing: 9
                Text { textFormat: Text.PlainText; text: row.modelData.from; elide: Text.ElideRight; Layout.maximumWidth: row.width * 0.35; font.family: Theme.sans; font.pixelSize: 15; color: Theme.soft }
                Text { text: "\u2192"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.dim(over.hovered) }
                Text { textFormat: Text.PlainText; text: row.modelData.to; elide: Text.ElideRight; Layout.maximumWidth: row.width * 0.3; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: "in " + row.modelData.where; font.family: Theme.sans; font.pixelSize: 14; color: Theme.dim(over.hovered) }
                Item {  // how often, and in the same place the bin
                    implicitWidth: Math.max(count.implicitWidth, 24); implicitHeight: 32
                    Text { id: count; visible: !bin.opacity; anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: "you changed it " + row.modelData.fixed + " times"; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                    IconBtn { id: bin; anchors { right: parent.right; rightMargin: -8 } opacity: over.hovered || visualFocus ? 1 : 0; glyph: "trash"; text: "Delete, and don't learn it again"; onClicked: hub.deleteHabit(row.modelData.said, row.modelData.typed) }
                }
            }
        }
    }
}
