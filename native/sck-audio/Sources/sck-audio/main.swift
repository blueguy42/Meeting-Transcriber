// Captures all system audio via ScreenCaptureKit (the same mechanism OBS uses)
// and writes it to a 16 kHz mono WAV until SIGINT/SIGTERM or stdin closes.
//
// Usage: sck-audio <output.wav> [--muted]   (--muted: start with silence, no gap before a MUTE arrives)
// The protocol (Sources/SckAudioProtocol, and platforms/helper_protocol.py on the app's side), version 2:
// stdout:  "HELLO 2" first, then "FIRST <unix-epoch>" when the first audio buffer arrives, "MUTED" / "UNMUTED" once a
//          command has been applied, "RESTARTED" after a dead stream was replaced, "ERROR <message>" on failure.
// stdin:   "MUTE" / "UNMUTE" - while muted the file keeps growing but holds silence,
//          so the recording stays aligned with the clock (and what was said is not kept).
// If the stream is stopped under us (e.g. the Mac went to sleep) it is restarted and the gap is
// filled with silence, so the file stays aligned with the clock.
//
// Concurrency (checked by the Swift 6 compiler): the samples and the file belong to SampleWriter's queue; the stream and
// the stopping / restarting state belong to the Capturer actor; the process's start and end run on the main actor.

import AVFoundation
import CoreMedia
import Foundation
// SDKs before macOS 26 do not mark ScreenCaptureKit's classes Sendable, which Swift 6 rejects as errors. Only the actor
// below holds them, so those checks are warnings there.
@preconcurrency import ScreenCaptureKit
import SckAudioProtocol

setvbuf(stdout, nil, _IOLBF, 0)

// The stop signals first, before anything that takes time: a stop that comes right after the start is then never the
// default action (which ends the process without finishing the file). Their handler runs on the main queue, so only once
// the run loop is running, when everything below has been set up.
for sig in [SIGINT, SIGTERM] {
    signal(sig, SIG_IGN)
}
let stopSignals: [DispatchSourceSignal] = [SIGINT, SIGTERM].map { sig in
    let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
    source.setEventHandler { MainActor.assumeIsolated { Lifecycle.shared.stop() } }
    source.resume()
    return source
}

func say(_ reply: Reply) {
    print(reply.line)
}

say(.hello(protocolVersion))

/// Receives the audio buffers and writes the file. Everything it changes is changed only on `queue`, which is also where
/// ScreenCaptureKit delivers the buffers: so a mute applies exactly between two buffers, in order with them.
final class SampleWriter: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    let queue = DispatchQueue(label: "sck-audio.samples")
    private let url: URL
    private var file: AVAudioFile?
    private var announced = false
    private var muted: Bool
    private var framesWritten: Int64 = 0
    private var firstBufferAt: Date?
    private var resync = false  // the stream was restarted: pad the gap with silence
    private var lastBufferAt = Date()
    private var closed = false  // close() finalised the file; a late buffer must not reopen (truncate) it
    private let onStreamStopped: @Sendable () -> Void

    init(url: URL, muted: Bool, onStreamStopped: @escaping @Sendable () -> Void) {
        self.url = url
        self.muted = muted
        self.onStreamStopped = onStreamStopped
    }

    /// Apply a MUTE / UNMUTE between two buffers, then say so.
    func apply(_ command: Command) {
        queue.async {
            self.muted = command == .mute
            say(command.answer)
        }
    }

    func markResync() { queue.sync { resync = true } }
    func touch() { queue.async { self.lastBufferAt = Date() } }
    func idleSeconds() -> TimeInterval { queue.sync { Date().timeIntervalSince(lastBufferAt) } }

    /// Closing the AVAudioFile finalises the WAV header.
    func close() { queue.sync { file = nil; closed = true } }

    func stream(_ stream: SCStream, didOutputSampleBuffer sb: CMSampleBuffer, of type: SCStreamOutputType) {
        dispatchPrecondition(condition: .onQueue(queue))
        guard type == .audio, sb.isValid, sb.numSamples > 0, !closed else { return }
        lastBufferAt = Date()
        try? sb.withAudioBufferList { abl, _ in
            guard let desc = sb.formatDescription?.audioStreamBasicDescription else { return }
            var asbd = desc
            guard let fmt = AVAudioFormat(streamDescription: &asbd),
                let pcm = AVAudioPCMBuffer(pcmFormat: fmt, bufferListNoCopy: abl.unsafePointer)
            else { return }
            pcm.frameLength = AVAudioFrameCount(sb.numSamples)
            if muted {
                for buf in abl { if let data = buf.mData { memset(data, 0, Int(buf.mDataByteSize)) } }
            }
            do {
                if file == nil {
                    file = try AVAudioFile(
                        forWriting: url,
                        settings: [
                            AVFormatIDKey: kAudioFormatLinearPCM,
                            AVSampleRateKey: fmt.sampleRate,
                            AVNumberOfChannelsKey: fmt.channelCount,
                            AVLinearPCMBitDepthKey: 16,
                            AVLinearPCMIsFloatKey: false,
                            AVLinearPCMIsBigEndianKey: false,
                        ],
                        commonFormat: fmt.commonFormat,
                        interleaved: fmt.isInterleaved)
                }
                if firstBufferAt == nil { firstBufferAt = Date() }
                if resync, let first = firstBufferAt {
                    resync = false
                    let expected = Int64(Date().timeIntervalSince(first) * fmt.sampleRate)
                    let gap = expected - framesWritten - Int64(sb.numSamples)
                    if gap > 0, let silence = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: AVAudioFrameCount(gap)) {
                        silence.frameLength = AVAudioFrameCount(gap)
                        let list = UnsafeMutableAudioBufferListPointer(silence.mutableAudioBufferList)
                        for b in list { if let d = b.mData { memset(d, 0, Int(b.mDataByteSize)) } }
                        try file?.write(from: silence)
                        framesWritten += gap
                    }
                }
                try file?.write(from: pcm)
                framesWritten += Int64(pcm.frameLength)
                if !announced {
                    announced = true
                    say(.first(Date().timeIntervalSince1970))
                }
            } catch {
                say(.error("write failed: \(error.localizedDescription)"))
            }
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        say(.error("stream stopped: \(error.localizedDescription) - restarting"))
        onStreamStopped()
    }
}

/// The capture stream, and whether it is stopping or being replaced. An actor: these change only one at a time.
actor Capturer {
    private let writer: SampleWriter
    private var stream: SCStream?
    private var stopping = false
    private var restarting = false

    init(url: URL, muted: Bool) {
        let box = WeakCapturer()
        writer = SampleWriter(url: url, muted: muted) { Task { await box.capturer?.restart() } }
        box.capturer = self
    }

    nonisolated func apply(_ command: Command) { writer.apply(command) }

    func start() async throws {
        let s = try await makeStream()
        if stopping {  // a stop came while the stream was starting
            try? await s.stopCapture()
            return
        }
        stream = s
        writer.touch()
        startWatchdog()
    }

    private func makeStream() async throws -> SCStream {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        guard let display = content.displays.first else {
            throw NSError(domain: "sck-audio", code: 1, userInfo: [NSLocalizedDescriptionKey: "no display found"])
        }
        let filter = SCContentFilter(display: display, excludingWindows: [])
        let cfg = SCStreamConfiguration()
        cfg.capturesAudio = true
        cfg.excludesCurrentProcessAudio = true
        cfg.sampleRate = 16000
        cfg.channelCount = 1
        // We only want audio; keep the unavoidable video stream tiny and slow.
        cfg.width = 2
        cfg.height = 2
        cfg.minimumFrameInterval = CMTime(value: 1, timescale: 1)
        cfg.queueDepth = 3

        let s = SCStream(filter: filter, configuration: cfg, delegate: writer)
        try s.addStreamOutput(writer, type: .audio, sampleHandlerQueue: writer.queue)
        try await s.startCapture()
        return s
    }

    /// Replaces a dead stream (sleep/wake, display change, ...). Retries until it works or the helper is stopping.
    func restart() async {
        if restarting || stopping { return }
        restarting = true
        defer { restarting = false }
        let old = stream
        stream = nil
        try? await old?.stopCapture()
        var delay: UInt64 = 1
        while !stopping {
            do {
                writer.markResync()
                let s = try await makeStream()
                if stopping {
                    try? await s.stopCapture()
                    return
                }
                stream = s
                writer.touch()
                say(.restarted)
                return
            } catch {
                say(.error("restart failed: \(error.localizedDescription)"))
                try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
                delay = min(delay * 2, 10)
            }
        }
    }

    /// A stream can also go quiet without reporting an error; screen capture delivers buffers
    /// continuously (silent ones included), so a long gap means it is dead.
    private func startWatchdog() {
        Task {
            while !self.stopping {  // (this task runs on the actor)
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                await self.restartIfIdle()
            }
        }
    }

    private func restartIfIdle() async {
        if !stopping, stream != nil, writer.idleSeconds() > 15 { await restart() }
    }

    func stop() async {
        stopping = true
        let s = stream
        stream = nil
        try? await s?.stopCapture()
        writer.close()
    }
}

/// Lets the writer reach the actor that owns it without keeping it alive.
final class WeakCapturer: @unchecked Sendable {  // (set once, in Capturer.init, before any stream exists)
    weak var capturer: Capturer?
}

/// The process: start, and stop once (from a signal, or when stdin closes).
@MainActor final class Lifecycle {
    static let shared = Lifecycle()
    var capturer: Capturer?
    private var stopping = false

    func stop() {
        if stopping { return }
        stopping = true
        let capturer = self.capturer
        Task {
            await capturer?.stop()
            exit(0)
        }
    }
}

@MainActor func run() {
    guard let args = Arguments(Array(CommandLine.arguments.dropFirst())) else {
        FileHandle.standardError.write(Data(Arguments.usage.utf8))
        exit(64)
    }
    let capturer = Capturer(url: URL(fileURLWithPath: args.output), muted: args.muted)
    Lifecycle.shared.capturer = capturer

    // Commands arrive on stdin; stop if the parent process goes away (stdin closes).
    DispatchQueue.global().async {
        var reader = CommandReader()
        while true {
            let data = FileHandle.standardInput.availableData
            if data.isEmpty { break }
            for command in reader.feed([UInt8](data)) { capturer.apply(command) }
        }
        Task { @MainActor in Lifecycle.shared.stop() }
    }

    Task {
        do {
            try await capturer.start()
        } catch {
            say(.error(error.localizedDescription))
            exit(1)
        }
    }
}

run()
RunLoop.main.run()
