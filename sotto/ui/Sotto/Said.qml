import QtQuick

// Someone's own words, wherever they appear: full ink, and more room between the lines than anything around them.
TextEdit {
    id: root
    property int size: 15
    readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap
    font.family: Theme.sans; font.pixelSize: size; color: Theme.ink; selectionColor: Theme.lavender; selectedTextColor: Theme.lavenderInk
    onTextChanged: hub.spaceLines(textDocument, Theme.saidLine(size))  // QML has no line height for text that can be edited
    Component.onCompleted: hub.spaceLines(textDocument, Theme.saidLine(size))
}
