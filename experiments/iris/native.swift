// macOS 12+, trusted local exports only. Default length 360 frames, default review Iris.mp4.
import AVFoundation

enum Check: Error { case failed(String) }

func reason(_ error: Error) -> String {
    if case Check.failed(let message) = error { return message }
    let e = error as NSError
    let cause = e.userInfo[NSUnderlyingErrorKey] as? NSError
    return "\(e.domain) \(e.code)" + (cause.map { " (\($0.domain) \($0.code))" } ?? "")
}

func stamp(_ t: CMTime) -> String { "\(t.value)/\(t.timescale)" }

func decode(_ asset: AVAsset, _ track: AVAssetTrack, _ settings: [String: Any],
            inspect: (CMSampleBuffer) throws -> Void) throws -> Int {
    let video = track.mediaType == .video
    let kind = video ? "video" : "audio"
    let rate: CMTimeScale = video ? 24 : 48000
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: settings)
    output.alwaysCopiesSampleData = false
    guard reader.canAdd(output) else { throw Check.failed("cannot add \(kind) output") }
    reader.add(output)
    var count = 0
    func failure() -> Check {
        let detail = reader.error.map(reason) ?? "reader status \(reader.status.rawValue)"
        return .failed("\(kind) at \(count): \(detail)")
    }
    guard reader.startReading() else { throw failure() }
    defer { if reader.status == .reading { reader.cancelReading() } }

    while let sample = autoreleasepool(invoking: { output.copyNextSampleBuffer() }) {
        let n = sample.numSamples
        let pts = sample.outputPresentationTimeStamp
        let duration = sample.outputDuration
        // AVFoundation can return invalid (0/0) durations for decoded BGRA frames.
        // The next exact presentation time or validated end of track fixes each interval.
        guard n > 0, !video || n == 1,
              pts == CMTime(value: Int64(count), timescale: rate),
              (video && !duration.isValid) || duration == CMTime(value: Int64(n), timescale: rate) else {
            throw Check.failed("\(kind) at \(count): samples=\(n) pts=\(stamp(pts)) duration=\(stamp(duration))")
        }
        try inspect(sample)
        count += n
    }
    guard reader.status == .completed else { throw failure() }
    return count
}

func hasRGB(_ sample: CMSampleBuffer, width: Int) throws -> Bool {
    guard let image = sample.imageBuffer, CVPixelBufferGetPixelFormatType(image) == kCVPixelFormatType_32BGRA
    else { throw Check.failed("missing BGRA image") }
    let w = CVPixelBufferGetWidth(image), h = CVPixelBufferGetHeight(image)
    guard w == width, h == width * 9 / 16 else { throw Check.failed("decoded \(w)x\(h)") }
    guard CVPixelBufferLockBaseAddress(image, .readOnly) == kCVReturnSuccess else {
        throw Check.failed("cannot lock image")
    }
    defer { CVPixelBufferUnlockBaseAddress(image, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(image) else { throw Check.failed("empty image") }
    let stride = CVPixelBufferGetBytesPerRow(image)
    for y in 0..<h {
        let row = (base + y * stride).assumingMemoryBound(to: UInt32.self)
        for x in 0..<w where row[x] & 0x00ff_ffff != 0 { return true }
    }
    return false
}

func pcmPeak(_ sample: CMSampleBuffer) throws -> UInt16 {
    guard let format = sample.formatDescription,
          let audio = CMAudioFormatDescriptionGetStreamBasicDescription(format)?.pointee,
          audio.mFormatID == kAudioFormatLinearPCM, audio.mBitsPerChannel == 16
    else { throw Check.failed("missing PCM16") }
    guard audio.mSampleRate == 48000, audio.mChannelsPerFrame == 2 else {
        throw Check.failed("decoded \(audio.mSampleRate) Hz, \(audio.mChannelsPerFrame) channels")
    }
    return try sample.withAudioBufferList { buffers, _ in
        guard buffers.count == 1, buffers[0].mDataByteSize == sample.numSamples * 4,
              let data = buffers[0].mData else { throw Check.failed("incomplete stereo PCM") }
        let pcm = UnsafeBufferPointer(start: data.assumingMemoryBound(to: Int16.self),
                                      count: sample.numSamples * 2)
        return pcm.lazy.map(\.magnitude).max() ?? 0
    }
}

@available(macOS 12, *)
func verify(_ file: URL, width: Int, expected: Int) async throws -> [String: Any] {
    let asset = AVURLAsset(url: file, options: [
        AVURLAssetPreferPreciseDurationAndTimingKey: true,
        AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue
    ])
    let (duration, tracks) = try await asset.load(.duration, .tracks)
    guard duration == CMTime(value: Int64(expected), timescale: 24) else {
        throw Check.failed("asset duration=\(stamp(duration))")
    }
    guard tracks.count == 2, let video = tracks.first(where: { $0.mediaType == .video }),
          let audio = tracks.first(where: { $0.mediaType == .audio })
    else { throw Check.failed("expected one video and one audio track") }

    for track in tracks {
        let interval = try await track.load(.timeRange)
        guard interval.start == .zero && interval.duration == duration else {
            throw Check.failed("track start=\(stamp(interval.start)) duration=\(stamp(interval.duration))")
        }
    }

    var lit = 0
    let frames = try decode(asset, video, [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA
    ]) {
        if try hasRGB($0, width: width) { lit += 1 }
    }
    var peak: UInt16 = 0
    let samples = try decode(asset, audio, [
        AVFormatIDKey: kAudioFormatLinearPCM, AVLinearPCMBitDepthKey: 16,
        AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false
    ]) { peak = max(peak, try pcmPeak($0)) }
    guard frames == expected, samples == expected * 2000, lit == frames, peak > 0 else {
        throw Check.failed("frames=\(frames) samples=\(samples) nonblack=\(lit) pcm_peak=\(peak)")
    }
    return ["seconds": duration.seconds, "size": [width, width * 9 / 16], "fps": 24,
            "frames": frames, "nonblack_frames": lit, "sample_rate": 48000, "channels": 2,
            "samples_per_channel": samples, "pcm16_peak": peak]
}

let args = CommandLine.arguments
let review = args.count == 5 ? args[4] : "Iris.mp4"
guard #available(macOS 12, *), (3...5).contains(args.count), ["320", "1920"].contains(args[2]),
      let expected = Int(args.count >= 4 ? args[3] : "360"), [72, 132, 216, 240, 360].contains(expected),
      ["Iris.mp4", "Review.mp4", "After Rain.mp4"].contains(review),
      let width = Int(args[2]), !args[1].isEmpty, !args[1].contains(":"), !args[1].hasPrefix("//") else {
    print(#"{"ok":false,"error":"usage: native DELIVERY_DIR 320|1920 [72|132|216|240|360 [Iris.mp4|Review.mp4|After Rain.mp4]] (macOS 12+)"}"#)
    exit(2)
}
let directory = URL(fileURLWithPath: args[1], isDirectory: true)
let wanted = [review, "Master.mov"]
guard let names = try? FileManager.default.contentsOfDirectory(atPath: directory.path),
      Set(names.filter { ["mp4", "mov"].contains(($0 as NSString).pathExtension.lowercased()) }) == Set(wanted) else {
    print(#"{"ok":false,"error":"Unexpected movie set"}"#)
    exit(1)
}
var files: [String: Any] = [:]
var ok = true
for name in wanted {
    do {
        let file = directory.appendingPathComponent(name, isDirectory: false)
        let fm = FileManager.default
        guard try fm.attributesOfItem(atPath: directory.path)[.type] as? FileAttributeType == .typeDirectory,
              try fm.attributesOfItem(atPath: file.path)[.type] as? FileAttributeType == .typeRegular
        else { throw Check.failed("expected local directory and regular file") }
        files[name] = try await verify(file, width: width, expected: expected)
    } catch {
        ok = false
        files[name] = ["error": reason(error)]
    }
}
let json = try JSONSerialization.data(withJSONObject: ["ok": ok, "files": files], options: [.sortedKeys])
print(String(decoding: json, as: UTF8.self))
exit(ok ? 0 : 1)
