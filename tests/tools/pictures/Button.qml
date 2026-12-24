import QtQuick
import Sotto

// A download button for the README. The same one suits light and dark pages.
Rectangle {
    id: root
    property string name
    width: 264; height: 80; radius: 20; color: Theme.green
    Column {
        anchors.centerIn: parent; spacing: 0
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Download for"; font.family: Theme.sans; font.pixelSize: 16; color: "#C9DDD6" }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: root.name; font.family: Theme.sans; font.pixelSize: 27; font.weight: Font.DemiBold; color: "#FDFCF0" }
    }
}
