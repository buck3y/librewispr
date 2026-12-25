import QtQuick

// The dictation key, as it looks on a keyboard. It goes down while it's held.
Rectangle {
    id: root
    property bool held: false
    implicitWidth: cap.implicitWidth + 30; implicitHeight: 42; radius: 11; color: "#08302B"
    Rectangle {
        width: parent.width; height: parent.height - 4; radius: 11; y: root.held ? 4 : 0
        color: root.held ? "#FFDB80" : "#FDFCF0"
        Behavior on y { NumberAnimation { duration: Theme.ms(60) } }
        Behavior on color { ColorAnimation { duration: Theme.ms(80) } }
        Text { id: cap; anchors.centerIn: parent; text: engine.hotkeyLabel; font.family: Theme.sans; font.pixelSize: 16; font.weight: Font.DemiBold; color: "#1A1A1A" }
    }
}
