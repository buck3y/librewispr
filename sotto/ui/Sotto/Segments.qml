import QtQuick
import QtQuick.Controls.Basic

// A row of choices, one of them active. options: [{value, label}]
Rectangle {
    id: root
    property var options: []
    property string value
    property string label  // what the choice is about, for screen readers
    signal picked(string value)
    implicitWidth: row.implicitWidth + 6; implicitHeight: 40; radius: 12; color: Theme.hover
    Row {
        id: row
        x: 3; y: 3
        Repeater {
            model: root.options
            AbstractButton {
                id: seg
                required property var modelData
                readonly property bool on: root.value === modelData.value
                implicitWidth: label.implicitWidth + 32; implicitHeight: 34
                onClicked: root.picked(modelData.value)
                Keys.onReturnPressed: click()
                Accessible.role: Accessible.RadioButton; Accessible.name: root.label ? root.label + ": " + modelData.label : modelData.label
                Accessible.checked: on
                background: Rectangle {
                    radius: 9; color: seg.on ? Theme.control : "transparent"
                    border.width: seg.on || seg.visualFocus ? 1 : 0; border.color: seg.visualFocus ? Theme.ink : Theme.line
                    Behavior on color { ColorAnimation { duration: Theme.quick } }
                }
                contentItem: Text { textFormat: Text.PlainText; id: label; text: seg.modelData.label; font.family: Theme.sans; font.pixelSize: 14; font.weight: seg.on ? Font.DemiBold : Font.Medium; color: seg.on ? Theme.ink : Theme.soft; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
