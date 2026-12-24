import QtQuick
import QtQuick.Layouts

// Address, key and model for one job. which: "stt" (speech) or "llm" (clean-up).
ColumnLayout {
    id: root
    property string which
    property var providers: []
    property bool cloud: false
    readonly property var s: hub.settings
    readonly property string url: s[which + "_url"]
    readonly property var current: providers.find(p => p.url === url) ?? null
    readonly property var names: hub.lists[which].length ? hub.lists[which] : (current ? current.models : [])
    spacing: 14
    function save(values) {
        const out = {}
        for (const k in values) out[which + "_" + k] = values[k]
        if (which === "stt") out.stt_source = "server"; else { out.cleanup = true; out.llm_source = "server" }
        hub.configure(out)
    }
    onUrlChanged: hub.listModels(which)
    Component.onCompleted: hub.listModels(which)
    component Label: Text { font.family: Theme.sans; font.pixelSize: 13; font.weight: Font.DemiBold; color: Theme.soft }

    Flow {
        visible: root.cloud; Layout.fillWidth: true; spacing: 8
        Repeater {
            model: root.providers
            Btn {
                required property var modelData
                text: modelData.name; primary: root.url === modelData.url
                onClicked: if (root.url !== modelData.url) root.save({ url: modelData.url, key: "", model: modelData.models[0] ?? "" })
            }
        }
    }
    ColumnLayout {
        visible: !root.cloud; spacing: 6; Layout.fillWidth: true
        Label { text: "Address" }
        Field { Layout.fillWidth: true; text: root.cloud ? "" : root.url; label: "Address"; placeholderText: "http://localhost:8080/v1"; onEditingFinished: if (!root.cloud && text.trim() !== root.url) root.save({ url: text.trim() }) }
    }
    ColumnLayout {
        visible: !root.cloud || root.current !== null; spacing: 6; Layout.fillWidth: true
        Label { text: root.cloud ? "API key" : "API key, if it needs one" }
        Field {
            Layout.fillWidth: true; label: "API key"; echoMode: TextInput.Password; placeholderText: root.s["has_" + root.which + "_key"] ? "Saved. Paste a new one to replace it" : "Paste your key"
            onEditingFinished: if (text.trim()) { root.save({ key: text.trim() }); clear(); hub.listModels(root.which) }
        }
        Text { visible: root.cloud && root.current; text: "Get one at " + (root.current ? root.current.note : ""); font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
    }
    ColumnLayout {
        visible: !root.cloud || root.current !== null; spacing: 6; Layout.fillWidth: true
        Label { text: "Model" }
        ModelField { Layout.fillWidth: true; label: "Model"; value: root.s[root.which + "_model"]; options: root.names; placeholderText: "Model name"; onPicked: v => root.save({ model: v }) }
        Text { textFormat: Text.PlainText; visible: hub.lists[root.which + "_error"] !== "" && root.url !== "" && (!root.cloud || root.s["has_" + root.which + "_key"]); text: hub.lists[root.which + "_error"]; font.family: Theme.sans; font.pixelSize: 13; color: Theme.faint }
    }
}
