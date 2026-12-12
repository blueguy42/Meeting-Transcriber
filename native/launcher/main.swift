// Native stub for MeetingTranscriber.app. It starts the Python app as a child process,
// so macOS attributes Microphone / Screen Recording permissions to this app
// (a stable identity) instead of to Terminal or a bare Python binary.
//
// The app is self-contained: its Python environment (with the app installed in it) is
// Contents/Resources/venv, so it needs nothing from the folder it was built in and keeps working when moved.
// The Python side finds the helper (Resources/sck-audio) and the tools' PATH itself.
//
// Notifications: the Python app runs as Python.app, so it hands them to this process (the one macOS knows as Meeting
// Transcriber), one JSON line each on its stdout: {"notification": {"title", "body", "folder"?}}. Everything else on
// stdout goes to the log, as before. They are shown with UNUserNotificationCenter, under the app's own name and icon;
// clicking one that has a folder (a meeting's) shows that folder in Finder.

import AppKit
import Foundation
import UserNotifications

var sigSources: [DispatchSourceSignal] = []

// Keep a log: a crash at startup otherwise just makes the floating bar vanish. Opened first, so that even a broken
// bundle leaves a line in it.
let logDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs")
let logURL = logDir.appendingPathComponent("MeetingTranscriber.log")
try? FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
// Keep one previous log (MeetingTranscriber.log.1) once this one passes 5 MB, so it never grows without bound.
if let size = (try? FileManager.default.attributesOfItem(atPath: logURL.path))?[.size] as? Int, size > 5_000_000 {
    let old = logDir.appendingPathComponent("MeetingTranscriber.log.1")
    try? FileManager.default.removeItem(at: old)
    try? FileManager.default.moveItem(at: logURL, to: old)
}
if !FileManager.default.fileExists(atPath: logURL.path) {
    FileManager.default.createFile(atPath: logURL.path, contents: nil)
}
let log = try? FileHandle(forWritingTo: logURL)
log?.seekToEndOfFile()

func note(_ line: String, level: String = "ERROR  ") {
    let stamp = ISO8601DateFormatter.string(from: Date(), timeZone: .current, formatOptions: [.withInternetDateTime])
    log?.write(Data("\(stamp) \(level) [launcher] \(line)\n".utf8))
    FileHandle.standardError.write(Data("\(line)\n".utf8))
}

/// Say what is wrong in a dialog (an app with no window would otherwise just not appear), then quit.
func broken(_ problem: String, _ detail: String) -> Never {
    note("\(problem) \(detail)")
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    app.activate(ignoringOtherApps: true)
    let alert = NSAlert()
    alert.alertStyle = .critical
    alert.messageText = problem
    alert.informativeText = detail + "\n\nTo repair it, build the app again: in the project folder, run ./scripts/build_app.sh."
        + "\nDetails are in ~/Library/Logs/MeetingTranscriber.log."
    alert.addButton(withTitle: "Quit")
    alert.runModal()
    exit(1)
}

guard let res = Bundle.main.resourceURL else {
    broken("Meeting Transcriber is damaged.", "Its Resources folder cannot be found.")
}
let python = res.appendingPathComponent("venv/bin/python")
guard FileManager.default.isExecutableFile(atPath: python.path) else {
    broken("Meeting Transcriber is damaged.", "Its Python environment is missing (\(python.path)).")
}

let p = Process()
p.executableURL = python
p.arguments = ["-m", "meeting_transcriber"]
p.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
var env = ProcessInfo.processInfo.environment
env["PYTHONDONTWRITEBYTECODE"] = "1"  // everything is compiled when the app is built; never write into the signed bundle
env["MT_NOTIFICATIONS"] = "launcher"  // (desktop/macos.py: notifications come here)
p.environment = env
if let log {
    p.standardError = log
}

struct Note: Decodable {
    struct Fields: Decodable { let title: String; let body: String; let folder: String? }
    let notification: Fields
}

/// Shows notifications while the app is in front too (it has no windows of its own, so it often is).
final class Presenter: NSObject, UNUserNotificationCenterDelegate {
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner, .list])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler done: @escaping () -> Void) {
        if response.actionIdentifier == UNNotificationDefaultActionIdentifier,
           let folder = response.notification.request.content.userInfo["folder"] as? String {
            DispatchQueue.main.async { showFolder(folder) }
        }
        done()
    }
}

/// Opens a meeting folder in Finder (Finder brings its window forward if it is already open). A folder that was renamed
/// since, when its summary gave it a title, is found by the date and time it starts with.
func showFolder(_ path: String) {
    let files = FileManager.default
    var folder = URL(fileURLWithPath: path, isDirectory: true)
    if !files.fileExists(atPath: folder.path) {
        let parent = folder.deletingLastPathComponent()
        let renamed = (try? files.contentsOfDirectory(atPath: parent.path))?.first { $0.hasPrefix(folder.lastPathComponent + " - ") }
        folder = renamed.map { parent.appendingPathComponent($0, isDirectory: true) } ?? parent
    }
    NSWorkspace.shared.open(folder)
}
let presenter = Presenter()

/// Whether macOS lets the app show notifications: asked on the first one (macOS asks you once and remembers). What
/// arrives while it is asking waits for the answer. Only touched on the main queue.
enum Permission { case unknown, asking, granted, refused }
var permission = Permission.unknown
var waiting: [Note.Fields] = []

@Sendable func post(_ n: Note.Fields) {  // (touches no shared state)
    let content = UNMutableNotificationContent()
    content.title = n.title
    content.body = n.body
    if let folder = n.folder { content.userInfo = ["folder": folder] }
    UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)) { error in
        if let error { note("Could not show a notification: \(error.localizedDescription)") }
    }
}

func show(_ n: Note.Fields) {
    switch permission {
    case .granted: post(n)
    case .refused: return  // (said once in the log)
    case .asking: waiting.append(n)
    case .unknown:
        permission = .asking
        waiting.append(n)
        let center = UNUserNotificationCenter.current()
        center.requestAuthorization(options: [.alert]) { granted, error in
            DispatchQueue.main.async {
                permission = granted ? .granted : .refused
                if granted {
                    for n in waiting { post(n) }
                } else {
                    note("Notifications are not allowed for Meeting Transcriber (System Settings > Notifications)"
                         + (error.map { ": \($0.localizedDescription)" } ?? ""), level: "WARNING")
                }
                waiting.removeAll()
            }
        }
    }
}

// The app's stdout: notification lines are shown, anything else is logged as it was before.
let out = Pipe()
p.standardOutput = out
var pending = Data()  // a line not finished yet (only touched on `lines`)
var ended = false
let lines = DispatchQueue(label: "stdout")
let drained = DispatchSemaphore(value: 0)  // signalled once everything the app wrote has been handled
out.fileHandleForReading.readabilityHandler = { handle in
    let chunk = handle.availableData
    lines.async {
        if ended { return }
        if chunk.isEmpty {  // the app (and everything it started) closed its stdout
            ended = true
            handle.readabilityHandler = nil
            if !pending.isEmpty { log?.write(pending + Data([0x0A])) }
            pending.removeAll()
            drained.signal()
            return
        }
        pending.append(chunk)
        while let nl = pending.firstIndex(of: 0x0A) {
            let line = pending.subdata(in: pending.startIndex..<nl)
            pending.removeSubrange(pending.startIndex...nl)
            if let n = try? JSONDecoder().decode(Note.self, from: line) {
                DispatchQueue.main.async { show(n.notification) }
            } else {
                log?.write(line + Data([0x0A]))
            }
        }
    }
}

for sig in [SIGTERM, SIGINT] {
    signal(sig, SIG_IGN)
    let s = DispatchSource.makeSignalSource(signal: sig, queue: .main)
    s.setEventHandler { p.terminate() }
    s.resume()
    sigSources.append(s)
}

// A Python that fails within its first seconds did not start: usually a broken environment (a missing package, or the
// Python it was built with removed). Say so instead of vanishing. Later exits are the app's own and pass through.
let started = Date()
p.terminationHandler = { proc in
    let status = proc.terminationStatus
    // Hand on what it wrote last before going (a child it left running may keep stdout open: not longer than 2 s).
    _ = drained.wait(timeout: .now() + 2)
    DispatchQueue.main.sync {}  // notifications already handed to the main queue are posted first
    if proc.terminationReason == .exit && status != 0 && Date().timeIntervalSince(started) < 10 {
        DispatchQueue.main.async {
            broken("Meeting Transcriber could not start.", "Its Python stopped with exit code \(status) while starting.")
        }
        return
    }
    exit(status)
}
do { try p.run() } catch {
    broken("Meeting Transcriber could not start.", "Its Python could not be run: \(error.localizedDescription)")
}

/// A click on a notification reaches the app through its application object; being asked to quit stops the Python app,
/// whose exit ends this process (see the termination handler).
final class Delegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if !p.isRunning { return .terminateNow }
        p.terminate()
        return .terminateLater
    }
}
let application = NSApplication.shared
let delegate = Delegate()
application.delegate = delegate
application.setActivationPolicy(.accessory)
UNUserNotificationCenter.current().delegate = presenter  // set before launch ends, or a click that started the app is lost
application.run()
