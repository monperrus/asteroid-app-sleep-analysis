/*
 * Sleep — start, watch and stop the overnight recording on AsteroidOS.
 *
 * The app holds no sensor. It writes one word to a command file, which the
 * system unit sleep-control.path turns into `systemctl start|stop
 * sleep-recorder.service`, and it polls the 3-line status file the collector
 * publishes (collect_sensors.py, class Status):
 *
 *     running|stopped STARTED UPDATED [REASON]
 *     movement N
 *     heart_rate N BPM
 *
 * The collector rewrites the file at most every 30 s, so the duration ticks
 * locally from STARTED; a file that stops advancing is reported as stalled.
 * START fires on touch-down; STOP needs a one-second hold, as in Runner.
 * Conventions from the watch repo's qml.md: Dims-based sizing, a fullscreen
 * Window so the root is the real 390x390.
 */
import QtQuick
import QtQuick.Window
import org.asteroid.controls

Window {
    id: root
    visible: true
    visibility: Window.FullScreen

    Application {
        id: app
        anchors.fill: parent
        centerColor: running ? "#1E2B4A" : "#314764"
        outerColor: "#07111E"

        Behavior on centerColor { ColorAnimation { duration: 400 } }

        // Installed at ~/.local/share/qml-apps/sleep.qml: the recorder's state
        // directory is ~/.local/state/sleep-recorder.
        readonly property string stateDir: "" + Qt.resolvedUrl("../../state/sleep-recorder")
        readonly property string statusFile: stateDir + "/status"
        readonly property string commandFile: stateDir + "/command"
        // The status file is rewritten every 30 s while the recorder runs.
        readonly property int staleS: 180
        // A start runs the unit's ExecStartPre steps (sensorfwd, radios off)
        // before the collector writes "running".
        readonly property int commandHoldS: 25

        property bool known: false       // a status file was read
        property bool running: false
        property bool starting: false
        property bool stopping: false
        property double startedAt: 0
        property double updatedAt: 0
        property string reason: ""
        property int movement: 0
        property int heartRate: 0
        property int bpm: 0
        property double nowSec: Date.now() / 1000
        property double commandUntil: 0
        property double hintUntil: 0
        property string errorText: ""
        // The tap that opened the tile must not start a recording.
        property bool armed: false

        property var buzz: null
        Component.onCompleted: {
            try {
                buzz = Qt.createQmlObject('import Nemo.Ngf; NonGraphicalFeedback { event: "press" }', app)
            } catch (error) {
                console.warn("no haptic feedback", error)
            }
        }

        Timer { interval: 700; running: true; onTriggered: app.armed = true }

        Timer {
            interval: 1000
            running: true
            repeat: true
            triggeredOnStart: true
            onTriggered: { app.nowSec = Date.now() / 1000; app.poll() }
        }

        readonly property bool stalled: running && nowSec - updatedAt > staleS
        readonly property int elapsed: startedAt > 0
                                       ? Math.max(0, Math.floor((running ? nowSec : updatedAt) - startedAt))
                                       : 0

        function two(n) { return n < 10 ? "0" + n : "" + n }
        function clock(s) {
            return Math.floor(s / 3600) + ":" + two(Math.floor((s % 3600) / 60)) + ":" + two(s % 60)
        }
        function count(n) {
            return n >= 10000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1) + "k" : "" + n
        }
        function reasonText(r) {
            if (r === "battery") return "stopped: low battery"
            if (r === "charger") return "stopped: on the charger"
            if (r === "done") return "finished (10 h)"
            if (r === "user") return "stopped"
            if (r === "error") return "stopped by an error"
            return "stopped"
        }
        function stateText() {
            if (nowSec < hintUntil) return "hold to stop"
            if (starting) return "starting\u2026"
            if (stopping) return "stopping\u2026"
            if (stalled) return "no data for " + Math.floor((nowSec - updatedAt) / 60) + " min"
            if (running) return "recording \u00b7 Wi-Fi + BT off"
            return known ? reasonText(reason) : "ready"
        }

        function poll() {
            var request = new XMLHttpRequest()
            request.onreadystatechange = function() {
                if (request.readyState !== XMLHttpRequest.DONE)
                    return
                var lines = ("" + request.responseText).split("\n")
                if (lines.length < 3 || lines[0] === "")
                    return
                var head = lines[0].split(" ")
                var isRunning = head[0] === "running"
                if (app.nowSec < app.commandUntil && isRunning !== (app.starting || (app.running && !app.stopping)))
                    return   // a start/stop is still in flight
                if (app.commandUntil > 0 && app.nowSec >= app.commandUntil) {
                    if (app.starting && !isRunning) app.errorText = "did not start"
                    if (app.stopping && isRunning) app.errorText = "did not stop"
                }
                app.commandUntil = 0
                app.starting = false
                app.stopping = false
                app.known = true
                app.running = isRunning
                app.startedAt = parseFloat(head[1]) || 0
                app.updatedAt = parseFloat(head[2]) || 0
                app.reason = head.length > 3 ? head[3] : ""
                app.movement = parseInt(lines[1].split(" ")[1]) || 0
                var hr = lines[2].split(" ")
                app.heartRate = parseInt(hr[1]) || 0
                app.bpm = hr[2] === "-" ? 0 : (parseInt(hr[2]) || 0)
                if (isRunning) app.errorText = ""
            }
            request.open("GET", statusFile + "?t=" + Date.now())
            request.send()
        }

        function send(command) {
            var request = new XMLHttpRequest()
            request.onreadystatechange = function() {
                if (request.readyState === XMLHttpRequest.DONE && request.status >= 400) {
                    app.errorText = "cannot write command"
                    app.starting = false
                    app.stopping = false
                }
            }
            // Needs QML_XHR_ALLOW_FILE_WRITE=1 (qml-run-sleep sets it).
            request.open("PUT", commandFile)
            request.send(command + " " + Math.floor(Date.now() / 1000) + "\n")
            nowSec = Date.now() / 1000
            commandUntil = nowSec + commandHoldS
            errorText = ""
        }

        function start() {
            starting = true
            if (buzz) buzz.play()
            send("start")
        }
        function stop() {
            stopping = true
            if (buzz) buzz.play()
            send("stop")
        }

        Column {
            anchors.horizontalCenter: parent.horizontalCenter
            y: Dims.h(9)
            width: Dims.w(78)
            spacing: Dims.h(1)

            Label {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: app.clock(app.elapsed)
                font.pixelSize: Dims.l(17)
                font.styleName: "Medium"
                opacity: app.running && !app.stalled ? 1.0 : 0.6
            }
            Label {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: app.stateText()
                font.pixelSize: Dims.l(5.5)
                color: app.stalled || app.errorText !== "" ? "#FF4B3E"
                                                            : app.running ? "#8FB8FF" : "#B8B8B8"
            }

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: Dims.w(9)
                visible: app.known || app.running

                Column {
                    Label {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: app.count(app.movement)
                        font.pixelSize: Dims.l(10)
                    }
                    Label {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: "movement"
                        font.pixelSize: Dims.l(4.5)
                        color: "#B8B8B8"
                    }
                }
                Column {
                    Label {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: app.count(app.heartRate)
                        font.pixelSize: Dims.l(10)
                    }
                    Label {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: app.bpm > 0 ? "pulse \u00b7 " + app.bpm : "pulse"
                        font.pixelSize: Dims.l(4.5)
                        color: app.bpm > 0 && app.running ? "#FF4B3E" : "#B8B8B8"
                    }
                }
            }

            Label {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: app.errorText
                visible: app.errorText !== ""
                wrapMode: Text.Wrap
                font.pixelSize: Dims.l(5)
                color: "#FF4B3E"
            }
        }

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Dims.h(6)
            width: Dims.w(46)
            height: Dims.h(15)
            radius: height / 2
            color: app.starting || app.stopping ? "#C98A1B"
                 : app.running ? (tap.pressed ? "#8E2C22" : "#B3382C") : "#3F5FA8"
            opacity: app.armed ? 1.0 : 0.5
            Behavior on color { ColorAnimation { duration: 120 } }

            SequentialAnimation on scale {
                running: app.starting || app.stopping
                loops: Animation.Infinite
                alwaysRunToEnd: true
                NumberAnimation { to: 1.08; duration: 300; easing.type: Easing.OutQuad }
                NumberAnimation { to: 1.0; duration: 300; easing.type: Easing.InQuad }
            }

            Label {
                anchors.centerIn: parent
                text: app.starting ? "STARTING" : app.stopping ? "STOPPING"
                    : app.running ? (tap.pressed ? "HOLD" : "STOP") : "START"
                font.pixelSize: Dims.l(8)
                font.styleName: "Medium"
                color: "white"
            }

            MouseArea {
                id: tap
                anchors.fill: parent
                enabled: app.armed && !app.starting && !app.stopping
                pressAndHoldInterval: 1000
                property bool spent: false

                onPressed: {
                    spent = false
                    if (!app.running) {
                        spent = true
                        app.start()
                    }
                }
                onPressAndHold: {
                    if (spent || !app.running)
                        return
                    spent = true
                    app.stop()
                }
                onClicked: {
                    if (!spent && app.running)
                        app.hintUntil = app.nowSec + 2
                }
            }
        }
    }
}
