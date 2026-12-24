import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: root
    property string icon: ""
    property string label  // for screen readers, where the words in the field don't say what it's for
    Accessible.name: label || placeholderText
    implicitHeight: 40
    leftPadding: icon ? 38 : 14; rightPadding: 14
    font.family: Theme.sans; font.pixelSize: 14
    color: Theme.ink; placeholderTextColor: Theme.faint
    selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
    selectByMouse: true
    background: Rectangle {
        radius: 11; color: Theme.well; border.width: 1
        border.color: root.activeFocus ? Theme.ink : Theme.line
        Behavior on border.color { ColorAnimation { duration: Theme.quick } }
        Icon { visible: root.icon !== ""; name: root.icon; size: 16; color: Theme.faint; x: 13; anchors.verticalCenter: parent.verticalCenter }
    }
}
