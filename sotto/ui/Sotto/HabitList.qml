import QtQuick
import QtQuick.Layouts

// What Sotto writes instead of what was said, each with a way to get rid of it.
ColumnLayout {
    id: root
    property var habits: []
    spacing: 0
    Repeater {
        model: root.habits
        Rectangle {
            id: row
            required property var modelData
            Layout.fillWidth: true; implicitHeight: 40; radius: 12; color: over.hovered ? Theme.hover : "transparent"
            HoverHandler { id: over }
            RowLayout {
                anchors { fill: parent; leftMargin: 14; rightMargin: 8 } spacing: 9
                Text { text: row.modelData.from; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 15; color: Theme.soft }
                Text { text: "\u2192"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.faint }
                Text { text: row.modelData.to; textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink }
                Text { Layout.fillWidth: true; elide: Text.ElideRight; text: "in " + row.modelData.where; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                Text { text: "you changed it " + row.modelData.fixed + " times"; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
                IconBtn { opacity: over.hovered || visualFocus ? 1 : 0; glyph: "trash"; text: "Delete, and don't learn it again"; onClicked: hub.deleteHabit(row.modelData.said, row.modelData.typed) }
            }
        }
    }
}
