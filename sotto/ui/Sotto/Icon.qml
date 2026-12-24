import QtQuick
import QtQuick.Shapes

Item {
    id: root
    property string name
    property color color: Theme.ink
    property real stroke: 1.7
    property real size: 18
    readonly property var paths: ({
        x: "M18 6 6 18M6 6l12 12", check: "M20 6 9 17l-5-5", plus: "M5 12h14M12 5v14", minus: "M5 12h14", down: "M6 9l6 6 6-6", left: "M15 6l-6 6 6 6", right: "M9 6l6 6-6 6", more: "M5 12h.01M12 12h.01M19 12h.01",
        search: "M21 21l-4.3-4.3M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z",
        home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z",
        book: "M4 19V5a2 2 0 0 1 2-2h14v18H6a2 2 0 0 1 0-4h14M9 7.5h6",
        zap: "M13 2 4 14h7l-1 8 9-12h-7z", type: "M4 7V4h16v3M9 20h6M12 4v16",
        sliders: "M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6",
        wave: "M3 10v4M7.5 6v12M12 3v18M16.5 7v10M21 10v4", cpu: "M6 6h12v12H6zM10 10h4v4h-4zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4", pause: "M8 5v14M16 5v14",
        moon: "M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z",
        sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
        lock: "M7 11V8a5 5 0 0 1 10 0v3M5 11h14v10H5z",
        pen: "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4",
        copy: "M9 9h11v11H9zM5 15H4V4h11v1", send: "M21 3L10 14M21 3l-7 18-4-7-7-4z", trash: "M3 6h18M8 6V4h8v2M19 6l-1 15H6L5 6",
        notes: "M8 4H5a1 1 0 0 0-1 1v3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M4 16v3a1 1 0 0 0 1 1h3M8.5 9.5h7M8.5 14.5h4.5",
        screen: "M3 5h18v12H3zM9 21h6M12 17v4", window: "M4 4h16v16H4zM4 9h16", selection: "M4 7V4h3M10.5 4h3M17 4h3v3M20 10.5v3M20 17v3h-3M13.5 20h-3M7 20H4v-3M4 13.5v-3",
        mic: "M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v1a7 7 0 0 1-14 0v-1M12 18v4"
    })
    width: size; height: size
    Shape {
        width: 24; height: 24
        scale: root.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.color; strokeWidth: root.stroke; fillColor: "transparent"
            capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.paths[root.name] ?? "" }
        }
    }
}
