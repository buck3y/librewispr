import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: root
    property var value
    property string label  // its row's title, for screen readers
    Accessible.name: label ? label + ": " + displayText : displayText
    signal picked(var value)
    textRole: "label"; valueRole: "value"
    implicitHeight: 40; implicitWidth: 260
    font.family: Theme.sans; font.pixelSize: 14
    function sync() { currentIndex = indexOfValue(value) }
    onValueChanged: sync()
    onCountChanged: sync()
    Component.onCompleted: sync()
    onActivated: picked(currentValue)
    background: Rectangle { radius: 11; color: root.hovered ? (Theme.dark ? Qt.lighter(Theme.control, 1.18) : Theme.hover) : Theme.control; border.width: 1; border.color: root.visualFocus || root.popup.visible ? Theme.ink : Theme.line }
    contentItem: Text {
        leftPadding: 14; rightPadding: 34; text: root.currentIndex < 0 ? (root.value || "Choose") : root.displayText; textFormat: Text.PlainText; font: root.font; color: Theme.ink
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    indicator: Icon { name: "down"; size: 15; color: Theme.soft; x: root.width - 28; anchors.verticalCenter: parent.verticalCenter }
    delegate: ItemDelegate {
        id: row
        required property var modelData
        required property int index
        width: ListView.view.width; height: 36
        highlighted: root.highlightedIndex === index
        background: Rectangle { radius: 8; color: row.highlighted ? Theme.hover : "transparent" }
        contentItem: Text { textFormat: Text.PlainText; text: row.modelData.label; font: root.font; color: Theme.ink; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
    }
    popup: Popup {
        y: root.height + 6; width: root.width; padding: 6
        implicitHeight: Math.min(contentItem.implicitHeight + 12, 300)
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: root.popup.visible ? root.delegateModel : null; currentIndex: root.highlightedIndex; ScrollBar.vertical: ScrollBar {} }
        background: Rectangle { radius: 13; color: Theme.raised; border.color: Theme.line }
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.ms(110) } }
    }
}
