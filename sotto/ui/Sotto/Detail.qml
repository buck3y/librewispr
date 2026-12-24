import QtQuick
import QtQuick.Layouts

// The smaller words under a title. A line height adds its extra room under the last line too, which would push the pair off centre: take that away.
Text {
    Layout.fillWidth: true; Layout.bottomMargin: -Math.round(font.pixelSize * 0.36)
    textFormat: Text.PlainText; wrapMode: Text.Wrap; lineHeight: 1.3; font.family: Theme.sans; font.pixelSize: 14; color: Theme.soft
}
