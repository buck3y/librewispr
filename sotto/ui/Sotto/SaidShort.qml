import QtQuick

// The same as Said, where only the beginning is shown.
Text {
    property int size: 15
    textFormat: Text.PlainText; wrapMode: Text.Wrap; elide: Text.ElideRight; lineHeightMode: Text.FixedHeight; lineHeight: Theme.saidLine(size)
    font.family: Theme.sans; font.pixelSize: size; color: Theme.ink
}
