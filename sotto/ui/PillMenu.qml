import QtQuick
import Sotto

// The pill's own menu. Drawn in the pill's window, because a system menu would take the keyboard from the app being used.
Rectangle {
    id: root
    property bool on: false
    property string page: ""      // "" or "mics"
    property real lift: 30
    property bool blocked: false  // a dictation is under way
    property bool pointed: false  // the mouse is on the pill
    readonly property bool hovered: hover.hovered
    function open(which) { page = which; hub.findMicrophones(); on = true }
    function toggle() { on ? close() : open("") }
    function close() { on = false }
    onBlockedChanged: if (blocked) close()

    anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: lift }
    width: 271; height: rows.height + 12; radius: 16
    color: "#161614"; border.color: "#3DFDFCF0"
    opacity: on ? 1 : 0; visible: opacity > 0
    transform: Translate { y: root.on ? 0 : 6; Behavior on y { NumberAnimation { duration: Theme.ms(120); easing.type: Easing.OutCubic } } }
    Behavior on opacity { NumberAnimation { duration: Theme.ms(90) } }
    HoverHandler { id: hover }
    Timer { interval: 1600; running: root.on && !root.hovered && !root.pointed; onTriggered: root.close() }
    Timer { id: chosen; interval: 260; onTriggered: root.close() }

    component Choice: Item {
        id: row
        property string glyph
        property string text
        property string after         // an icon at the end
        signal picked()
        width: rows.width; height: 34
        Accessible.role: Accessible.MenuItem; Accessible.name: text; Accessible.onPressAction: picked()
        Rectangle { anchors.fill: parent; radius: 10; color: "#2C2C27"; visible: over.containsMouse }
        Icon { visible: row.glyph !== ""; name: row.glyph; size: 15; color: "#B9B7A8"; x: 11; anchors.verticalCenter: parent.verticalCenter }
        Text { x: row.glyph ? 36 : 14; width: parent.width - x - (row.after ? 34 : 12); anchors.verticalCenter: parent.verticalCenter; text: row.text; textFormat: Text.PlainText; elide: Text.ElideRight; color: "#FDFCF0"; font.family: Theme.sans; font.pixelSize: 14 }
        Icon { visible: row.after !== ""; name: row.after; size: 14; stroke: 2.2; color: row.after === "check" ? "#FFDB80" : "#8F8D80"; anchors { right: parent.right; rightMargin: 11; verticalCenter: parent.verticalCenter } }
        MouseArea { id: over; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: row.picked() }
    }
    Column {
        id: rows
        x: 6; y: 6; width: parent.width - 12
        Column {
            visible: root.page === ""; width: parent.width
            Choice { glyph: "notes"; text: capture.running ? "Stop taking notes" : "Take notes of a window"; onPicked: { root.close(); capture.choose() } }
            Choice { glyph: "pen"; text: "Fix the last one"; onPicked: { root.close(); fix.open() } }
            Choice { glyph: "copy"; text: "Paste the last one again"; onPicked: { root.close(); engine.pasteLast() } }
            Choice { glyph: "type"; text: "Type it out, key by key"; onPicked: { root.close(); engine.typeLast() } }
            Choice { glyph: "mic"; text: "Microphone"; after: "right"; onPicked: root.page = "mics" }
            Choice { glyph: "down"; text: engine.hideLabel ? "Put away (" + engine.hideLabel + ")" : "Put away"; onPicked: { root.close(); engine.togglePill() } }
            Choice { glyph: "moon"; text: "Hide for an hour"; onPicked: { root.close(); engine.hideForAnHour() } }
            Choice { glyph: "home"; text: "Open LibreWispr"; onPicked: { root.close(); hub.openWindow() } }
        }
        Column {
            visible: root.page === "mics"; width: parent.width
            Choice { glyph: "left"; text: "Microphone"; onPicked: root.page = "" }
            Rectangle { width: parent.width - 16; x: 8; height: 1; color: "#33332E" }
            ListView {
                width: parent.width; height: Math.min(contentHeight, 6 * 34); clip: true; model: hub.mics; boundsBehavior: Flickable.StopAtBounds
                delegate: Choice {
                    required property var modelData
                    text: modelData.label; after: hub.settings.mic === modelData.value ? "check" : ""
                    onPicked: { hub.set("mic", modelData.value); chosen.start() }
                }
            }
        }
    }
}
