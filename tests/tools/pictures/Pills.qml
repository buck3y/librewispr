import QtQuick
import Sotto

// What the pill at the bottom of the screen looks like, state by state.
Rectangle {
    id: root
    property var pills: []       // [picture, what it means, width and height of what can be seen]
    readonly property real zoom: 2.3
    width: 1280; height: 500; radius: 28; color: Theme.dark ? "#143F39" : "#F6E7BF"
    Column {
        anchors.centerIn: parent; spacing: 30
        Repeater {
            model: [root.pills.slice(0, 3), root.pills.slice(3)]
            Row {
                required property var modelData
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 52
                Repeater {
                    model: parent.modelData
                    Column {
                        id: one
                        required property var modelData
                        spacing: 10
                        Item {
                            width: Math.max(label.implicitWidth, modelData[2] * root.zoom); height: modelData[3] * root.zoom + 8; anchors.horizontalCenter: parent.horizontalCenter
                            Image { source: one.modelData[0]; width: 461 * root.zoom; height: 340 * root.zoom; smooth: true; mipmap: true; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 8 - 12 * root.zoom } }
                        }
                        Text { id: label; anchors.horizontalCenter: parent.horizontalCenter; text: one.modelData[1]; font.family: Theme.sans; font.pixelSize: 27; color: Theme.dark ? "#C9DDD6" : "#54465F" }
                    }
                }
            }
        }
    }
}
