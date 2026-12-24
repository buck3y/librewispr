import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: root
    property string label  // its row's title, for screen readers
    checkable: true
    Accessible.role: Accessible.CheckBox; Accessible.name: label
    implicitWidth: 44; implicitHeight: 26
    background: Rectangle {
        radius: 13; color: !root.checked ? "transparent" : Theme.dark ? Theme.good : Theme.green
        border.width: root.visualFocus ? 2 : root.checked ? 0 : 1.5; border.color: root.visualFocus ? Theme.ink : Theme.faint
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        Rectangle {
            width: root.checked ? 20 : 16; height: width; radius: width / 2; anchors.verticalCenter: parent.verticalCenter
            color: !root.checked ? Theme.faint : Theme.dark ? "#161613" : "#FFFFFF"
            x: root.checked ? 21 : 5
            Behavior on x { NumberAnimation { duration: Theme.ms(180); easing.type: Easing.OutCubic } }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
