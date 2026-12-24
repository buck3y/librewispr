import QtQuick
import QtQuick.Layouts

// What a list says when there's nothing in it.
ColumnLayout {
    property string text
    property string detail
    Layout.fillWidth: true; Layout.topMargin: 34; spacing: 6
    Text { Layout.fillWidth: true; text: parent.text; textFormat: Text.PlainText; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink }
    Text { textFormat: Text.PlainText; visible: text !== ""; Layout.fillWidth: true; text: parent.detail; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft }
}
