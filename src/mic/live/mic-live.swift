// On-device streaming speech to text for `[live] enabled = true` (macOS 26 or later).
//
// usage:  mic-live <locale> [--install]
// stdin:  frames of 1 type byte + UInt32 little-endian length + payload
//         A = audio (16 kHz mono PCM16; the first one after E or X starts a new id), E = end, X = drop it
// stdout: one JSON object per line: {"ready":true}, {"id":1,"stable":"...","tail":"...","done":false}
//         stable never changes any more, tail still may. {"error":"..."} ends the process.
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

/// One utterance: its own analyzer, so results can never leak into the next one.
final class Utterance: @unchecked Sendable {
    let id: Int
    let input: AsyncStream<AnalyzerInput>.Continuation
    let analyzer: SpeechAnalyzer
    private var reader: Task<Void, Never>?
    private var dropped = false

    init(id: Int, locale: Locale) {
        self.id = id
        let module = makeTranscriber(locale)
        analyzer = SpeechAnalyzer(
            modules: [module], options: .init(priority: .userInitiated, modelRetention: .processLifetime))
        let (stream, continuation) = AsyncStream<AnalyzerInput>.makeStream()
        input = continuation
        let analyzer = self.analyzer
        reader = Task {
            do {
                try await analyzer.start(inputSequence: stream)
                var stable = ""
                for try await r in module.results {
                    let text = String(r.text.characters)
                    if r.isFinal { stable += text }
                    emit(["id": id, "stable": stable, "tail": r.isFinal ? "" : text, "done": false])
                }
                emit(["id": id, "stable": stable, "tail": "", "done": true])
            } catch {
                if !self.dropped { emit(["id": id, "stable": "", "tail": "", "done": true, "failed": "\(error)"]) }
            }
        }
    }

    func end() {
        input.finish()
        Task { try? await analyzer.finalizeAndFinishThroughEndOfInput() }
    }

    func drop() {
        dropped = true
        input.finish()
        Task { await analyzer.cancelAndFinishNow() }
    }
}

@main struct Main {
    static func main() async {
        let args = CommandLine.arguments
        let wanted = Locale(identifier: args.count > 1 ? args[1] : "ko_KR")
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
                    current = Utterance(id: id, locale: locale)
                }
                let frames = AVAudioFrameCount(body.count / 2)
                guard frames > 0, let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames) else { continue }
                buffer.frameLength = frames
                body.withUnsafeBytes { raw in
                    buffer.int16ChannelData![0].update(from: raw.bindMemory(to: Int16.self).baseAddress!, count: Int(frames))
                }
                current!.input.yield(AnalyzerInput(buffer: buffer))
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
