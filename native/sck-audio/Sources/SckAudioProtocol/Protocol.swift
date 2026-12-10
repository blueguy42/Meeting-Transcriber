// The line protocol between sck-audio and the app, without any capture code, so it can be tested on its own.
// The Python side is src/meeting_transcriber/platforms/helper_protocol.py; the two must stay in step.

/// The newest protocol version this helper speaks. Version 2 added HELLO and the MUTED / UNMUTED answers.
public let protocolVersion = 2

/// `sck-audio <output.wav> [--muted]`
public struct Arguments: Equatable, Sendable {
    public let output: String
    public let muted: Bool

    /// The command-line arguments (without the program name), or nil when they are not a valid call.
    public init?(_ args: [String]) {
        switch args.count {
        case 1 where !args[0].isEmpty && args[0] != "--muted":
            output = args[0]
            muted = false
        case 2 where !args[0].isEmpty && args[0] != "--muted" && args[1] == "--muted":
            output = args[0]
            muted = true
        default:
            return nil
        }
    }

    public static let usage = "usage: sck-audio <output.wav> [--muted]\n"
}

/// A command read from stdin, one per line.
public enum Command: String, Equatable, Sendable {
    case mute = "MUTE"
    case unmute = "UNMUTE"

    /// The line that confirms the command was applied.
    public var answer: Reply { self == .mute ? .muted : .unmuted }
}

/// A line the helper writes to stdout.
public enum Reply: Equatable, Sendable {
    case hello(Int)
    case muted
    case unmuted
    case first(Double)
    case error(String)
    case restarted

    public var line: String {
        switch self {
        case .hello(let version): return "HELLO \(version)"
        case .muted: return "MUTED"
        case .unmuted: return "UNMUTED"
        case .first(let at): return "FIRST \(at)"
        case .error(let message): return "ERROR \(message)"
        case .restarted: return "RESTARTED"
        }
    }
}

/// Turns what arrives on stdin into commands. Input comes in pieces of any size: a piece may end in the middle of a line,
/// which is kept until the rest arrives. Unknown lines are ignored (a newer app may send more than this helper knows).
public struct CommandReader: Sendable {
    private var partial: [UInt8] = []

    public init() {}

    public mutating func feed(_ bytes: [UInt8]) -> [Command] {
        var commands: [Command] = []
        for byte in bytes {
            if byte == 0x0A || byte == 0x0D {  // \n or \r ends a line
                if let command = Self.command(partial) { commands.append(command) }
                partial.removeAll(keepingCapacity: true)
            } else if partial.count < 256 {  // (a line longer than any command is not one: its end is dropped)
                partial.append(byte)
            }
        }
        return commands
    }

    private static func command(_ line: [UInt8]) -> Command? {
        let text = String(decoding: line, as: UTF8.self).trimmingWhitespace()
        return Command(rawValue: text)
    }
}

extension String {
    func trimmingWhitespace() -> String {
        var s = Substring(self)
        while let c = s.first, c == " " || c == "\t" { s.removeFirst() }
        while let c = s.last, c == " " || c == "\t" { s.removeLast() }
        return String(s)
    }
}
