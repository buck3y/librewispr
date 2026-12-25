import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

Window {
    id: win
    width: Math.min(1080, Screen.desktopAvailableWidth - 40); height: Math.min(740, Screen.desktopAvailableHeight - 40)
    minimumWidth: Math.min(820, width); minimumHeight: Math.min(560, height)
    title: "LibreWispr"
    color: "transparent"
    flags: Qt.Window | Qt.FramelessWindowHint
    property int page: 0
    onActiveChanged: if (active) hub.lookAtTheme()
    property int recording: 0
    readonly property var pages: [["home", "Home", "HomePage"], ["wave", "Recordings", "RecordingsPage"], ["book", "Dictionary", "DictionaryPage"], ["zap", "Snippets", "SnippetsPage"], ["type", "Style", "StylePage"], ["cpu", "Models", "ModelsPage"], ["sliders", "Settings", "SettingsPage"]]
    readonly property int pageCount: pages.length
    property var moment: null  // the place in a recording, or the dictation, that an answer came from: {source, n}
    function go(name) { turn(pages.findIndex(p => p[1].toLowerCase() === name)) }
    Connections {
        target: hub
        function onOpenPage(name) { win.go(name) }
        function onOpenRecording(id) { win.leave(); win.moment = null; win.recording = id; win.go("recordings") }
        function onOpenMoment(source, ref, n) { win.leave(); win.moment = { source: source, n: n }; if (source !== "history") win.recording = ref; win.go(source === "history" ? "home" : "recordings") }
    }
    readonly property bool maxed: visibility === Window.Maximized
    Binding { target: Theme; property: "dark"; value: hub.dark }
    Binding { target: Theme; property: "still"; value: hub.still }
    onPageChanged: stack.currentItemFade()

    Shortcut { sequence: "Ctrl+W"; onActivated: win.close() }
    // One step back at a time: a page undoes, clears or leaves something first, and only then does the window close.
    Shortcut {
        sequence: "Escape"
        onActivated: {
            const at = win.activeFocusItem
            if (at && at.echoMode === TextInput.Password && at.text) at.clear()  // half a key mustn't take the place of a whole one
            else if (!content.item.back()) win.close()
        }
    }
    Shortcut { sequence: "Ctrl+F"; onActivated: if (!content.item.find()) { win.turn(0); content.item.find() } }
    Shortcut { sequences: [StandardKey.Undo]; enabled: undo.on; onActivated: hub.undoDelete() }
    onVisibleChanged: hub.looking(visible, !!(content.item && content.item.edited))
    // A field saves what was typed when it's left. A page that is replaced and a window that is closed don't count as leaving, so do that first.
    function leave() { sheet.forceActiveFocus() }
    function turn(n) { leave(); page = n }
    onClosing: leave()
    Repeater { model: win.pageCount; Item { required property int index; Shortcut { sequence: "Ctrl+" + (index + 1); onActivated: win.turn(index) } } }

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
                Text { text: "LibreWispr"; font.family: Theme.serif; font.pixelSize: 29; font.weight: Font.Medium; color: Theme.ink }
            }
            Repeater {
                model: win.pages
                AbstractButton {
                    id: nav
                    required property var modelData
                    required property int index
                    readonly property bool here: win.page === index
                    Layout.fillWidth: true; implicitHeight: 40
                    onClicked: win.turn(index)
                    Keys.onReturnPressed: click()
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
                id: status
                readonly property bool starting: !hub.settings.setup_done && !hub.server.ok  // nothing is wrong yet, there's just nothing there
                readonly property string fault: starting ? hub.setup.trouble : hub.permission ? "Needs permission" : hub.server.ok ? "" : "Not ready"
                Layout.fillWidth: true; radius: 13; color: Theme.paper; border.color: Theme.line; implicitHeight: st.implicitHeight + 22
                Column {
                    id: st
                    x: 14; y: 13; width: parent.width - 28; spacing: 4
                    Row {
                        spacing: 8
                        Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter; color: status.fault ? Theme.bad : status.starting ? Theme.faint : Theme.good }
                        Text { text: status.starting ? "Setting up" : status.fault || "Ready"; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; color: Theme.ink }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.Wrap; font.family: Theme.sans; font.pixelSize: 13; lineHeight: 1.3; color: Theme.soft
                        text: status.starting ? status.fault || (hub.setup.busy ? "Downloading, " + Math.floor(hub.setup.share * 100) + "%" : "Press Download to start")
                            : !hub.server.ok ? hub.server.message
                            : (hub.settings.stt_source === "builtin" ? "Listening on this computer" : "Listening through your server")
                              + ({ "": ", with clean-up", "off": ", basic clean-up", "none": ", basic clean-up", "standby": ". Your server is away, so this computer cleans up", "unloaded": ". The clean-up model isn't loaded, so clean-up is basic" }[hub.server.clean] ?? ". Clean-up is basic: can't use the model")
                    }
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: win.turn(status.starting ? 0 : 5) }
            }
        }

        Rectangle {
            id: sheet
            anchors { left: side.right; right: parent.right; top: parent.top; bottom: parent.bottom; leftMargin: 14; topMargin: 12; rightMargin: 12; bottomMargin: 12 }
            radius: 16; color: Theme.paper; border.color: Theme.line
            MouseArea { anchors.fill: parent; onPressed: { win.leave(); win.startSystemMove() } }
            Item {
                id: stack
                anchors { fill: parent; margins: 1; topMargin: 46 }
                function currentItemFade() { fade.restart() }
                NumberAnimation { id: fade; target: stack; property: "opacity"; from: 0; to: 1; duration: Theme.ms(180); easing.type: Easing.OutCubic }
                Loader { id: content; anchors.fill: parent; source: (win.page === 0 && !hub.settings.setup_done ? "WelcomePage" : win.pages[win.page][2]) + ".qml" }
            }
            Row {
                anchors { right: parent.right; top: parent.top; margins: 9 } spacing: 2
                IconBtn { glyph: Theme.dark ? "sun" : "moon"; text: Theme.dark ? "Light mode" : "Dark mode"; onClicked: hub.set("theme", Theme.dark ? "light" : "dark") }
                IconBtn { glyph: "minus"; text: "Minimise"; onClicked: win.showMinimized() }
                IconBtn { glyph: "x"; text: "Close (LibreWispr keeps running)"; onClicked: win.close() }
            }
            Rectangle {
                id: toast
                property string message
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom }
                anchors.bottomMargin: undo.on ? 70 : 22  // both can be there
                width: toastText.width + 32; height: toastText.implicitHeight + 18; radius: 18; color: "#161614"; border.color: Theme.dark ? Theme.line : "#161614"; opacity: 0; visible: opacity > 0; transform: Translate { id: rise }
                Text { textFormat: Text.PlainText; id: toastText; anchors.centerIn: parent; width: Math.min(implicitWidth, sheet.width - 72); wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; text: toast.message; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
                SequentialAnimation {
                    id: toastAnim
                    ParallelAnimation {
                        NumberAnimation { target: toast; property: "opacity"; to: 1; duration: Theme.ms(120) }
                        NumberAnimation { target: rise; property: "y"; from: 6; to: 0; duration: Theme.ms(120); easing.type: Easing.OutCubic }
                    }
                    PauseAnimation { duration: 1300 + 40 * Math.max(0, toast.message.length - 40) }  // time to read it
                    NumberAnimation { target: toast; property: "opacity"; to: 0; duration: Theme.ms(220) }
                }
                Connections { target: hub; function onToast(m) { toast.message = m; toastAnim.restart() } }
            }
            Rectangle {  // something was deleted. As long as this stands here, it can be got back
                id: undo
                property bool on: false
                property string message
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 22 }
                width: undoRow.implicitWidth + 26; height: 40; radius: 20; color: "#161614"; border.color: Theme.dark ? Theme.line : "#161614"
                opacity: on ? 1 : 0; visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.ms(140) } }
                Accessible.role: Accessible.AlertMessage; Accessible.name: message
                Row {
                    id: undoRow
                    x: 18; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                    Text { textFormat: Text.PlainText; text: undo.message; anchors.verticalCenter: parent.verticalCenter; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
                    AbstractButton {
                        id: back
                        text: "Undo"; enabled: undo.on; padding: 0; leftPadding: 10; rightPadding: 10; height: 30; anchors.verticalCenter: parent.verticalCenter
                        focusPolicy: Qt.TabFocus; Accessible.name: "Undo"; Keys.onReturnPressed: click(); onClicked: hub.undoDelete()
                        background: Rectangle { radius: 15; color: back.hovered ? "#33332C" : "transparent"; border.width: back.visualFocus ? 2 : 0; border.color: "#FFDB80" }
                        contentItem: Text { text: back.text; font.family: Theme.sans; font.pixelSize: 14; font.weight: Font.DemiBold; color: "#FFDB80"; verticalAlignment: Text.AlignVCenter }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                    }
                }
                Connections { target: hub; function onUndoable(m) { if (m) undo.message = m; undo.on = m !== "" } }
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
