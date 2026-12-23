pragma Singleton
import QtQuick

QtObject {
    property bool dark: false
    readonly property color base: dark ? "#161613" : "#F7F5E4"
    readonly property color paper: dark ? "#1E1E1A" : "#FFFEF6"
    readonly property color raised: dark ? "#292923" : "#FFFFFF"
    readonly property color hover: dark ? "#38382F" : "#F3F0DE"
    readonly property color line: dark ? "#34342D" : "#E8E5D3"
    readonly property color ink: dark ? "#F4F2E3" : "#1A1A1A"
    readonly property color soft: dark ? "#A9A797" : "#6A685C"
    readonly property color faint: dark ? "#7F7D70" : "#8C8A7B"
    readonly property color lavender: dark ? "#C9A9EE" : "#E6CFFB"
    readonly property color lavenderInk: "#1A1A1A"
    readonly property color green: "#0F4A43"
    readonly property color good: dark ? "#6CC3A0" : "#2E8B67"
    readonly property color bad: dark ? "#F08A72" : "#C2452D"
    readonly property string sans: "Figtree"
    readonly property string serif: "EB Garamond"
    readonly property int quick: 140
}
