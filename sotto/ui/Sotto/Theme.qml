pragma Singleton
import QtQuick

QtObject {
    property bool dark: false
    readonly property color base: dark ? "#161613" : "#F7F5E4"
    readonly property color paper: dark ? "#1E1E1A" : "#FFFEF6"
    readonly property color raised: dark ? "#292923" : "#FFFFFF"
    readonly property color control: dark ? "#3A3A31" : "#FFFFFF"  // buttons and the chosen option, a step above a card
    readonly property color well: dark ? "#191916" : "#FFFFFF"     // text boxes, a step below it
    readonly property color hover: dark ? "#30302A" : "#F3F0DE"
    readonly property color line: dark ? "#3E3E35" : "#E8E5D3"
    readonly property color ink: dark ? "#F4F2E3" : "#1A1A1A"
    readonly property color soft: dark ? "#B8B6A6" : "#5F5D52"
    readonly property color faint: dark ? "#9C9A8B" : "#717062"
    readonly property color accent: dark ? "#F2B93B" : "#FFDB80"
    readonly property color accentInk: "#1A1A1A"
    readonly property color green: "#0F4A43"
    readonly property color good: dark ? "#6CC3A0" : "#227455"
    readonly property color bad: dark ? "#F08A72" : "#B93F28"
    readonly property string sans: "Figtree"
    readonly property string serif: "EB Garamond"
    property bool still: false      // this computer has been asked for less movement
    function ms(n) { return still ? 0 : n }  // how long a movement takes
    function dim(hovered) { return hovered && !dark ? soft : faint }  // the quietest text, which needs more ink on a light row's plate
    function saidLine(size) { return ({ 14: 20, 15: 22, 16: 25 })[size] }  // the line height of people's own words
    readonly property int quick: ms(140)
    property real binned: 0         // when a row was last deleted, see Bin.qml
}
