import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Window
import Sotto

// The last text, ready to be put right, above the pill and in its look. Enter saves, Escape closes, Tab goes to the words LibreWispr wasn't sure of.
// It is a text box like any other: hold the dictation key, and what you say goes in where the cursor is.
Window {
    id: win
    objectName: "fixCard"
    width: 440; height: col.implicitHeight + 32
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Dialog
    title: "Fix the last text"
    readonly property color cream: "#FDFCF0"
    readonly property color soft: "#B9B7A8"
    property int pressed: 0      // Enter or Escape. It counts when it's let go: held a moment too long, it would repeat in the app that has the keyboard next
    property bool begun: false   // it had the keyboard

    onVisibleChanged: {
        begun = false; pressed = 0
        if (!visible) return
        fix.active = active
        edit.readOnly = false
        fix.mark(edit.textDocument)
        edit.text = fix.text
        edit.cursorPosition = edit.length
        edit.forceActiveFocus()
    }
    onActiveChanged: { fix.active = active; if (active) begun = true }
    onClosing: fix.close()
    Timer { interval: 250; running: win.visible && win.begun && !win.active && !win.pressed && edit.text === fix.text; onTriggered: fix.left() }  // someone went on with something else

    function save() { edit.readOnly = true; fix.save(edit.text) }
    Timer { interval: 1500; running: win.pressed !== 0; onTriggered: win.letGo() }  // should its coming up ever get lost
    function letGo() { pressed = 0; fix.close() }
    function go(back) {
        const from = edit.selectionStart, to = edit.selectionEnd, all = edit.selectedText === "" && to === edit.length
        let s = back ? fix.next(edit.text, from, true) : fix.next(edit.text, all ? 0 : to, false)
        if (!s.length) s = back ? fix.next(edit.text, edit.length, true) : fix.next(edit.text, 0, false)
        if (s.length) edit.select(s[0], s[1])
    }
    Connections {
        target: fix
        function onPut(words) {
            const from = edit.selectionStart, rest = edit.selectionEnd
            const said = fix.fitting(words, edit.text.slice(0, from), edit.text.slice(rest), edit.selectedText)
            edit.remove(from, rest)
            edit.insert(from, said)
            edit.cursorPosition = from + said.length
        }
    }

    component Words: Text { color: win.cream; font.family: Theme.sans; font.pixelSize: 14; textFormat: Text.PlainText }

    Rectangle {
        anchors.fill: parent; radius: 16; color: "#161614"; border.color: "#3DFDFCF0"
        MouseArea { anchors.fill: parent; onPressed: win.startSystemMove() }
        Column {
            id: col
            x: 16; y: 14; width: parent.width - 32; spacing: 10
            Item {
                width: parent.width; height: 20
                Words { x: 2; text: "Put it right"; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                AbstractButton {
                    id: shut
                    width: 26; height: 26; anchors { right: parent.right; rightMargin: -5; verticalCenter: parent.verticalCenter } focusPolicy: Qt.NoFocus; Accessible.name: "Close"
                    background: null
                    contentItem: Item { Icon { anchors.centerIn: parent; name: "x"; size: 13; stroke: 2.2; color: shut.hovered ? win.cream : "#8F8D80" } }
                    onClicked: fix.close()
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
            }
            Rectangle {
                width: parent.width; height: flick.height; radius: 11; color: "#22221E"; border.color: "#3D3D37"
                Flickable {
                    id: flick
                    width: parent.width; height: Math.min(edit.implicitHeight, 236); clip: true; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    TextArea.flickable: TextArea {
                        id: edit
                        objectName: "edit"
                        textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap; selectByMouse: true
                        font.family: Theme.sans; font.pixelSize: 16; color: win.cream
                        selectionColor: "#E6CFFB"; selectedTextColor: "#1A1A1A"
                        leftPadding: 13; rightPadding: 13; topPadding: 11; bottomPadding: 11
                        background: null
                        Accessible.name: "The last text"; Accessible.description: "Enter saves, Escape closes"
                        Keys.onPressed: e => {
                            const enter = (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !(e.modifiers & Qt.ShiftModifier)
                            if (win.pressed) e.accepted = true
                            else if (enter || e.key === Qt.Key_Escape) { e.accepted = true; if (e.isAutoRepeat) return; win.pressed = e.key; if (enter) win.save() }
                            else if (e.key === Qt.Key_Tab || e.key === Qt.Key_Backtab) { win.go(e.key === Qt.Key_Backtab); e.accepted = true }
                        }
                        Keys.onReleased: e => {
                            if (!e.isAutoRepeat && e.key === win.pressed) { e.accepted = true; win.letGo() }
                        }
                    }
                }
            }
            Item {
                width: parent.width; height: 34
                Row {
                    visible: fix.unsure > 0
                    x: 2; spacing: 7; anchors.verticalCenter: parent.verticalCenter
                    Rectangle {
                        width: tab.implicitWidth + 14; height: 22; radius: 6; color: "#262622"
                        Rectangle { width: parent.width; height: 20; radius: 6; color: "#3A3A35"; Words { id: tab; anchors.centerIn: parent; text: "Tab"; font.pixelSize: 12; font.weight: Font.DemiBold } }
                    }
                    Words { text: fix.unsure > 1 ? "goes to the words I'm not sure of" : "goes to the word I'm not sure of"; color: win.soft; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                }
                AbstractButton {
                    id: ok
                    anchors.right: parent.right; height: 34; leftPadding: 16; rightPadding: 16; focusPolicy: Qt.NoFocus; text: "Save"
                    background: Rectangle { radius: 17; color: ok.hovered ? "#F1E3FD" : "#E6CFFB"; scale: ok.pressed ? 0.96 : 1 }
                    contentItem: Words { text: ok.text; color: "#1A1A1A"; font.weight: Font.DemiBold; verticalAlignment: Text.AlignVCenter }
                    onClicked: { win.save(); fix.close() }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
            }
        }
    }
}
