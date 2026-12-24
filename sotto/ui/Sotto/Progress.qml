import QtQuick

Rectangle {
    id: root
    property real value: 0
    implicitHeight: 6; radius: 3; color: Theme.line
    Rectangle { height: parent.height; radius: 3; color: Theme.dark ? Theme.good : Theme.green; width: Math.max(6, root.width * Math.min(1, root.value)); Behavior on width { NumberAnimation { duration: Theme.ms(250) } } }
}
