import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import Sotto

// Somebody's own words, typed once and said once: in the first run with their name, later on the Dictionary page without it. What comes of it is worked out in teach.py.
ColumnLayout {
    id: root
    property bool withName: true
    readonly property var teach: hub.teach
    readonly property bool said: teach.rows.length > 0
    readonly property bool typed: others.text.trim() !== "" || withName && name.text.trim() !== teach.accountName
    readonly property bool held: teach.stage === "hearing"
    Layout.fillWidth: true; spacing: 14

    // What was wrong comes first, a line for each, and what was right after it in one.
    readonly property var lines: {
        const right = teach.rows.filter(r => r.how === "right").map(r => r.word)
        const all = teach.rows.filter(r => r.how !== "right")
        return right.length ? [...all, { word: right.length > 1 ? right.slice(0, -1).join(", ") + " and " + right[right.length - 1] : right[0], heard: "", how: "right" }] : all
    }
    signal answered()  // there's something to read
    readonly property real below: stage.y  // the fields end here
    Connections { target: root.teach; function onChanged() { if (root.teach.rows.length || root.teach.trouble) Qt.callLater(root.answered) } }

    function prepare() { teach.prepare(withName ? name.text : "", others.text) }
    function sentence(row) {
        const heard = "Heard \"" + row.heard + "\". "
        return row.how === "right" ? row.word + " came out right."
            : row.how === "sure" ? heard + "From now on it writes " + row.word + "."
            : row.how === "fits" ? heard + "It now writes " + row.word + " where the sentence fits."
            : row.how === "left" ? heard + "That is an everyday word too, so it stays. If it's wrong in a text, correct it there."
            : row.word + " wasn't understood. Hold the key and say them once more."
    }
    Binding { target: root.teach; property: "on"; value: root.visible && root.Window.active; restoreMode: Binding.RestoreNone }
    Component.onCompleted: { hub.emptyBin(); teach.begin(); prepare(); others.forceActiveFocus() }
    Component.onDestruction: teach.on = false

    component Label: Text { font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.soft }
    component Line: Text { textFormat: Text.PlainText; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 15; color: "#FDFCF0"; Layout.fillWidth: true }
    GridLayout {
        Layout.fillWidth: true; columns: root.withName && root.width > 560 ? 2 : 1; columnSpacing: 12; rowSpacing: 12
        ColumnLayout {
            visible: root.withName; spacing: 6; Layout.preferredWidth: 2; Layout.fillWidth: true
            Label { text: "Your name" }
            Field { id: name; Layout.fillWidth: true; label: "Your name"; text: root.teach.accountName; placeholderText: "First and last name"; onTextChanged: root.prepare(); onAccepted: others.forceActiveFocus() }
        }
        ColumnLayout {
            spacing: 6; Layout.preferredWidth: 3; Layout.fillWidth: true
            Label { text: root.withName ? "A few words you use often" : "Words that are often misheard" }
            Field { id: others; Layout.fillWidth: true; label: "Words, with commas in between"; placeholderText: "Names, places, products: Priya, Kubernetes"; onTextChanged: root.prepare() }
        }
    }
    Rectangle {
        id: stage
        Layout.fillWidth: true; implicitHeight: inside.implicitHeight + 52; radius: 20; color: Theme.green
        ColumnLayout {
            id: inside
            anchors { left: parent.left; right: parent.right; margins: 32; verticalCenter: parent.verticalCenter } spacing: 13
            RowLayout {
                spacing: 12
                component Big: Text { font.family: Theme.serif; font.pixelSize: 34; color: "#FDFCF0" }
                Big { text: "Hold" }
                KeyCap { held: root.held }
                Big { text: "and say"; Layout.fillWidth: true }
                Bars { visible: inside.width > 400; Layout.rightMargin: 6; count: 9; maxHeight: 30; bands: engine.bands; live: engine.live; thinking: root.teach.stage === "working"; color: "#FFDB80" }
            }
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; font.family: Theme.serif; font.pixelSize: 27; lineHeight: 1.1
                color: root.teach.words.length ? "#FFDB80" : "#C9DDD6"
                text: root.teach.words.join(", ") || "First, type a few words above."
            }
            Line { visible: !root.said && root.teach.trouble === "" && root.teach.words.length > 1; text: "One after the other, with a short pause in between."; color: "#C9DDD6" }
            Rectangle { visible: root.said || root.teach.trouble !== ""; Layout.fillWidth: true; implicitHeight: 1; color: "#2B645C" }
            Repeater {
                model: root.lines
                RowLayout {
                    id: row
                    required property var modelData
                    readonly property bool good: ["right", "sure", "fits"].includes(modelData.how)
                    Layout.fillWidth: true; spacing: 12
                    Icon { Layout.alignment: Qt.AlignTop; Layout.topMargin: 2; name: row.good ? "check" : "minus"; size: 16; stroke: 2.2; color: row.good ? "#FFDB80" : "#C9DDD6" }
                    Line { text: root.sentence(row.modelData); color: row.good ? "#FDFCF0" : "#C9DDD6" }
                }
            }
            Line { visible: text !== ""; text: root.teach.trouble }
            ColumnLayout {
                visible: root.teach.deaf; spacing: 5
                Text { text: "Microphone"; font.family: Theme.sans; font.pixelSize: 13; color: "#C9DDD6" }
                Dropdown { Layout.fillWidth: true; Layout.maximumWidth: 380; label: "Microphone"; model: hub.mics; value: hub.settings.mic; onPicked: v => { hub.set("mic", v); root.teach.findMicrophone() } }
            }
        }
    }
}
