// maccap：macOS 錄「電腦正在播放的聲音」（Core Audio process tap，macOS 14.2 以上）。
//
//   maccap list              列出正在出聲的程式：每行「bundleID<TAB>名稱」
//   maccap all               錄整台電腦的聲音
//   maccap app <bundleID>    只錄這個程式（含它的 Helper 子程式，例如瀏覽器分頁）
//
// stdout：單聲道 float32（little-endian）原始音訊。
// stderr 第一行：「ok <取樣率>」。之後只寫錯誤。
// 結束碼：0 正常、1 錯誤、3 要錄的程式換了行程（呼叫端重新啟動即可）。
import AppKit
import AudioToolbox
import CoreAudio
import Foundation

@_silgen_name("responsibility_get_pid_responsible_for_pid")
func responsiblePid(_ pid: pid_t) -> pid_t

func fail(_ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(1)
}

func addr(_ sel: AudioObjectPropertySelector) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: sel, mScope: kAudioObjectPropertyScopeGlobal,
                               mElement: kAudioObjectPropertyElementMain)
}

func readArray<T: BitwiseCopyable>(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector, _ zero: T) -> [T] {
    var a = addr(sel)
    var size: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(obj, &a, 0, nil, &size) == noErr, size > 0 else { return [] }
    var arr = [T](repeating: zero, count: Int(size) / MemoryLayout<T>.stride)
    guard AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &arr) == noErr else { return [] }
    return arr
}

func readValue<T: BitwiseCopyable>(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector, _ zero: T) -> T? {
    var a = addr(sel)
    var size = UInt32(MemoryLayout<T>.size)
    var v = zero
    guard AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &v) == noErr else { return nil }
    return v
}

func readString(_ obj: AudioObjectID, _ sel: AudioObjectPropertySelector) -> String? {
    var a = addr(sel)
    var size = UInt32(MemoryLayout<CFString?>.size)
    var s: Unmanaged<CFString>?
    guard AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &s) == noErr, let v = s else { return nil }
    return v.takeRetainedValue() as String
}

struct Proc {
    let obj: AudioObjectID
    let pid: pid_t
    let appID: String     // 所屬 App 的 bundleID（Helper 會歸到主程式）
    let appName: String
    let playing: Bool
}

func processes() -> [Proc] {
    let objs = readArray(AudioObjectID(kAudioObjectSystemObject), kAudioHardwarePropertyProcessObjectList,
                         AudioObjectID(0))
    let me = getpid()
    return objs.compactMap { o in
        guard let pid = readValue(o, kAudioProcessPropertyPID, pid_t(0)), pid != me else { return nil }
        let own = readString(o, kAudioProcessPropertyBundleID) ?? ""
        let playing = (readValue(o, kAudioProcessPropertyIsRunningOutput, UInt32(0)) ?? 0) != 0
        // 瀏覽器分頁、WebKit 等子程式的聲音，歸給「負責它的 App」
        var app = NSRunningApplication(processIdentifier: responsiblePid(pid))
        if app?.bundleIdentifier == nil { app = NSRunningApplication(processIdentifier: pid) }
        var id = app?.bundleIdentifier ?? own
        var name = app?.localizedName ?? own
        if id.isEmpty {  // 命令列程式沒有 bundleID：用執行檔名稱
            var buf = [CChar](repeating: 0, count: 256)
            proc_name(pid, &buf, UInt32(buf.count))
            let exe = String(cString: buf)
            if exe.isEmpty { return nil }
            id = "exe:" + exe
            name = exe
        }
        return Proc(obj: o, pid: pid, appID: id, appName: name, playing: playing)
    }
}

func list(all: Bool) {
    if all {
        for p in processes() { print("\(p.pid)\t\(p.playing ? "playing" : "-")\t\(p.appID)\t\(p.appName)") }
        return
    }
    var seen = Set<String>()
    for p in processes() where p.playing && !seen.contains(p.appID) {
        seen.insert(p.appID)
        print("\(p.appID)\t\(p.appName)")
    }
}

func objects(of appID: String) -> [AudioObjectID] {
    processes().filter { $0.appID == appID }.map { $0.obj }.sorted()
}

var tapID = AudioObjectID(kAudioObjectUnknown)
var aggID = AudioObjectID(kAudioObjectUnknown)
var procID: AudioDeviceIOProcID?

func cleanup() {
    if aggID != kAudioObjectUnknown {
        if let p = procID {
            AudioDeviceStop(aggID, p)
            AudioDeviceDestroyIOProcID(aggID, p)
        }
        AudioHardwareDestroyAggregateDevice(aggID)
    }
    if tapID != kAudioObjectUnknown { AudioHardwareDestroyProcessTap(tapID) }
}

func capture(appID: String?) {
    let desc: CATapDescription
    var watched: [AudioObjectID] = []
    if let id = appID {
        watched = objects(of: id)
        if watched.isEmpty { fail("找不到正在使用音訊的「\(id)」") }
        desc = CATapDescription(stereoMixdownOfProcesses: watched)
    } else {
        desc = CATapDescription(stereoGlobalTapButExcludeProcesses: [])
    }
    desc.uuid = UUID()
    desc.muteBehavior = .unmuted
    desc.isPrivate = true
    var err = AudioHardwareCreateProcessTap(desc, &tapID)
    if err != noErr { fail("無法建立錄音（AudioHardwareCreateProcessTap \(err)）") }

    guard let fmt = readValue(tapID, kAudioTapPropertyFormat, AudioStreamBasicDescription()) else {
        fail("讀不到錄音格式")
    }
    let dict: [String: Any] = [
        kAudioAggregateDeviceNameKey: "LiveSubtitle maccap",
        kAudioAggregateDeviceUIDKey: UUID().uuidString,
        kAudioAggregateDeviceIsPrivateKey: true,
        kAudioAggregateDeviceIsStackedKey: false,
        kAudioAggregateDeviceTapAutoStartKey: true,
        kAudioAggregateDeviceTapListKey: [[kAudioSubTapUIDKey: desc.uuid.uuidString,
                                           kAudioSubTapDriftCompensationKey: true]],
    ]
    err = AudioHardwareCreateAggregateDevice(dict as CFDictionary, &aggID)
    if err != noErr { fail("無法建立錄音裝置（\(err)）") }

    let isFloat = fmt.mFormatFlags & kAudioFormatFlagIsFloat != 0 && fmt.mBitsPerChannel == 32
    if !isFloat { fail("不支援的錄音格式（flags \(fmt.mFormatFlags), bits \(fmt.mBitsPerChannel)）") }
    let out = FileHandle.standardOutput
    let q = DispatchQueue(label: "maccap.io")
    err = AudioDeviceCreateIOProcIDWithBlock(&procID, aggID, q) { _, inData, _, _, _ in
        let abl = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: inData))
        guard abl.count > 0 else { return }
        var mono: [Float]
        if abl.count == 1 {  // 交錯：一個 buffer 內有所有聲道
            let ch = max(1, Int(abl[0].mNumberChannels))
            let n = Int(abl[0].mDataByteSize) / 4 / ch
            guard n > 0, let p = abl[0].mData?.assumingMemoryBound(to: Float.self) else { return }
            mono = [Float](repeating: 0, count: n)
            for i in 0..<n {
                var s: Float = 0
                for c in 0..<ch { s += p[i * ch + c] }
                mono[i] = s / Float(ch)
            }
        } else {  // 不交錯：每個聲道一個 buffer
            let n = Int(abl[0].mDataByteSize) / 4
            guard n > 0 else { return }
            mono = [Float](repeating: 0, count: n)
            var used = 0
            for b in abl {
                guard let p = b.mData?.assumingMemoryBound(to: Float.self), Int(b.mDataByteSize) / 4 >= n else { continue }
                for i in 0..<n { mono[i] += p[i] }
                used += 1
            }
            if used > 1 { for i in 0..<n { mono[i] /= Float(used) } }
        }
        mono.withUnsafeBufferPointer { out.write(Data(buffer: $0)) }
    }
    if err != noErr { fail("無法建立錄音回呼（\(err)）") }
    err = AudioDeviceStart(aggID, procID)
    if err != noErr { fail("無法開始錄音（\(err)）") }
    FileHandle.standardError.write("ok \(Int(fmt.mSampleRate))\n".data(using: .utf8)!)

    // 呼叫端結束時清乾淨
    signal(SIGTERM, SIG_IGN)
    signal(SIGINT, SIG_IGN)
    signal(SIGPIPE, SIG_IGN)
    for sig in [SIGTERM, SIGINT] {
        let s = DispatchSource.makeSignalSource(signal: sig, queue: .main)
        s.setEventHandler { cleanup(); exit(0) }
        s.resume()
        sources.append(s)
    }
    // 呼叫端不見了（stdin 關閉）也結束
    var st = stat()
    if fstat(0, &st) == 0 && (st.st_mode & S_IFMT) == S_IFIFO {
        DispatchQueue.global().async {
            while FileHandle.standardInput.availableData.count > 0 {}
            DispatchQueue.main.async { cleanup(); exit(0) }
        }
    }
    // 只錄某程式時：它的子程式換了（例如瀏覽器開新分頁）就結束，讓呼叫端重新啟動
    if let id = appID {
        let t = DispatchSource.makeTimerSource(queue: .main)
        t.schedule(deadline: .now() + 2, repeating: 2)
        t.setEventHandler {
            // 同一個程式裡 Core Audio 的行程清單不會更新，所以另外啟動自己來查
            let pr = Process()
            pr.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
            pr.arguments = ["ids", id]
            let pipe = Pipe()
            pr.standardOutput = pipe
            guard (try? pr.run()) != nil else { return }
            let txt = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            pr.waitUntilExit()
            let now = txt.split(separator: ",").compactMap { AudioObjectID($0.trimmingCharacters(in: .whitespacesAndNewlines)) }
            if now != watched { cleanup(); exit(3) }
        }
        t.resume()
        sources.append(t)
    }
    dispatchMain()
}

var sources: [DispatchSourceProtocol] = []

let args = CommandLine.arguments
switch args.count > 1 ? args[1] : "" {
case "list": list(all: args.count > 2 && args[2] == "-a")
case "ids" where args.count > 2: print(objects(of: args[2]).map { String($0) }.joined(separator: ","))
case "all": capture(appID: nil)
case "app" where args.count > 2: capture(appID: args[2])
default: fail("用法：maccap list | all | app <bundleID>")
}
