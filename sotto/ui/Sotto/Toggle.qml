import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: root
    property string label  // its row's title, for screen readers
    checkable: true
    Accessible.role: Accessible.CheckBox; Accessible.name: label
    implicitWidth: 44; implicitHeight: 26
    background: Rectangle {
        radius: 13; color: root.checked ? (Theme.dark ? Theme.good : Theme.green) : Theme.line
        border.width: root.visualFocus ? 2 : 0; border.color: Theme.ink
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        Rectangle {
            width: 20; height: 20; radius: 10; color: "#FFFFFF"; y: 3
            x: root.checked ? 21 : 3
            Behavior on x { NumberAnimation { duration: Theme.ms(180); easing.type: Easing.OutCubic } }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
