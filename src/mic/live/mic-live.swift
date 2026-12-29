// On-device streaming speech to text for `[live] enabled = true` (macOS 26 or later).
//
// usage:  mic-live <locale> [lanes] [--install]
// stdin:  frames of 1 type byte + UInt32 little-endian length + payload
//         A = audio (16 kHz mono PCM16; the first one after E or X starts a new id), E = end, X = drop it
// stdout: one JSON object per line: {"ready":true}, {"id":1,"text":"..."} (all of the utterance
//         so far, any of it may still change). {"error":"..."} ends the process.
import AVFoundation
import Foundation
import Speech

let outLock = NSLock()

func emit(_ obj: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj) else { return }
    outLock.lock()
    FileHandle.standardOutput.write(data + Data([10]))
    outLock.unlock()
}

func fail(_ message: String) -> Never {
    emit(["error": message])
    exit(1)
}

func readExactly(_ n: Int) -> Data? {
    var data = Data()
    while data.count < n {
        guard let part = try? FileHandle.standardInput.read(upToCount: n - data.count), !part.isEmpty else { return nil }
        data.append(part)
    }
    return data
}

func makeTranscriber(_ locale: Locale) -> SpeechTranscriber {
    SpeechTranscriber(
        locale: locale, transcriptionOptions: [], reportingOptions: [.volatileResults, .fastResults], attributeOptions: [])
}

/// The engine answers once per window of 0.96 s. Several transcribers whose windows are shifted against
/// each other (by silence in front) answer in turn, so new words show up every 0.96 / lanes seconds.
let windowSamples = 15360

/// The newest text of one lane. Results come in bursts, one per letter: only the last one of a burst is sent.
actor Burst {
    private var pending: Task<Void, Never>?

    func send(_ id: Int, _ text: String) {
        pending?.cancel()
        pending = Task {
            try? await Task.sleep(for: .milliseconds(15))
            if !Task.isCancelled { emit(["id": id, "text": text]) }
        }
    }

    func stop() { pending?.cancel() }
}

final class Lane: Sendable {
    private let input: AsyncStream<AnalyzerInput>.Continuation
    private let analyzer: SpeechAnalyzer
    private let burst = Burst()

    init(id: Int, locale: Locale) {
        let module = makeTranscriber(locale)
        let analyzer = SpeechAnalyzer(
            modules: [module], options: .init(priority: .userInitiated, modelRetention: .processLifetime))
        let (stream, continuation) = AsyncStream<AnalyzerInput>.makeStream()
        self.analyzer = analyzer
        input = continuation
        let burst = self.burst
        Task {
            do {
                try await analyzer.start(inputSequence: stream)
                var stable = ""
                for try await r in module.results {
                    let text = String(r.text.characters)
                    if r.isFinal { stable += text }
                    await burst.send(id, r.isFinal ? stable : stable + text)
                }
            } catch {}  // the other lanes go on, and Whisper has the last word anyway
        }
    }

    func feed(_ buffer: AVAudioPCMBuffer) { input.yield(AnalyzerInput(buffer: buffer)) }

    func close() {
        input.finish()
        Task {
            await burst.stop()
            await analyzer.cancelAndFinishNow()
        }
    }

    /// Whisper takes over from here; one lane still finishes the last words.
    func finish() {
        input.finish()
        Task { try? await analyzer.finalizeAndFinishThroughEndOfInput() }
    }
}

/// One utterance has its own analyzers, so results can never leak into the next one.
final class Utterance {
    let lanes: [Lane]

    init(id: Int, locale: Locale, format: AVAudioFormat, count: Int) {
        lanes = (0..<count).map { _ in Lane(id: id, locale: locale) }
        for (i, lane) in lanes.enumerated() where i > 0 {
            lane.feed(pcm(Data(count: windowSamples * i / count * 2), format)!)
        }
    }

    func feed(_ body: Data, _ format: AVAudioFormat) {
        for lane in lanes { if let buffer = pcm(body, format) { lane.feed(buffer) } }
    }

    func end() {
        lanes[0].finish()
        for lane in lanes.dropFirst() { lane.close() }
    }

    func drop() { for lane in lanes { lane.close() } }
}

func pcm(_ body: Data, _ format: AVAudioFormat) -> AVAudioPCMBuffer? {
    let frames = AVAudioFrameCount(body.count / 2)
    guard frames > 0, let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames) else { return nil }
    buffer.frameLength = frames
    body.withUnsafeBytes { raw in
        buffer.int16ChannelData![0].update(from: raw.bindMemory(to: Int16.self).baseAddress!, count: Int(frames))
    }
    return buffer
}

@main struct Main {
    static func main() async {
        let args = CommandLine.arguments
        let wanted = Locale(identifier: args.count > 1 ? args[1] : "ko_KR")
        let lanes = max(1, min(8, args.count > 2 ? Int(args[2]) ?? 4 : 4))
        let install = args.contains("--install")
        guard let locale = await SpeechTranscriber.supportedLocale(equivalentTo: wanted) else { fail("no on-device model for \(wanted.identifier)") }
        let probe = makeTranscriber(locale)
        if await AssetInventory.status(forModules: [probe]) != .installed {
            guard install else { fail("the speech model for \(locale.identifier) is not installed: run `mic live-setup`") }
            do {
                try await AssetInventory.assetInstallationRequest(supporting: [probe])?.downloadAndInstall()
            } catch { fail("installing the speech model failed: \(error)") }
        }
        if install { emit(["installed": locale.identifier]); return }
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [probe]),
              format.sampleRate == 16000, format.channelCount == 1, format.commonFormat == .pcmFormatInt16
        else { fail("the speech model does not take 16 kHz mono PCM16") }
        emit(["ready": true])

        var current: Utterance?
        var id = 0
        while let head = readExactly(5) {
            let bytes = [UInt8](head)
            let length = Int(bytes[1]) | Int(bytes[2]) << 8 | Int(bytes[3]) << 16 | Int(bytes[4]) << 24
            guard length <= 1 << 22, let body = length == 0 ? Data() : readExactly(length) else { break }
            switch bytes[0] {
            case UInt8(ascii: "A"):
                if current == nil {
                    id += 1
                    current = Utterance(id: id, locale: locale, format: format, count: lanes)
                }
                current!.feed(body, format)
            case UInt8(ascii: "E"):
                current?.end()
                current = nil
            case UInt8(ascii: "X"):
                current?.drop()
                current = nil
            default:
                break
            }
        }
    }
}
