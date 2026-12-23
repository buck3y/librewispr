import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

Window {
    id: win
    width: 1080; height: 740; minimumWidth: 820; minimumHeight: 560
    title: "Sotto"
    color: "transparent"
    flags: Qt.Window | Qt.FramelessWindowHint
    property int page: 0
    readonly property bool maxed: visibility === Window.Maximized
    Binding { target: Theme; property: "dark"; value: hub.settings.appearance === "dark" }
    onPageChanged: stack.currentItemFade()

    Shortcut { sequences: ["Ctrl+W", "Escape"]; onActivated: win.close() }
    Repeater { model: 5; Item { required property int index; Shortcut { sequence: "Ctrl+" + (index + 1); onActivated: win.page = index } } }

    Rectangle {
        anchors.fill: parent; color: Theme.base
        radius: win.maxed ? 0 : 14; border.width: win.maxed ? 0 : 1; border.color: Theme.dark ? "#3A3A33" : "#D9D6C3"

        // Drag anywhere that isn't a control; double-click to maximise.
        MouseArea {
            width: parent.width; height: parent.height
            onPressed: win.startSystemMove()
            onDoubleClicked: win.maxed ? win.showNormal() : win.showMaximized()
        }

        ColumnLayout {
            id: side
            x: 14; y: 20; width: 208; height: parent.height - 34; spacing: 2
            Row {
                Layout.leftMargin: 12; Layout.bottomMargin: 26; spacing: 10
                Bars { anchors.verticalCenter: parent.verticalCenter; count: 5; maxHeight: 22; color: Theme.ink; bands: [0.95, 0.6, 0.25] }
                Text { text: "Sotto"; font.family: Theme.serif; font.pixelSize: 29; font.weight: Font.Medium; color: Theme.ink }
            }
            Repeater {
                model: [["home", "Home"], ["book", "Dictionary"], ["zap", "Snippets"], ["type", "Style"], ["sliders", "Settings"]]
                AbstractButton {
                    id: nav
                    required property var modelData
                    required property int index
                    readonly property bool here: win.page === index
                    Layout.fillWidth: true; implicitHeight: 40
                    onClicked: win.page = index
                    Accessible.name: modelData[1]
                    background: Rectangle {
                        radius: 11; color: nav.here ? Theme.paper : nav.hovered ? Theme.hover : "transparent"
                        border.width: nav.here || nav.visualFocus ? 1 : 0; border.color: nav.visualFocus ? Theme.ink : Theme.line
                        Behavior on color { ColorAnimation { duration: Theme.quick } }
                    }
                    contentItem: Row {
                        leftPadding: 12; spacing: 12
                        Icon { name: nav.modelData[0]; size: 17; color: nav.here ? Theme.ink : Theme.soft; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: nav.modelData[1]; font.family: Theme.sans; font.pixelSize: 15; font.weight: nav.here ? Font.DemiBold : Font.Medium; color: nav.here ? Theme.ink : Theme.soft; anchors.verticalCenter: parent.verticalCenter }
                    }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
            }
            Item { Layout.fillHeight: true }
            Rectangle {
                Layout.fillWidth: true; radius: 13; color: Theme.paper; border.color: Theme.line; implicitHeight: st.implicitHeight + 26
                Column {
                    id: st
                    x: 14; y: 13; width: parent.width - 28; spacing: 4
                    Row {
                        spacing: 8
                        Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter; color: hub.server.ok ? Theme.good : Theme.bad }
                        Text { text: hub.server.ok ? "Connected" : "Not connected"; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; color: Theme.ink }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 13; lineHeight: 1.3; color: Theme.soft
                        text: !hub.server.ok ? hub.server.message
                            : !hub.settings.cleanup || !hub.settings.llm_model ? "Transcribing without clean-up"
                            : hub.server.llm ? "Speech and clean-up run on your server" : "Clean-up model isn't loaded. Using basic clean-up"
                    }
                }
            }
        }

        Rectangle {
            id: sheet
            anchors { left: side.right; right: parent.right; top: parent.top; bottom: parent.bottom; leftMargin: 14; topMargin: 12; rightMargin: 12; bottomMargin: 12 }
            radius: 16; color: Theme.paper; border.color: Theme.line
            MouseArea { anchors.fill: parent; onPressed: { win.contentItem.forceActiveFocus(); win.startSystemMove() } }
            Item {
                id: stack
                anchors { fill: parent; margins: 1; topMargin: 30 }
                function currentItemFade() { fade.restart() }
                NumberAnimation { id: fade; target: stack; property: "opacity"; from: 0; to: 1; duration: 180; easing.type: Easing.OutCubic }
                Loader { anchors.fill: parent; source: ["HomePage.qml", "DictionaryPage.qml", "SnippetsPage.qml", "StylePage.qml", "SettingsPage.qml"][win.page] }
            }
            Row {
                anchors { right: parent.right; top: parent.top; margins: 9 } spacing: 2
                IconBtn { glyph: "minus"; text: "Minimise"; onClicked: win.showMinimized() }
                IconBtn { glyph: "x"; text: "Close (Sotto keeps running)"; onClicked: win.close() }
            }
            Rectangle {
                id: toast
                property string message
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 22 }
                width: toastText.implicitWidth + 32; height: 36; radius: 18; color: "#161614"; opacity: 0; visible: opacity > 0
                Text { id: toastText; anchors.centerIn: parent; text: toast.message; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
                SequentialAnimation {
                    id: toastAnim
                    NumberAnimation { target: toast; property: "opacity"; to: 1; duration: 120 }
                    PauseAnimation { duration: 1300 }
                    NumberAnimation { target: toast; property: "opacity"; to: 0; duration: 220 }
                }
                Connections { target: hub; function onToast(m) { toast.message = m; toastAnim.restart() } }
            }
        }
    }

    // Resize handles
    Repeater {
        model: win.maxed ? [] : [[Qt.LeftEdge, Qt.SizeHorCursor], [Qt.RightEdge, Qt.SizeHorCursor], [Qt.BottomEdge, Qt.SizeVerCursor], [Qt.TopEdge, Qt.SizeVerCursor], [Qt.RightEdge | Qt.BottomEdge, Qt.SizeFDiagCursor], [Qt.LeftEdge | Qt.BottomEdge, Qt.SizeBDiagCursor]]
        MouseArea {
            required property var modelData
            readonly property int e: modelData[0]
            readonly property bool corner: (e & Qt.BottomEdge) && (e & (Qt.LeftEdge | Qt.RightEdge))
            width: corner ? 14 : e & (Qt.LeftEdge | Qt.RightEdge) ? 5 : win.width - 28
            height: corner ? 14 : e & (Qt.TopEdge | Qt.BottomEdge) ? 5 : win.height - 28
            x: e & Qt.RightEdge ? win.width - width : e & Qt.LeftEdge ? 0 : 14
            y: e & Qt.BottomEdge ? win.height - height : e & Qt.TopEdge ? 0 : 14
            cursorShape: modelData[1]
            onPressed: win.startSystemResize(e)
        }
    }
}
