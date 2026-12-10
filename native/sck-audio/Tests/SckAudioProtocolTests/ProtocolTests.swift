import SckAudioProtocol
import Testing

@Suite struct ArgumentsTests {
    @Test func anOutputFileAlone() {
        #expect(Arguments(["/tmp/system.wav"]) == Arguments(["/tmp/system.wav"]))
        #expect(Arguments(["/tmp/system.wav"])?.output == "/tmp/system.wav")
        #expect(Arguments(["/tmp/system.wav"])?.muted == false)
    }

    @Test func startingMuted() {
        let args = Arguments(["/tmp/system.wav", "--muted"])
        #expect(args?.output == "/tmp/system.wav")
        #expect(args?.muted == true)
    }

    @Test(arguments: [[], ["--muted"], ["a.wav", "--loud"], ["a.wav", "--muted", "x"], ["--muted", "a.wav"], [""]])
    func invalidCallsAreRefused(_ args: [String]) {
        #expect(Arguments(args) == nil)
    }
}

@Suite struct CommandReaderTests {
    @Test func oneCommandPerLine() {
        var reader = CommandReader()
        #expect(reader.feed(Array("MUTE\nUNMUTE\n".utf8)) == [.mute, .unmute])
    }

    @Test func aCommandSplitAcrossTwoReadsIsKeptWhole() {
        var reader = CommandReader()
        #expect(reader.feed(Array("MU".utf8)) == [])
        #expect(reader.feed(Array("TE\nUN".utf8)) == [.mute])
        #expect(reader.feed(Array("MUTE\n".utf8)) == [.unmute])
    }

    @Test func spacesAndCarriageReturnsAreAllowed() {
        var reader = CommandReader()
        #expect(reader.feed(Array("  MUTE \r\n\tUNMUTE\t\r\n".utf8)) == [.mute, .unmute])
    }

    @Test func unknownAndLowercaseLinesAreIgnored() {
        var reader = CommandReader()
        #expect(reader.feed(Array("mute\nPAUSE\n\nMUTE NOW\nUNMUTE\n".utf8)) == [.unmute])
    }

    @Test func anOverlongLineIsNotACommand() {
        var reader = CommandReader()
        #expect(reader.feed(Array((String(repeating: "X", count: 1000) + "MUTE\nMUTE\n").utf8)) == [.mute])
    }
}

@Suite struct ReplyTests {
    @Test func linesTheAppReads() {
        #expect(Reply.hello(protocolVersion).line == "HELLO 2")
        #expect(Reply.muted.line == "MUTED")
        #expect(Reply.unmuted.line == "UNMUTED")
        #expect(Reply.first(1796870962.5).line == "FIRST 1796870962.5")
        #expect(Reply.error("no display found").line == "ERROR no display found")
        #expect(Reply.restarted.line == "RESTARTED")
    }

    @Test func eachCommandHasItsAnswer() {
        #expect(Command.mute.answer == .muted)
        #expect(Command.unmute.answer == .unmuted)
    }
}
