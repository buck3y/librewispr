import QtQuick
import QtQuick.Layouts
import Sotto

// Settings > Devices: the same words, snippets and styles on all of someone's devices. devices.py does the work.
ColumnLayout {
    id: root
    Layout.fillWidth: true; spacing: 0
    readonly property var s: devices.state
    property string form: ""       // what is being filled in: setup, join or recover
    property bool more: false      // the settings that are seldom needed
    readonly property string guide: "https://github.com/librewispr-org/librewispr-app/blob/main/docs/"
    readonly property var forms: ({
        setup: { text: "Your server gives out an invitation. Paste its link here, or type its address and the code.", first: "Link or address", second: "Invitation", go: "Set up" },
        join: { text: "On a device that already syncs, open Settings and choose \"Connect another device\". Paste the link it shows here, or type the address and the code.", first: "Link or address", second: "Code", go: "Join" },
        recover: { text: "For when all your devices are gone. You need the address of your server and the 12 words that you wrote down.", first: "Address", second: "The 12 words", go: "Get back in" }
    })
    onSChanged: if ((s.on || s.stage !== "") && form !== "") { form = ""; first.clear(); second.clear() }

    component Body: Text { textFormat: Text.PlainText; font.family: Theme.sans; font.pixelSize: 14; lineHeight: 1.3; color: Theme.soft; wrapMode: Text.Wrap; Layout.fillWidth: true }
    component Link: Text {
        property string to
        font.family: Theme.sans; font.pixelSize: 14; font.underline: true; color: Theme.ink
        Accessible.role: Accessible.Link; Accessible.name: text
        TapHandler { onTapped: Qt.openUrlExternally(root.guide + parent.to) }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
    component Box: Rectangle {
        default property alias inside: column.data
        Layout.fillWidth: true; Layout.topMargin: 14; implicitHeight: column.implicitHeight + 40; radius: 16; color: Theme.raised; border.color: Theme.line
        ColumnLayout { id: column; anchors { left: parent.left; right: parent.right; margins: 20; verticalCenter: parent.verticalCenter } spacing: 12 }
    }

    Text { text: "Devices"; font.family: Theme.serif; font.pixelSize: 27; color: Theme.ink; Layout.topMargin: 30; Layout.bottomMargin: 6 }

    Repeater {
        model: root.s.notices
        Rectangle {
            required property string modelData
            Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 8; implicitHeight: Math.max(note.implicitHeight, 32) + 28; radius: 14; color: Theme.lavender
            Btn { id: ok; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: "OK"; implicitHeight: 32; onClicked: devices.noticed() }
            Text { textFormat: Text.PlainText; id: note; anchors { left: parent.left; right: ok.left; margins: 16; verticalCenter: parent.verticalCenter } text: parent.modelData; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.lavenderInk }
        }
    }
    Text { textFormat: Text.PlainText; visible: root.s.error !== ""; text: root.s.error; Layout.fillWidth: true; Layout.topMargin: 2; Layout.bottomMargin: 10; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.bad; Accessible.role: Accessible.AlertMessage }

    // --- off
    ColumnLayout {
        visible: !root.s.on && root.s.stage === ""; Layout.fillWidth: true; spacing: 10
        Body { text: "Use the same words, snippets and styles on all your devices, through a server of your own. Everything is locked before it leaves this device, and the server never gets the key. Sync is new and hasn't been independently audited." }
        RowLayout { spacing: 18; Link { text: "What syncs"; to: "sync.md" } Link { text: "How to run a server"; to: "self-hosting.md" } }
        Flow {
            Layout.fillWidth: true; Layout.topMargin: 6; spacing: 8
            Btn { text: "Set up"; primary: true; onClicked: root.form = root.form === "setup" ? "" : "setup" }
            Btn { text: "Join my other devices"; onClicked: root.form = root.form === "join" ? "" : "join" }
            Btn { text: "Use the recovery phrase"; onClicked: root.form = root.form === "recover" ? "" : "recover" }
        }
        Box {
            visible: root.form !== ""
            Body { text: root.form ? root.forms[root.form].text : "" }
            Field { id: first; Layout.fillWidth: true; placeholderText: root.form ? root.forms[root.form].first : ""; onAccepted: go.clicked() }
            Field { id: second; visible: !first.text.trim().startsWith("sotto:"); Layout.fillWidth: true; placeholderText: root.form ? root.forms[root.form].second : ""; onAccepted: go.clicked() }
            Field { id: own; Layout.fillWidth: true; placeholderText: "Name of this device: " + devices.ownName; label: "Name of this device"; onAccepted: go.clicked() }
            Btn {
                id: go
                primary: true; enabled: !root.s.busy && first.text.trim() !== "" && (!second.visible || second.text.trim() !== ""); text: root.s.busy ? "One moment" : root.form ? root.forms[root.form].go : ""
                onClicked: if (enabled) { const f = root.form; f === "setup" ? devices.setUp(first.text, second.text, own.text) : f === "join" ? devices.join(first.text, second.text, own.text) : devices.recover(first.text, second.text, own.text) }
            }
        }
    }

    // --- the recovery phrase, once
    Box {
        visible: root.s.stage === "phrase"
        Text { text: "Write these 12 words down"; font.family: Theme.serif; font.pixelSize: 23; color: Theme.ink }
        Body { text: "On paper, and somewhere safe. They're the only way back if you lose all your devices, and they give access to everything. They won't be shown again, and nobody can reset them for you." + (root.s.replaces && !root.s.unwritten ? " Until you say that you have them, the old ones work." : "") }
        GridLayout {
            columns: 4; columnSpacing: 22; rowSpacing: 10; Layout.topMargin: 4; Layout.bottomMargin: 4
            Repeater {
                model: root.s.words ? root.s.words.split(" ") : []
                Row {
                    required property int index
                    required property string modelData
                    spacing: 7
                    Text { width: 20; horizontalAlignment: Text.AlignRight; text: parent.index + 1; font.family: Theme.sans; font.pixelSize: 15; color: Theme.faint }
                    Text { text: parent.modelData; font.family: Theme.sans; font.pixelSize: 15; font.weight: Font.DemiBold; color: Theme.ink }
                }
            }
        }
        Flow {
            Layout.fillWidth: true; spacing: 8
            Btn { primary: true; enabled: !root.s.busy; text: root.s.busy ? "One moment" : "I've written them down"; onClicked: devices.wordsWritten() }
            Btn { visible: root.s.replaces; enabled: !root.s.busy; text: root.s.unwritten ? "Not now" : "Keep the old ones"; onClicked: devices.dropWords() }
        }
    }

    // --- letting a device in, on both sides
    Box {
        visible: ["waiting", "check", "finishing"].includes(root.s.stage)
        RowLayout {
            visible: root.s.stage === "waiting" && !root.s.guest; Layout.fillWidth: true; spacing: 22
            Image { visible: root.s.qr !== ""; source: root.s.qr; sourceSize.width: 200; Layout.preferredWidth: 200; Layout.preferredHeight: 200; Accessible.name: "QR code for joining" }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 12
                Body { text: root.s.link ? "On the other computer, choose \"Join my other devices\" and paste the link. The picture is the same link, for a phone's camera." : "On the other device, choose \"Join my other devices\" and type this in:" }
                Text { textFormat: Text.PlainText; visible: root.s.code !== ""; text: root.s.server + "\n" + root.s.code; lineHeight: 1.4; font.family: Theme.sans; font.pixelSize: 19; font.weight: Font.DemiBold; color: Theme.ink; wrapMode: Text.Wrap; Layout.fillWidth: true }
                Body { text: "Works for 10 minutes. The link is a key to your account until then, so don't send it to anyone."; visible: root.s.link !== "" }
                Flow {
                    Layout.fillWidth: true; spacing: 8
                    Btn { visible: root.s.link !== ""; text: "Copy the link"; onClicked: hub.copy(root.s.link) }
                    Btn { text: root.s.link ? "Type a code instead" : "Show a QR code instead"; onClicked: devices.connectDevice(!root.s.link) }
                    Btn { text: "Cancel"; onClicked: devices.answer(false) }
                }
            }
        }
        Body { visible: root.s.stage === "waiting" && root.s.guest === true; text: "Looking for the other device" }
        ColumnLayout {
            visible: root.s.stage === "check" && !root.s.agreed; Layout.fillWidth: true; spacing: 12
            Body { text: "Do both devices show this number?" }
            Text { text: root.s.number; font.family: Theme.serif; font.pixelSize: 44; color: Theme.ink; Accessible.name: "Number: " + text }
            Flow {
                Layout.fillWidth: true; spacing: 8
                Btn { primary: true; text: "Yes, the same"; onClicked: devices.answer(true) }
                Btn { danger: true; text: "No"; onClicked: devices.answer(false) }
            }
        }
        Body { visible: root.s.stage === "finishing" || (root.s.stage === "check" && root.s.agreed === true); text: "Now say yes on the other device" }
        Btn { visible: root.s.stage === "finishing" || (root.s.stage === "check" && root.s.agreed === true) || (root.s.stage === "waiting" && root.s.guest === true); text: "Cancel"; onClicked: devices.answer(false) }
    }

    // --- on
    ColumnLayout {
        visible: root.s.on && root.s.stage === ""; Layout.fillWidth: true; spacing: 0
        Rectangle {
            visible: root.s.unwritten
            Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 8; implicitHeight: Math.max(reminder.implicitHeight, 32) + 28; radius: 14; color: Theme.lavender
            Btn { id: again; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: "Show me new ones"; implicitHeight: 32; enabled: !root.s.busy; onClicked: devices.newPhrase() }
            Text { textFormat: Text.PlainText; id: reminder; anchors { left: parent.left; right: again.left; margins: 16; verticalCenter: parent.verticalCenter } text: "You haven't written down your 12 words yet. Without them, nobody can get your things back if you lose your devices."; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.lavenderInk }
        }
        Repeater {
            model: root.s.devices
            SettingRow {
                id: row
                required property var modelData
                title: modelData.name + (modelData.here ? " (this one)" : "")
                detail: modelData.here ? (root.s.last ? "Last synced: " + root.s.last : "Hasn't synced yet") : modelData.seen ? "Last synced: " + modelData.seen : "Hasn't synced yet"
                Btn {
                    property bool sure: false
                    danger: !row.modelData.here; enabled: !root.s.busy; text: row.modelData.here ? "Sync now" : sure ? "Really remove" : "Remove"
                    onClicked: { if (row.modelData.here) return devices.syncNow(); if (sure) devices.remove(row.modelData.id); sure = !sure }
                }
            }
        }
        SettingRow { title: "Another device"; detail: "You'll compare a number on both."; Btn { text: "Connect another device"; enabled: !root.s.busy; onClicked: devices.connectDevice(true) } }
        SettingRow { title: "Words, snippets and styles"; detail: "With what LibreWispr has learned. Keys, microphones and other settings never leave this device."; Text { text: "Always"; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft } }
        SettingRow { title: "History"; detail: "What you dictate here goes to your devices that have this on too. Deleting something then deletes it on all of them."; Toggle { checked: root.s.history; onClicked: { devices.switch("history", checked); checked = Qt.binding(() => root.s.history) } } }
        SettingRow { title: "Recordings"; detail: "Text and notes. The sound and the pictures of slides stay on the device that recorded them."; Toggle { checked: root.s.recordings; onClicked: { devices.switch("recordings", checked); checked = Qt.binding(() => root.s.recordings) } } }
        SettingRow {
            title: "Server"; detail: root.s.server; last: !root.more
            Btn { text: root.more ? "Less" : "More"; onClicked: root.more = !root.more }
        }
        ColumnLayout {
            visible: root.more; Layout.fillWidth: true; spacing: 0
            SettingRow {
                title: "The server has moved"; detail: "Your account has to be on the new one already."
                Row { spacing: 8; Field { id: moved; width: 210; placeholderText: "New address" } Btn { text: "Change"; enabled: !root.s.busy && moved.text.trim() !== ""; onClicked: devices.move(moved.text) } }
            }
            SettingRow { title: "New recovery phrase"; detail: "If you've lost the old one, or someone may have seen it. The old one stops working."; Btn { property bool sure: false; text: sure ? "Really make a new one" : "Make a new one"; enabled: !root.s.busy; onClicked: { if (sure) devices.newPhrase(); sure = !sure } } }
            SettingRow { title: "Stop on this device"; detail: "What's here stays here. Your other devices go on."; Btn { property bool sure: false; danger: true; text: sure ? "Really stop" : "Stop"; enabled: !root.s.busy; onClicked: { if (sure) devices.stop(false); sure = !sure } } }
            SettingRow { last: true; title: "Delete everything on the server"; detail: "Sync ends on all your devices. Each keeps what it has."; Btn { property bool sure: false; danger: true; text: sure ? "Really delete" : "Delete"; enabled: !root.s.busy; onClicked: { if (sure) devices.stop(true); sure = !sure } } }
        }
        Body { Layout.topMargin: 14; font.pixelSize: 13; color: Theme.faint; text: "Sync is new and hasn't been independently audited. It's locked on your devices, and the server can see when and roughly how much, but not what." }
    }
}
