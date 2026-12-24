import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property string title
    property string detail
    property bool last: false
    default property alias control: slot.data
    Layout.fillWidth: true
    Component.onCompleted: slot.children.forEach(c => { if (c.label === "") c.label = Qt.binding(() => root.title) })
    implicitHeight: Math.max(texts.implicitHeight, slot.childrenRect.height) + 30
    ColumnLayout {
        id: texts
        anchors { left: parent.left; right: slot.left; rightMargin: 24; verticalCenter: parent.verticalCenter }
        spacing: 3
        Text { text: root.title; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.Medium; color: Theme.ink; Layout.fillWidth: true }
        Text { visible: root.detail; text: root.detail; font.family: Theme.sans; font.pixelSize: 13; lineHeight: 1.3; color: Theme.soft; wrapMode: Text.Wrap; Layout.fillWidth: true }
    }
    Item { id: slot; width: childrenRect.width; height: childrenRect.height; anchors { right: parent.right; verticalCenter: parent.verticalCenter } }
    Rectangle { visible: !root.last; height: 1; color: Theme.line; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } }
}
